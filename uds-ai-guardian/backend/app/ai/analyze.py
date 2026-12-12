"""PHASE 4: 오류 묶음 하나를 AI 로 분석한다.

순서: AI 대상 기록 고르기(ai_eligible) → 중복 분석 확인 → 켜짐·키·비용 확인 → 코드 문맥(읽기 전용 복사본, 커밋 고정)
→ 호출 → 비용·토큰 기록(실패해도) → 결과 검증·저장 → 운영실에 ai_task.status 알림.
키가 없거나 꺼져 있으면 '분석 완료'로 보이지 않게 status=blocked 로만 남긴다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import AIRun, ErrorAnalysis, ErrorEvent, ErrorGroup, Service, ServiceRepo, SystemSetting
from . import budget, prompts, repo
from .provider import NoKey, get_provider, unwrap

log = logging.getLogger("guardian.ai")


async def _setting(db, key, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


def _primary(stack: str, files: list[str]) -> dict | None:
    """스택에서 저장소에 있는 마지막(가장 안쪽) 서비스 코드 프레임."""
    for f, line, fn in reversed(repo.frames(stack)):
        p = repo.resolve(files, f)
        if p and "site-packages" not in f and "guardian_monitor" not in f:
            return {"path": p, "line": line, "function": fn}
    return None


async def build_context(db: AsyncSession, g: ErrorGroup, svc: Service, r: ServiceRepo | None) -> dict:
    evs = list(await db.scalars(select(ErrorEvent).where(ErrorEvent.group_id == g.id, ErrorEvent.ai_eligible.is_(True))
                                .order_by(ErrorEvent.occurred_at.desc()).limit(3)))
    if not evs:
        raise LookupError("AI 로 보낼 수 있는 기록이 없습니다(가림 뒤 개인정보 의심 또는 info)")
    e = evs[0]
    ctx = {
        "group": {"title": g.title, "kind": g.kind, "source": g.source, "severity": g.severity,
                  "event_count": g.event_count, "first_seen_at": g.first_seen_at.isoformat(),
                  "last_seen_at": g.last_seen_at.isoformat(), "release": g.last_release},
        "event": {"error_type": e.error_type, "message": e.message[:2000], "stacktrace": e.stacktrace[:8000],
                  "location": e.location, "request_method": e.request_method, "request_path": e.request_path,
                  "http_status": e.http_status, "release": e.release, "browser": e.browser},
        "event_ids": [str(x.id) for x in evs], "snippets": [], "commit": "", "primary_location": None, "files": {},
    }
    if r is None:
        return ctx
    commit = repo.head(r.repo_path, r.default_branch)
    files = repo.ls_files(r.repo_path, commit)
    ctx["commit"] = commit
    prim = _primary(e.stacktrace, files)
    ctx["primary_location"] = prim
    budget_chars = get_settings().ai_context_max_chars
    seen = set()
    for f, line, fn in reversed(repo.frames(e.stacktrace)):
        p = repo.resolve(files, f)
        if not p or (p, line) in seen or "site-packages" in f:
            continue
        seen.add((p, line))
        text = repo.read(r.repo_path, commit, p, r.exclude_paths)
        if text is None:
            continue
        a, b, body = repo.window(text, line)
        if budget_chars - len(body) < 0:
            break
        budget_chars -= len(body)
        ctx["snippets"].append({"path": p, "from": a, "to": b, "body": body, "function": fn,
                                "log": repo.file_log(r.repo_path, commit, p)})
        if len(ctx["snippets"]) >= 4:
            break
    if prim:
        full = repo.read(r.repo_path, commit, prim["path"], r.exclude_paths)
        if full is not None:
            ctx["files"][prim["path"]] = full
    return ctx


def _hash(ctx: dict) -> str:
    key = {"t": ctx["group"]["title"], "s": ctx["event"]["stacktrace"][:3000], "c": ctx.get("commit", ""),
           "v": prompts.PROMPT_VERSION}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


def _clean(d: dict, ctx: dict) -> dict:
    """모델 출력 검증·정리: 없는 파일 경로는 빼고, 범위 밖 값은 고친다."""
    known = {s["path"] for s in ctx["snippets"]} | set(ctx["files"])
    out = dict(d)
    out["code_locations"] = [c for c in d.get("code_locations", []) if c.get("path") in known][:10]
    out["expected_files"] = [p for p in d.get("expected_files", []) if p in known][:10]
    out["confidence"] = max(0.0, min(1.0, float(d.get("confidence") or 0)))
    if out.get("fix_risk") not in ("low", "medium", "high", "special"):
        out["fix_risk"] = "high"
    for k in ("summary", "cause", "process", "reproducibility", "recommended_fix", "side_effects"):
        out[k] = str(d.get(k, ""))[:4000]
    for k in ("evidence", "functions", "affected_features", "needs_info"):
        out[k] = [str(x)[:500] for x in d.get(k, [])][:20]
    return out


async def analyze_group(db: AsyncSession, group_id: uuid.UUID, *, force: bool = False) -> ErrorAnalysis:
    g = await db.get(ErrorGroup, group_id)
    if g is None:
        raise LookupError("없는 오류 묶음")
    svc = await db.get(Service, g.service_id)
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))

    def blocked(msg: str, run: AIRun | None = None) -> ErrorAnalysis:
        a = ErrorAnalysis(service_id=svc.id, group_id=g.id, status="blocked", error=msg[:500],
                          ai_run_id=run.id if run else None)
        db.add(a)
        return a

    from .policy import policy
    pol = policy(svc)
    if not pol["ai_allowed"]:
        a = blocked("서비스 AI 정책: 이 서비스의 기록은 AI 로 보내지 않습니다")
        await db.commit()
        return a
    if pol["paused"]:
        a = blocked("이 서비스의 AI 호출이 일시 중지되어 있습니다(서비스 설정에서 재개)")
        await db.commit()
        return a
    try:
        ctx = await build_context(db, g, svc, r)
    except LookupError as e:
        a = blocked(str(e))
        await db.commit()
        return a
    ctx["kind"] = "analysis"
    ih = _hash(ctx)
    if not force:
        prev = await db.scalar(select(ErrorAnalysis).join(AIRun, AIRun.id == ErrorAnalysis.ai_run_id).where(
            ErrorAnalysis.group_id == g.id, ErrorAnalysis.status == "completed", AIRun.input_hash == ih))
        if prev is not None:
            return prev  # 같은 입력은 다시 분석하지 않음(중복 비용 방지)
    run = AIRun(service_id=svc.id, group_id=g.id, kind="analysis", provider=get_settings().ai_provider,
                prompt_version=prompts.PROMPT_VERSION, input_hash=ih, status="skipped_disabled")
    db.add(run)
    if not await _setting(db, "ai_analysis_enabled", False) or await _setting(db, "emergency_stop", False):
        run.error = "AI 분석이 꺼져 있거나 긴급 정지 중"
        await db.flush()
        a = blocked(run.error, run)
        await db.commit()
        return a
    reason = await budget.check(db)
    if reason:
        run.status, run.error = "skipped_budget", reason[:500]
        await db.flush()
        a = blocked(reason, run)
        await db.commit()
        return a
    try:
        prov = get_provider()
        if prov is None:
            raise NoKey("AI 제공자가 설정되지 않았습니다(GUARDIAN_AI_PROVIDER)")
    except NoKey as e:
        run.status, run.error = "blocked_no_key", str(e)[:500]
        await db.flush()
        a = blocked(str(e), run)
        await db.commit()
        return a
    run.provider, run.is_mock, run.model = prov.name, prov.is_mock, prov.model
    try:
        res = await prov.complete(system=prompts.SYSTEM_ANALYSIS, user=prompts.analysis_user(ctx),
                                  schema=prompts.ANALYSIS_SCHEMA, context=ctx)
    except Exception as e:  # noqa: BLE001
        err, partial = unwrap(e)
        if partial:
            _usage(run, partial)
        run.status = err.status if err else "failed"
        run.error = (str(err) if err else e.__class__.__name__)[:500]
        await db.flush()
        a = ErrorAnalysis(service_id=svc.id, group_id=g.id, ai_run_id=run.id, status="failed", error=run.error,
                          is_mock=prov.is_mock)
        db.add(a)
        await db.commit()
        await _notify(db, svc, a, "failed")
        return a
    _usage(run, res)
    run.status = "succeeded"
    await db.flush()
    d = _clean(res.data, ctx)
    a = ErrorAnalysis(service_id=svc.id, group_id=g.id, ai_run_id=run.id, status="completed", is_mock=res.is_mock,
                      summary=d["summary"], cause=d["cause"], process=d["process"], evidence=d["evidence"],
                      code_locations=d["code_locations"], functions=d["functions"],
                      affected_features=d["affected_features"], reproducibility=d["reproducibility"],
                      recommended_fix=d["recommended_fix"], expected_files=d["expected_files"],
                      side_effects=d["side_effects"], confidence=d["confidence"], fix_risk=d["fix_risk"],
                      needs_info=d["needs_info"], commit_sha=ctx.get("commit", ""), release=g.last_release,
                      context_files=[{"path": s["path"], "from": s["from"], "to": s["to"]} for s in ctx["snippets"]])
    db.add(a)
    await db.commit()
    await _notify(db, svc, a, "done")
    return a


def _usage(run: AIRun, res) -> None:
    u = res.usage
    run.model = res.model or run.model
    run.input_tokens, run.output_tokens = u.input_tokens, u.output_tokens
    run.cache_read_tokens, run.cache_write_tokens = u.cache_read_tokens, u.cache_write_tokens
    run.cost_usd = budget.cost_usd(run.model, u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens)
    run.duration_ms, run.stop_reason, run.request_id = res.duration_ms, res.stop_reason, res.request_id[:120]


async def _notify(db: AsyncSession, svc: Service, a: ErrorAnalysis, stage: str) -> None:
    """운영실 알림(ai_task.status). 시험용(mock) 결과는 제목에 '시험용 모의'를 붙인다(운영에서는 mock 을 켤 수 없음)."""
    from ..opsroom.contract import AiTaskStatus
    from ..opsroom.service import enqueue_delivery, queue_event
    link = f"{get_settings().public_base_url.rstrip('/')}/errors/{a.group_id}"
    env = AiTaskStatus(service_key=svc.key, link=link, task_id=a.id, stage=stage,  # type: ignore[arg-type]
                       summary=(("[시험용 모의] " if a.is_mock else "") + (a.summary or a.error))[:300])
    n = await queue_event(db, env, service_id=svc.id)
    await db.commit()
    enqueue_delivery(n.id)
