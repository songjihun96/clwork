"""학생 AI 요청 처리: 사용 가능 여부·한도 확인 → 안전 검사 → 제공자 스트리밍 → 사용량·비용 기록.

모든 한도는 여기(서버)에서 확인한다. 학생 브라우저는 제공자 API 를 직접 부르지 않으며 API 키를 알 수 없다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import db as db_module
from ..ai.base import ChatRequest, ProviderError
from ..ai.registry import get_provider
from ..ai.safety import build_system_prompt, check_harmful, detect_pii, mask_pii
from ..ai import site_builder
from ..audit import log_error
from ..config import get_settings
from ..errors import AppError
from ..models import chat_count_expr, usage_tokens_expr  # noqa: E402
from ..models import (
    AIConversation,
    AIMessage,
    AIModel,
    AIProvider,
    AIUsageLog,
    ClassSession,
    School,
    SafetyEvent,
    SessionParticipant,
    StudentProject,
    User,
)
from ..ratelimit import limiter
from ..realtime.hub import hub
from .policy import active_license, license_feature, school_month_cost, school_policy

_inflight: set[int] = set()  # AI 답변을 받는 중인 학생(동시 요청으로 한도를 넘기지 못하게)
HISTORY_MAX_MESSAGES = 30
HISTORY_MAX_CHARS = 24000
HISTORY_TRIM_STEP = 10  # 오래된 대화를 10개 단위로 잘라 앞부분이 매 질문마다 바뀌지 않게(캐시 유지)


def approx_tokens(text: str) -> int:
    return max(1, len(text) // 2)


def cache_prices(model: AIModel) -> tuple[Decimal, Decimal]:
    pin = Decimal(model.input_price_per_mtok)
    write = Decimal(model.cache_write_price_per_mtok) if model.cache_write_price_per_mtok is not None else pin * Decimal("1.25")
    read = Decimal(model.cache_read_price_per_mtok) if model.cache_read_price_per_mtok is not None else pin * Decimal("0.1")
    return write, read


def cost_of(model: AIModel, in_tok: int, out_tok: int, cache_write: int = 0, cache_read: int = 0) -> Decimal:
    write, read = cache_prices(model)
    total = (
        Decimal(in_tok) * Decimal(model.input_price_per_mtok)
        + Decimal(cache_write) * write
        + Decimal(cache_read) * read
        + Decimal(out_tok) * Decimal(model.output_price_per_mtok)
    )
    return total / Decimal(1_000_000)


def model_price_key(m: AIModel) -> Decimal:
    return Decimal(m.input_price_per_mtok) + Decimal(m.output_price_per_mtok)


def default_model(models: list[AIModel], sess: ClassSession) -> AIModel | None:
    """교사가 정한 기본 모델, 없으면 허용된 모델 중 가장 저렴한 모델(키가 있으면 보통 Claude Haiku)."""
    chosen = next((m for m in models if m.id == sess.ai_default_model_id), None)
    if chosen:
        return chosen
    return min(models, key=model_price_key) if models else None


def user_ref(user_id: int) -> str:
    return hashlib.sha256(f"{get_settings().secret_key}:student:{user_id}".encode()).hexdigest()[:32]


async def provider_usable(db: AsyncSession, provider_id: str) -> bool:
    p = await db.get(AIProvider, provider_id)
    impl = get_provider(provider_id)
    return bool(p and p.enabled and impl and impl.available())


async def allowed_models(db: AsyncSession, school: School, sess: ClassSession) -> list[AIModel]:
    """최고 관리자(모델·제공자 켬) ∩ 학교 정책 ∩ 수업 설정 으로 허용된 모델."""
    pol = school_policy(school)
    models = (await db.execute(select(AIModel).where(AIModel.enabled.is_(True)).order_by(AIModel.sort_order, AIModel.id))).scalars().all()
    out = []
    for m in models:
        if not await provider_usable(db, m.provider_id):
            continue
        if pol.get("allowed_model_ids") and m.id not in pol["allowed_model_ids"]:
            continue
        if sess.ai_allowed_models and m.id not in sess.ai_allowed_models:
            continue
        out.append(m)
    return out


@dataclass
class StudentUsage:
    messages: int
    tokens: int
    cost: Decimal


async def student_usage(db: AsyncSession, session_id: int, student_id: int) -> StudentUsage:
    row = (
        await db.execute(
            select(
                chat_count_expr(),
                func.coalesce(func.sum(usage_tokens_expr()), 0),
                func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
            ).where(AIUsageLog.session_id == session_id, AIUsageLog.student_id == student_id, AIUsageLog.success.is_(True))
        )
    ).one()
    return StudentUsage(int(row[0]), int(row[1]), Decimal(str(row[2])))


async def session_cost(db: AsyncSession, session_id: int) -> Decimal:
    v = (await db.execute(select(func.coalesce(func.sum(AIUsageLog.cost_usd), 0)).where(AIUsageLog.session_id == session_id))).scalar_one()
    return Decimal(str(v))


async def usage_status(db: AsyncSession, user: User, sess: ClassSession, part: SessionParticipant) -> dict:
    u = await student_usage(db, sess.id, user.id)
    max_msgs = sess.ai_max_messages_per_student + part.ai_extra_messages if sess.ai_max_messages_per_student else 0
    reason = await _blocking_reason(db, user, sess, part, u)
    models = await allowed_models(db, user.school, sess)
    return {
        "available": reason is None,
        "blocked_reason": reason[1] if reason else None,
        "blocked_code": reason[0] if reason else None,
        "messages_used": u.messages,
        "messages_limit": max_msgs,
        "tokens_used": u.tokens,
        "tokens_limit": sess.ai_max_tokens_per_student,
        "max_input_chars": sess.ai_max_input_chars,
        "models": [{"id": m.id, "name": m.display_name, "provider": m.provider_id} for m in models],
        "default_model_id": (default_model(models, sess).id if models else None),
    }


async def _blocking_reason(db: AsyncSession, user: User, sess: ClassSession, part: SessionParticipant, u: StudentUsage) -> tuple[str, str] | None:
    school = user.school
    lic = await active_license(db, school.id)
    if not lic:
        return ("license", "학교 이용권이 없거나 만료되어 AI 실습을 사용할 수 없습니다.")
    if not license_feature(lic, "ai_practice"):
        return ("license_feature", "학교 이용권에 AI 실습 기능이 포함되어 있지 않습니다.")
    pol = school_policy(school)
    if not pol.get("ai_enabled", True):
        return ("school_disabled", "학교에서 AI 실습을 사용하지 않도록 설정했습니다.")
    if sess.status != "live":
        return ("not_live", "수업이 진행 중일 때만 AI 를 사용할 수 있습니다.")
    if part.status != "approved":
        return ("not_participant", "수업 참여가 승인된 뒤 사용할 수 있습니다.")
    if part.notice_ack_at is None:
        return ("notice", "먼저 수업 이용 안내를 확인해 주세요.")
    if not sess.ai_enabled:
        return ("session_paused", "선생님이 지금 AI 사용을 잠시 멈췄습니다.")
    if part.ai_paused:
        return ("student_paused", "선생님이 내 AI 사용을 잠시 멈췄습니다.")
    max_msgs = sess.ai_max_messages_per_student + part.ai_extra_messages if sess.ai_max_messages_per_student else 0
    if max_msgs and u.messages >= max_msgs:
        return ("message_limit", f"이 수업에서 쓸 수 있는 AI 질문 {max_msgs}회를 모두 사용했습니다.")
    if sess.ai_max_tokens_per_student and u.tokens >= sess.ai_max_tokens_per_student:
        return ("token_limit", "이 수업에서 쓸 수 있는 AI 사용량(토큰)을 모두 사용했습니다.")
    if sess.ai_session_budget_usd and Decimal(sess.ai_session_budget_usd) > 0:
        if await session_cost(db, sess.id) >= Decimal(sess.ai_session_budget_usd):
            return ("session_budget", "이 수업의 AI 사용 예산을 모두 사용했습니다. 선생님께 알려 주세요.")
    if lic.monthly_ai_budget_usd and Decimal(lic.monthly_ai_budget_usd) > 0:
        if await school_month_cost(db, school.id) >= Decimal(lic.monthly_ai_budget_usd):
            return ("school_budget", "학교의 이번 달 AI 사용 예산을 모두 사용했습니다.")
    return None


@dataclass
class PreparedChat:
    conv: AIConversation
    model: AIModel
    text: str  # 가린 뒤의 학생 입력
    session: ClassSession
    participant: SessionParticipant
    user: User
    advisor: AIModel | None = None  # 어려운 질문에서 자문할 모델(실험)
    site_project_id: int | None = None  # 채팅으로 사이트 만들기 대화면 그 프로젝트


async def prepare_chat(
    db: AsyncSession,
    user: User,
    sess: ClassSession,
    part: SessionParticipant,
    conv: AIConversation,
    text: str,
    model_id: int | None,
    pii_action: str | None,
) -> PreparedChat:
    text = (text or "").strip()
    if not text:
        raise AppError(400, "empty", "내용을 입력하세요.")
    if len(text) > sess.ai_max_input_chars:
        raise AppError(400, "input_too_long", f"한 번에 {sess.ai_max_input_chars}자까지 보낼 수 있습니다.")
    if not limiter.hit(f"ai:{user.id}", 12, 60):
        raise AppError(429, "rate_limited", "요청이 너무 잦습니다. 잠시 후 다시 시도하세요.")

    u = await student_usage(db, sess.id, user.id)
    reason = await _blocking_reason(db, user, sess, part, u)
    if reason:
        raise AppError(403, reason[0], reason[1])

    models = await allowed_models(db, user.school, sess)
    model = next((m for m in models if m.id == model_id), None) if model_id else None
    if model_id and not model:
        raise AppError(403, "model_not_allowed", "이 수업에서 허용되지 않은 AI 모델입니다.")
    if not model:
        model = default_model(models, sess)
    if not model:
        raise AppError(503, "no_model", "사용할 수 있는 AI 모델이 없습니다. 선생님께 알려 주세요.")

    pol = school_policy(user.school)

    # 1) 유해 요청
    hit = check_harmful(text, pol.get("extra_blocked_keywords"))
    if hit:
        db.add(
            SafetyEvent(
                school_id=sess.school_id,
                session_id=sess.id,
                student_id=user.id,
                direction="input",
                category=hit.category.code,
                action="blocked",
                severity=hit.category.severity,
                excerpt=hit.excerpt,
            )
        )
        await db.commit()
        hub.to_staff(
            sess.id,
            {
                "type": "safety_alert",
                "student_id": user.id,
                "name": user.name,
                "category": hit.category.code,
                "label": hit.category.label,
                "severity": hit.category.severity,
            },
        )
        raise AppError(422, "safety_blocked", hit.category.message, {"category": hit.category.code, "label": hit.category.label})

    # 2) 개인정보·비밀정보
    pii = detect_pii(text)
    if pii:
        if pol.get("pii_mode") == "block":
            db.add(SafetyEvent(school_id=sess.school_id, session_id=sess.id, student_id=user.id, direction="input", category="pii", action="blocked", severity="low", excerpt=", ".join(p["label"] for p in pii)))
            await db.commit()
            raise AppError(422, "pii_blocked", "개인정보나 비밀정보가 들어 있어 보낼 수 없습니다. 지우고 다시 보내 주세요.", {"found": pii})
        if pii_action != "mask":
            raise AppError(409, "pii_warning", "개인정보나 비밀정보로 보이는 내용이 있습니다.", {"found": pii})
        text = mask_pii(text)
        db.add(SafetyEvent(school_id=sess.school_id, session_id=sess.id, student_id=user.id, direction="input", category="pii", action="masked", severity="low", excerpt=", ".join(p["label"] for p in pii)))
        await db.commit()

    if user.id in _inflight:
        raise AppError(429, "busy", "이전 질문의 답변을 받는 중입니다.")
    return PreparedChat(conv, model, text, sess, part, user, await advisor_for(db, sess, model), conv.project_id)


ADVISOR_HINT = (
    "\n- 학생 질문이 어렵거나(알고리즘 설계·디버깅·개념 오해가 의심될 때) 답에 확신이 없으면 advisor 도구로 조언을 구한 뒤 답하세요. "
    "쉬운 질문에는 advisor 를 쓰지 마세요."
)


async def advisor_for(db: AsyncSession, sess: ClassSession, model: AIModel) -> AIModel | None:
    """수업에 자문 모델이 정해져 있고, 답하는 모델과 짝이 맞으면 자문 모델을 돌려준다."""
    from ..ai.anthropic_provider import advisor_allowed

    if not sess.ai_advisor_model_id:
        return None
    adv = await db.get(AIModel, sess.ai_advisor_model_id)
    if not adv or not adv.enabled or adv.id == model.id or not await provider_usable(db, adv.provider_id):
        return None
    if model.provider_id == "anthropic" and adv.provider_id == "anthropic" and advisor_allowed(model.model_id, adv.model_id):
        return adv
    if model.provider_id == "mock":  # 개발·시험용
        return adv
    return None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


async def _history(db: AsyncSession, conv_id: int) -> list[dict]:
    rows = (await db.execute(select(AIMessage).where(AIMessage.conversation_id == conv_id).order_by(AIMessage.id))).scalars().all()
    msgs = [{"role": m.role, "content": m.content} for m in rows if not (m.flagged and m.role == "assistant")]
    # 오래된 대화는 10개 단위로만 잘라 낸다. 한 개씩 밀어내면 앞부분이 매번 바뀌어 프롬프트 캐시가 매번 깨진다.
    start = 0
    while len(msgs) - start > HISTORY_MAX_MESSAGES or (sum(len(m["content"]) for m in msgs[start:]) > HISTORY_MAX_CHARS and len(msgs) - start > 1):
        start = min(start + HISTORY_TRIM_STEP, len(msgs) - 1)
    msgs = msgs[start:]
    # 같은 역할이 이어지면 합친다(실패한 요청 뒤 등). 첫 메시지는 user 여야 한다.
    merged: list[dict] = []
    for m in msgs:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1]["content"] += "\n\n" + m["content"]
        else:
            merged.append(dict(m))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged

async def stream_chat(p: PreparedChat) -> AsyncIterator[str]:
    """SSE 이벤트 문자열을 만든다. 자체 DB 세션을 쓴다(응답 스트리밍 중 요청 세션이 닫힐 수 있으므로)."""
    user, sess, model = p.user, p.session, p.model
    _inflight.add(user.id)
    hub.set_ai_busy(sess.id, user.id, True)
    started = time.monotonic()
    answer = ""
    in_tok = out_tok = cw_tok = cr_tok = 0
    got_usage = False
    advisor_usage: list = []
    status = "ok"
    error_code: str | None = None
    flagged: str | None = None
    site = p.site_project_id is not None
    site_files: dict[str, str] = {}
    truncated = False
    try:
        async with db_module.SessionLocal() as db:
            conv = await db.get(AIConversation, p.conv.id)
            db.add(AIMessage(conversation_id=conv.id, role="user", content=p.text, model_id=model.id))
            if conv.title == "새 대화":
                conv.title = p.text.replace("\n", " ")[:40]
            conv.model_id = model.id
            await db.commit()
            history = await _history(db, conv.id)
            pol_kw = school_policy((await db.get(School, sess.school_id))).get("extra_blocked_keywords")
            if site:
                proj = await db.get(StudentProject, p.site_project_id)
                site_files = dict((proj.site_files or {}) if proj else {})
                # 지금 파일은 이번 요청에만 붙인다(대화 기록에는 학생 요청만 저장)
                if history and history[-1]["role"] == "user":
                    history[-1] = {"role": "user", "content": site_builder.request_text(site_files, history[-1]["content"])}

        yield _sse("start", {"model": model.display_name, "model_id": model.id})
        provider = get_provider(model.provider_id)
        req = ChatRequest(
            model=model.model_id,
            system=(site_builder.build_site_system_prompt(sess.ai_instructions) if site else build_system_prompt(sess.ai_instructions)) + (ADVISOR_HINT if p.advisor else ""),
            messages=history,
            # 사이트 만들기는 파일 전체를 써야 해서 답 길이 한도를 따로 둔다(토큰·예산 한도는 그대로 적용)
            max_output_tokens=get_settings().site_builder_max_output_tokens if site else min(sess.ai_max_output_tokens, model.max_output_tokens),
            options={
                **(model.options or {}),
                **({"advisor": {"model": p.advisor.model_id, "max_uses": 1, "max_tokens": 1024}} if p.advisor else {}),
                **({"site": True} if site else {}),
            },
            user_ref=user_ref(user.id),
        )
        checked_upto = 0
        async for ev in provider.stream(req):
            if ev.kind == "text":
                answer += ev.text
                yield _sse("delta", {"text": ev.text})
                if len(answer) - checked_upto >= 120:
                    checked_upto = len(answer)
                    hit = check_harmful(answer, pol_kw)
                    if hit:
                        flagged = hit.category.code
                        status = "safety_stop"
                        yield _sse("safety_stop", {"message": "안전 정책에 따라 답변을 멈췄습니다. " + hit.category.message, "category": hit.category.code})
                        break
            elif ev.kind == "usage":
                in_tok, out_tok, cw_tok, cr_tok, got_usage = ev.input_tokens, ev.output_tokens, ev.cache_write_tokens, ev.cache_read_tokens, True
                advisor_usage = ev.advisor_usage
            elif ev.kind == "advisor":
                name = p.advisor.display_name if p.advisor else "더 똑똑한 AI"
                yield _sse("advisor", {"message": f"어려운 질문이라 {name}에게 확인하고 있어요…", "model": name})
            elif ev.kind == "truncated":
                truncated = True
                if not site:
                    yield _sse("notice", {"message": "답변이 길어서 중간에 끊겼어요. 이어서 받고 싶으면 '계속'이라고 보내 주세요."})
            elif ev.kind == "refusal":
                flagged = "provider_refusal"
                yield _sse("notice", {"message": "AI 가 이 요청에는 답하지 않았습니다. 질문을 바꿔 보거나 선생님께 질문하세요."})
        if not flagged:
            hit = check_harmful(answer, pol_kw)
            if hit:
                flagged = hit.category.code
                status = "safety_stop"
                yield _sse("safety_stop", {"message": "안전 정책에 따라 답변을 가렸습니다. " + hit.category.message, "category": hit.category.code})
        if site and not flagged:
            yield _sse("site_update", await _save_site(p, answer, truncated))
    except ProviderError as e:
        status = "error"
        error_code = e.code
        yield _sse("error", {"code": e.code, "message": e.message, "retryable": e.retryable})
    except (asyncio.CancelledError, GeneratorExit):
        status = "cancelled"
        error_code = "client_cancelled"
        raise
    except Exception as e:  # noqa: BLE001
        status = "error"
        error_code = "internal"
        async with db_module.SessionLocal() as db:
            await log_error(db, "ai_error", f"{type(e).__name__}: {e}", school_id=sess.school_id)
            await db.commit()
        yield _sse("error", {"code": "internal", "message": "AI 요청 처리 중 오류가 났습니다."})
    finally:
        _inflight.discard(user.id)
        hub.set_ai_busy(sess.id, user.id, False)
        if not got_usage and answer:
            in_tok, out_tok = approx_tokens(p.text) * 2, approx_tokens(answer)  # 끊긴 요청은 추정치로 기록
        record_text = site_builder.compact_answer(answer) if site else answer
        record = asyncio.ensure_future(_record(p, record_text, in_tok, out_tok, cw_tok, cr_tok, status, error_code, flagged, started, advisor_usage))
        try:
            await asyncio.shield(record)
        except (asyncio.CancelledError, GeneratorExit):
            pass

    if status in ("ok", "safety_stop"):
        async with db_module.SessionLocal() as db:
            part = await db.get(SessionParticipant, p.participant.id)
            s = await db.get(ClassSession, sess.id)
            u2 = await db.get(User, user.id)
            yield _sse("done", {"usage": await usage_status(db, u2, s, part), "input_tokens": in_tok + cw_tok + cr_tok, "output_tokens": out_tok, "cache_read_tokens": cr_tok})


async def _save_site(p: PreparedChat, answer: str, truncated: bool) -> dict:
    """AI 답에서 파일을 꺼내 프로젝트 작업본에 저장한다. 화면에는 바뀐 파일과 짧게 줄인 답을 돌려준다."""
    ch = site_builder.parse_answer(answer)
    errors: list[str] = []
    files: dict[str, str] | None = None
    async with db_module.SessionLocal() as db:
        proj = await db.get(StudentProject, p.site_project_id)
        if not proj or proj.status == "deleted" or proj.student_id != p.user.id:
            errors.append("프로젝트가 지워져 파일을 저장하지 못했어요.")
        elif ch.any:
            files, errors = site_builder.apply_changes(proj.site_files, ch)
            proj.site_files = files
            from ..models import utcnow

            proj.updated_at = utcnow()
            if proj.stage == "planning":
                proj.stage = "developing"
            await db.commit()
        else:
            errors = ch.errors
            files = dict(proj.site_files or {})
    if ch.unfinished or (truncated and not ch.any):
        errors.append("답이 너무 길어서 끊겼어요. '나머지 파일도 써 줘' 처럼 이어서 부탁하거나, 한 번에 조금씩 바꿔 달라고 해 보세요.")
    return {
        "project_id": p.site_project_id,
        "written": sorted(path for path in ch.written if files is not None and path in files),
        "deleted": ch.deleted,
        "errors": errors,
        "files": sorted(files or {}),
        "content": site_builder.compact_answer(answer),
    }


async def _record(p: PreparedChat, answer: str, in_tok: int, out_tok: int, cw_tok: int, cr_tok: int, status: str, error_code: str | None, flagged: str | None, started: float, advisor_usage: list | None = None) -> None:
    sess, model, user = p.session, p.model, p.user
    async with db_module.SessionLocal() as db:
        if answer or flagged:
            content = answer
            if status == "safety_stop":
                content = "(안전 정책에 따라 가려진 답변입니다.)"
            db.add(AIMessage(conversation_id=p.conv.id, role="assistant", content=content, model_id=model.id, flagged=flagged))
            conv = await db.get(AIConversation, p.conv.id)
            if conv:
                from ..models import utcnow

                conv.updated_at = utcnow()
        if flagged and flagged != "provider_refusal":
            db.add(SafetyEvent(school_id=sess.school_id, session_id=sess.id, student_id=user.id, direction="output", category=flagged, action="stopped", severity="medium"))
        success = status in ("ok", "safety_stop") or (status == "cancelled" and bool(answer))
        db.add(
            AIUsageLog(
                school_id=sess.school_id,
                class_id=sess.class_id,
                session_id=sess.id,
                student_id=user.id,
                provider_id=model.provider_id,
                model_id=model.id,
                model_name=model.model_id,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cache_write_tokens=cw_tok,
                cache_read_tokens=cr_tok,
                cost_usd=cost_of(model, in_tok, out_tok, cw_tok, cr_tok),
                success=success,
                error_code=error_code,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        )
        # 자문 모델 사용분은 그 모델 단가로 따로 기록한다(질문 수에는 세지 않음)
        for au in advisor_usage or []:
            adv_model = p.advisor
            if not adv_model or (au.get("model") and not au["model"].startswith(adv_model.model_id)):
                adv_model = (await db.execute(select(AIModel).where(AIModel.model_id == au.get("model")))).scalars().first() or adv_model
            if not adv_model:
                continue
            db.add(
                AIUsageLog(
                    school_id=sess.school_id,
                    class_id=sess.class_id,
                    session_id=sess.id,
                    student_id=user.id,
                    provider_id=adv_model.provider_id,
                    model_id=adv_model.id,
                    model_name=adv_model.model_id,
                    kind="advisor",
                    input_tokens=au.get("input_tokens", 0),
                    output_tokens=au.get("output_tokens", 0),
                    cache_write_tokens=au.get("cache_write_tokens", 0),
                    cache_read_tokens=au.get("cache_read_tokens", 0),
                    cost_usd=cost_of(adv_model, au.get("input_tokens", 0), au.get("output_tokens", 0), au.get("cache_write_tokens", 0), au.get("cache_read_tokens", 0)),
                    success=True,
                )
            )
        if status == "error":
            await log_error(db, "ai_error", f"{model.provider_id}/{model.model_id}: {error_code}", school_id=sess.school_id)
        await db.commit()
    hub.to_staff(sess.id, {"type": "ai_usage", "student_id": user.id})
