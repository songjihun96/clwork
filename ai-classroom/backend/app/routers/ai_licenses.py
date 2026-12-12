"""Claude Code 등 외부 AI 개발 도구 이용권 관리.

관제 툴이 하는 일: 이용 방식·좌석·배정 기록, 기간·예산, 비용(실제·예상 구분) 집계, 학생·교사에게 이용 가능 여부 안내.
하지 않는 일: Claude 계정·비밀번호·API 키·로그인 세션·쿠키 수집, 대신 로그인, 계정 공유 중개.

미성년자 이용 정책을 최고 관리자가 확인·기록하기 전에는 이용 방식별 기능이 꺼져 있다(학교 관리자가 이용권을 만들거나 배정할 수 없음).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..deps import require_school_admin, require_student, require_super, require_teacher, staff_session
from ..models import AICostRecord, AILicense, AILicenseAssignment, School, SessionParticipant, SystemSetting, User, utcnow
from ..ratelimit import client_ip

router = APIRouter(tags=["ai-licenses"])
MODES = ("org_seat", "console_api", "personal")
MODE_LABEL = {"org_seat": "학교·조직 공식 좌석(Team·Enterprise 등)", "console_api": "Anthropic Console API 과금", "personal": "학생 개인 구독(배정 기록만)"}

# 2026-11-20 공식 문서 조사 요약(원문 링크). 정책은 바뀔 수 있으므로 최고 관리자가 직접 다시 확인하고 기록해야 기능이 켜진다.
POLICY_FINDINGS = [
    {
        "topic": "개인 구독(Pro/Max)의 이용 연령",
        "finding": "Anthropic 소비자 약관상 만 18세 이상만 이용할 수 있다. Claude Code 도 Pro 요금제에 포함되며 별도 예외는 없다. → 중·고등학생 개인 구독은 허용되지 않는 것으로 본다.",
        "sources": ["https://www.anthropic.com/legal/consumer-terms", "https://support.claude.com/en/articles/15591275-child-safety-guidance-for-developers"],
    },
    {
        "topic": "계정·좌석 공유",
        "finding": "Team 좌석은 '지정된 한 사람만' 쓸 수 있고 로그인 정보 공유가 금지된다. 소비자 약관도 계정·API 키 공유를 금지한다. → 공용 계정·좌석 돌려쓰기 금지.",
        "sources": ["https://support.claude.com/en/articles/12004354-purchasing-and-managing-seats-on-team-plans", "https://www.anthropic.com/legal/consumer-terms"],
    },
    {
        "topic": "학교·조직 좌석(Team·Enterprise)을 미성년자에게 배정",
        "finding": "공식 문서에 미성년자 좌석 배정 가능 여부가 명시되어 있지 않다. Claude for Education 은 대학용, Claude for Teachers(K-12)는 미국 교사용이며 학생은 이용자로 명시되지 않는다. → Anthropic 에 서면 확인 전까지 사용하지 않는다.",
        "sources": ["https://claude.com/solutions/education", "https://claude.com/solutions/teachers", "https://anthropic.com/legal/k12-terms"],
    },
    {
        "topic": "API 로 만든 서비스를 미성년자에게 제공",
        "finding": "'미성년자 대상 조직 가이드라인'의 안전 조치(연령 확인, 콘텐츠 검토, 모니터링·신고, 교육 자료, AI 사용 고지 등)를 지키는 조건으로 허용된다. 이 관제 툴의 AI 실습(서버가 중계)이 이 경우에 해당한다. Console 계정으로 학생 PC 에서 Claude Code 를 직접 쓰게 하는 것이 같은 조건으로 허용되는지는 명시되어 있지 않다.",
        "sources": ["https://support.claude.com/en/articles/9307344-responsible-use-of-anthropic-s-models-guidelines-for-organizations-serving-minors", "https://www.anthropic.com/legal/aup"],
    },
    {
        "topic": "Console 사용자별 키·한도·공식 사용량 데이터",
        "finding": "Console 조직에서 Claude Code 는 사용자별 키를 만들고, 'Claude Code' 워크스페이스는 사용자별 월 지출 한도를 지원한다. Admin API 의 사용량·비용 분석 API(베타)와 Claude Code 분석 API 로 사용자별 사용량·비용을 받을 수 있다(Team 요금제에는 Admin API 없음). → 이 관제 툴의 공식 데이터 자동 연동은 아직 구현하지 않았다(청구서 금액을 직접 입력).",
        "sources": ["https://platform.claude.com/docs/en/manage-claude/workspaces", "https://platform.claude.com/docs/en/manage-claude/usage-cost-analytics-api", "https://platform.claude.com/docs/en/manage-claude/analytics-api"],
    },
]
POLICY_KEY = "claude_code_policy"


async def policy_state(db: AsyncSession) -> dict:
    row = await db.get(SystemSetting, POLICY_KEY)
    state = row.value if row else {}
    modes = {m: {"verified": False, "allowed": False, "note": "", **(state.get("modes", {}).get(m) or {})} for m in MODES}
    return {"modes": modes, "verified_by": state.get("verified_by"), "verified_at": state.get("verified_at")}


async def mode_enabled(db: AsyncSession, mode: str) -> bool:
    m = (await policy_state(db))["modes"].get(mode) or {}
    return bool(m.get("verified") and m.get("allowed"))


def license_active(lic: AILicense, today: date | None = None) -> bool:
    today = today or date.today()
    return lic.status == "active" and lic.starts_on <= today <= lic.ends_on


async def license_out(db: AsyncSession, lic: AILicense) -> dict:
    assigned = (await db.execute(select(func.count()).select_from(AILicenseAssignment).where(AILicenseAssignment.license_id == lic.id, AILicenseAssignment.status == "active"))).scalar_one()
    return {
        "id": lic.id,
        "school_id": lic.school_id,
        "product": lic.product,
        "billing_mode": lic.billing_mode,
        "billing_mode_label": MODE_LABEL.get(lic.billing_mode, lic.billing_mode),
        "name": lic.name,
        "seats": lic.seats,
        "assigned": assigned,
        "unassigned": max(lic.seats - assigned, 0) if lic.seats else None,
        "starts_on": lic.starts_on,
        "ends_on": lic.ends_on,
        "active": license_active(lic),
        "status": lic.status,
        "monthly_budget_usd": float(lic.monthly_budget_usd or 0),
        "est_monthly_cost_usd": float(lic.est_monthly_cost_usd or 0),
        "note": lic.note,
    }


async def cost_summary(db: AsyncSession, school_id: int | None = None) -> list[dict]:
    stmt = select(AICostRecord.school_id, AICostRecord.month, AICostRecord.kind, func.sum(AICostRecord.amount_usd)).group_by(AICostRecord.school_id, AICostRecord.month, AICostRecord.kind)
    if school_id:
        stmt = stmt.where(AICostRecord.school_id == school_id)
    out: dict[tuple, dict] = {}
    for sid, month, kind, amount in (await db.execute(stmt)).all():
        d = out.setdefault((sid, month), {"school_id": sid, "month": month, "actual_usd": None, "estimate_usd": None})
        d["actual_usd" if kind == "actual" else "estimate_usd"] = float(amount or 0)
    return sorted(out.values(), key=lambda r: (r["month"], r["school_id"]), reverse=True)


# ── 최고 관리자: 정책 확인 기록·전체 현황 ─────────────────────


@router.get("/api/super/ai-licenses/policy")
async def get_policy(db: AsyncSession = Depends(get_db), _: User = Depends(require_super)):
    return {"findings": POLICY_FINDINGS, "researched_on": "2026-11-20", "state": await policy_state(db), "mode_labels": MODE_LABEL}


class ModeState(BaseModel):
    verified: bool
    allowed: bool
    note: str = Field(default="", max_length=2000)


class PolicyIn(BaseModel):
    modes: dict[str, ModeState]


@router.put("/api/super/ai-licenses/policy")
async def put_policy(body: PolicyIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    if set(body.modes) - set(MODES):
        raise HTTPException(400, "알 수 없는 이용 방식입니다.")
    for m, st in body.modes.items():
        if st.allowed and not st.verified:
            raise HTTPException(400, "공식 정책을 확인한 뒤에만 허용할 수 있습니다.")
        if st.allowed and not st.note.strip():
            raise HTTPException(400, f"{MODE_LABEL[m]}: 허용 근거(확인한 문서·답변)를 적어 주세요.")
    before = await policy_state(db)
    value = {"modes": {m: st.model_dump() for m, st in body.modes.items()}, "verified_by": actor.name, "verified_at": utcnow().isoformat()}
    row = await db.get(SystemSetting, POLICY_KEY)
    if row:
        row.value, row.updated_at = value, utcnow()
    else:
        db.add(SystemSetting(key=POLICY_KEY, value=value))
    await audit(db, actor, "ai_license.policy", school_id=None, target_type="setting", target_id=POLICY_KEY, details={"before": before["modes"], "after": value["modes"]}, ip=client_ip(request))
    await db.commit()
    return await policy_state(db)


@router.get("/api/super/ai-licenses")
async def all_licenses(db: AsyncSession = Depends(get_db), _: User = Depends(require_super)):
    schools = dict((await db.execute(select(School.id, School.name))).all())
    lics = (await db.execute(select(AILicense).order_by(AILicense.school_id, AILicense.id))).scalars().all()
    rows = [dict(await license_out(db, l), school_name=schools.get(l.school_id)) for l in lics]
    costs = await cost_summary(db)
    for c in costs:
        c["school_name"] = schools.get(c["school_id"])
        budget = sum(r["monthly_budget_usd"] for r in rows if r["school_id"] == c["school_id"] and r["active"])
        c["budget_usd"] = budget
        c["over_budget"] = bool(budget and c["actual_usd"] is not None and c["actual_usd"] > budget)
    return {"licenses": rows, "costs": costs, "state": await policy_state(db)}


# ── 학교 관리자 ────────────────────────────────────────────────


class LicenseIn(BaseModel):
    billing_mode: str = Field(pattern=r"^(org_seat|console_api|personal)$")
    name: str = Field(min_length=1, max_length=120)
    seats: int = Field(ge=0, le=100000, default=0)
    starts_on: date
    ends_on: date
    monthly_budget_usd: float = Field(ge=0, default=0)
    est_monthly_cost_usd: float = Field(ge=0, default=0)
    note: str | None = Field(default=None, max_length=2000)


class LicensePatch(BaseModel):
    name: str | None = None
    seats: int | None = Field(default=None, ge=0, le=100000)
    ends_on: date | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    est_monthly_cost_usd: float | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, pattern=r"^(active|ended)$")
    note: str | None = None


async def _school_license(db: AsyncSession, admin: User, lid: int) -> AILicense:
    lic = await db.get(AILicense, lid)
    if not lic or lic.school_id != admin.school_id:
        raise HTTPException(404, "이용권을 찾을 수 없습니다.")
    return lic


@router.get("/api/school/ai-licenses")
async def school_licenses(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    lics = (await db.execute(select(AILicense).where(AILicense.school_id == admin.school_id).order_by(AILicense.id.desc()))).scalars().all()
    records = (await db.execute(select(AICostRecord).where(AICostRecord.school_id == admin.school_id).order_by(AICostRecord.month.desc(), AICostRecord.id.desc()).limit(200))).scalars().all()
    return {
        "licenses": [await license_out(db, l) for l in lics],
        "cost_records": [{"id": r.id, "license_id": r.license_id, "month": r.month, "amount_usd": float(r.amount_usd), "kind": r.kind, "source": r.source, "note": r.note, "created_at": r.created_at} for r in records],
        "cost_summary": await cost_summary(db, admin.school_id),
        "state": await policy_state(db),
        "mode_labels": MODE_LABEL,
    }


@router.post("/api/school/ai-licenses")
async def create_license(body: LicenseIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    if not await mode_enabled(db, body.billing_mode):
        raise HTTPException(403, f"'{MODE_LABEL[body.billing_mode]}' 방식은 미성년자 이용 정책 확인 전이라 아직 쓸 수 없습니다. 서비스 운영자에게 문의하세요.")
    if body.ends_on < body.starts_on:
        raise HTTPException(400, "종료일이 시작일보다 빠릅니다.")
    lic = AILicense(school_id=admin.school_id, **body.model_dump(exclude={"monthly_budget_usd", "est_monthly_cost_usd"}), monthly_budget_usd=Decimal(str(body.monthly_budget_usd)), est_monthly_cost_usd=Decimal(str(body.est_monthly_cost_usd)))
    db.add(lic)
    await db.flush()
    await audit(db, admin, "ai_license.create", target_type="ai_license", target_id=lic.id, details=body.model_dump(mode="json"), ip=client_ip(request))
    await db.commit()
    return await license_out(db, lic)


@router.patch("/api/school/ai-licenses/{lid}")
async def patch_license(lid: int, body: LicensePatch, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    lic = await _school_license(db, admin, lid)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(lic, k, Decimal(str(v)) if k.endswith("_usd") else v)
    if lic.status == "ended":
        for a in (await db.execute(select(AILicenseAssignment).where(AILicenseAssignment.license_id == lic.id, AILicenseAssignment.status == "active"))).scalars().all():
            a.status, a.revoked_at = "revoked", utcnow()
    await audit(db, admin, "ai_license.update", target_type="ai_license", target_id=lic.id, details=body.model_dump(exclude_none=True, mode="json"), ip=client_ip(request))
    await db.commit()
    return await license_out(db, lic)


@router.get("/api/school/ai-licenses/{lid}/assignments")
async def assignments(lid: int, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    lic = await _school_license(db, admin, lid)
    rows = (
        await db.execute(select(AILicenseAssignment, User).join(User, User.id == AILicenseAssignment.user_id).where(AILicenseAssignment.license_id == lic.id).order_by(AILicenseAssignment.status, User.student_number))
    ).all()
    return [
        {"id": a.id, "user_id": u.id, "name": u.name, "student_number": u.student_number, "role": u.role, "status": a.status, "spend_limit_usd": float(a.spend_limit_usd) if a.spend_limit_usd is not None else None, "assigned_at": a.assigned_at, "revoked_at": a.revoked_at}
        for a, u in rows
    ]


class AssignIn(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=1000)
    spend_limit_usd: float | None = Field(default=None, ge=0)


@router.post("/api/school/ai-licenses/{lid}/assignments")
async def assign(lid: int, body: AssignIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    lic = await _school_license(db, admin, lid)
    if not await mode_enabled(db, lic.billing_mode):
        raise HTTPException(403, "이 이용 방식은 정책 확인 전이라 배정할 수 없습니다.")
    if not license_active(lic):
        raise HTTPException(409, "이용 기간이 아니거나 종료된 이용권입니다.")
    current = (await db.execute(select(func.count()).select_from(AILicenseAssignment).where(AILicenseAssignment.license_id == lic.id, AILicenseAssignment.status == "active"))).scalar_one()
    users = (await db.execute(select(User).where(User.id.in_(set(body.user_ids)), User.school_id == admin.school_id))).scalars().all()
    if len(users) != len(set(body.user_ids)):
        raise HTTPException(400, "학교에 없는 사용자가 포함되어 있습니다.")
    added = 0
    for u in users:
        dup = (
            await db.execute(
                select(AILicenseAssignment.id).join(AILicense, AILicense.id == AILicenseAssignment.license_id).where(
                    AILicenseAssignment.user_id == u.id, AILicenseAssignment.status == "active", AILicense.product == lic.product
                )
            )
        ).first()
        if dup:
            continue
        if lic.seats and current + added >= lic.seats:
            raise HTTPException(409, f"좌석이 부족합니다(전체 {lic.seats}석). 좌석을 늘리거나 다른 배정을 회수하세요.")
        db.add(AILicenseAssignment(license_id=lic.id, school_id=admin.school_id, user_id=u.id, spend_limit_usd=Decimal(str(body.spend_limit_usd)) if body.spend_limit_usd is not None else None))
        added += 1
    await audit(db, admin, "ai_license.assign", target_type="ai_license", target_id=lic.id, details={"user_ids": body.user_ids, "added": added}, ip=client_ip(request))
    await db.commit()
    return {"added": added}


@router.delete("/api/school/ai-licenses/{lid}/assignments/{aid}")
async def revoke(lid: int, aid: int, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    lic = await _school_license(db, admin, lid)
    a = await db.get(AILicenseAssignment, aid)
    if not a or a.license_id != lic.id:
        raise HTTPException(404, "배정 기록을 찾을 수 없습니다.")
    a.status, a.revoked_at = "revoked", utcnow()
    await audit(db, admin, "ai_license.revoke", target_type="ai_license", target_id=lic.id, details={"user_id": a.user_id}, ip=client_ip(request))
    await db.commit()
    return {"ok": True}


class CostIn(BaseModel):
    license_id: int | None = None
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    amount_usd: float = Field(ge=0)
    kind: str = Field(pattern=r"^(actual|estimate)$")
    note: str | None = Field(default=None, max_length=300)


@router.post("/api/school/ai-cost-records")
async def add_cost(body: CostIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    if body.license_id:
        await _school_license(db, admin, body.license_id)
    r = AICostRecord(school_id=admin.school_id, license_id=body.license_id, month=body.month, amount_usd=Decimal(str(body.amount_usd)), kind=body.kind, source="manual", note=body.note, created_by=admin.id)
    db.add(r)
    await audit(db, admin, "ai_cost.add", target_type="ai_cost", details=body.model_dump(), ip=client_ip(request))
    await db.commit()
    return {"id": r.id}


@router.delete("/api/school/ai-cost-records/{rid}")
async def delete_cost(rid: int, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    r = await db.get(AICostRecord, rid)
    if not r or r.school_id != admin.school_id:
        raise HTTPException(404, "기록을 찾을 수 없습니다.")
    await db.delete(r)
    await db.commit()
    return {"ok": True}


# ── 교사·학생 ──────────────────────────────────────────────────


async def _user_license(db: AsyncSession, user_id: int) -> dict | None:
    row = (
        await db.execute(
            select(AILicenseAssignment, AILicense).join(AILicense, AILicense.id == AILicenseAssignment.license_id).where(AILicenseAssignment.user_id == user_id, AILicenseAssignment.status == "active").order_by(AILicenseAssignment.id.desc())
        )
    ).first()
    if not row:
        return None
    a, lic = row
    return {
        "license_name": lic.name,
        "billing_mode": lic.billing_mode,
        "billing_mode_label": MODE_LABEL.get(lic.billing_mode),
        "active": license_active(lic),
        "starts_on": lic.starts_on,
        "ends_on": lic.ends_on,
        "spend_limit_usd": float(a.spend_limit_usd) if a.spend_limit_usd is not None else None,
    }


@router.get("/api/teacher/sessions/{session_id}/ai-licenses")
async def session_licenses(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    parts = (
        await db.execute(select(SessionParticipant, User).join(User, User.id == SessionParticipant.student_id).where(SessionParticipant.session_id == sess.id).order_by(User.student_number))
    ).all()
    out = []
    for p, u in parts:
        out.append({"student_id": u.id, "name": u.name, "student_number": u.student_number, "license": await _user_license(db, u.id)})
    return {"students": out, "state": await policy_state(db), "mode_labels": MODE_LABEL}


GUIDE = {
    "org_seat": "학교가 배정한 공식 좌석이에요. 학교에서 안내한 내 계정으로만 로그인하고, 다른 친구와 계정을 함께 쓰면 안 돼요.",
    "console_api": "학교가 관리하는 Console 계정의 내 전용 키로 Claude Code 를 써요. 키는 다른 사람에게 보여 주거나 웹사이트 코드에 넣으면 안 돼요.",
    "personal": "개인 구독으로 이용해요. 관제 툴은 계정 정보를 받지 않아요.",
}


@router.get("/api/student/ai-license")
async def my_license(student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    lic = await _user_license(db, student.id)
    return {
        "license": lic,
        "guide": GUIDE.get(lic["billing_mode"]) if lic else "아직 Claude Code 이용권이 배정되지 않았어요. 수업에서 쓰려면 선생님께 문의하세요.",
        "never": "관제 툴은 Claude 계정 비밀번호·로그인 정보·API 키를 묻지 않아요. 누가 요청하면 선생님께 알려 주세요.",
    }
