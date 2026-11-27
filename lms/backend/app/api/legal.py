"""이용약관·개인정보 처리방침에 들어갈 사실 정보(누구나, 로그인 없이).

본문 문장은 화면(frontend/src/pages/Legal.jsx)에 있고, 여기서는 그 문장에 끼워 넣을 값만 준다.
- 운영자(사업자) 정보·개인정보 보호책임자: 서버 .env (SITE_OPERATOR 등). 비어 있는 칸은 보내지 않는다.
- 위탁 업체·국외 이전: 실제로 켜 둔 연동만(키가 있는 것만) 적는다 — 쓰지 않는 업체를 적지 않는다.
- 기관 주소로 보면 그 기관의 개인정보 보호책임자·추가 조항·탈퇴 후 보관 기간이 함께 나온다.

기관 관리자에게 서버 설정 이름을 보이지 않는 원칙은 그대로: 업체 '이름'과 '하는 일'만 내보낸다.
"""

from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import get_db, unscoped
from ..core.deps import resolve_tenant_via
from ..models import Tenant
from ..services import notify, payments, saas
from ..services.tenants import merged_settings

router = APIRouter(prefix="/api", tags=["legal"])


def _filled(d: dict) -> dict:
    return {k: v for k, v in d.items() if v}


def _sms_company() -> str:
    known = {"solapi": "솔라피", "coolsms": "솔라피(쿨에스엠에스)", "nhn": "NHN클라우드", "aligo": "알리고",
             "ncloud": "네이버클라우드", "sens": "네이버클라우드"}
    return known.get(config.SMS_PROVIDER.lower(), "문자 발송 대행 업체")


def _mail_company() -> str:
    host = config.SMTP_HOST.lower()
    for key, name in (("gmail", "Google"), ("google", "Google"), ("naver", "네이버"), ("daum", "카카오"),
                      ("kakao", "카카오"), ("ncloud", "네이버클라우드"), ("amazonaws", "Amazon Web Services"),
                      ("sendgrid", "Twilio SendGrid"), ("office365", "Microsoft"), ("outlook", "Microsoft")):
        if key in host:
            return name
    return "이메일 발송 대행 업체"


def processors() -> dict:
    """켜 둔 연동만. (위탁 업체, 국외 이전)"""
    out, overseas = [], []
    if config.SITE_HOSTING:
        out.append({"name": config.SITE_HOSTING, "task": "서버 운영, 회원 정보·학습 기록·파일 보관"})
    if config.STORAGE_BACKEND == "s3":
        ep = urlsplit(config.S3_ENDPOINT or "").netloc.lower()
        name = "네이버클라우드" if "ncloud" in ep else ("Amazon Web Services" if (not ep or "amazonaws" in ep) else "클라우드 저장소 업체")
        if name != config.SITE_HOSTING:
            out.append({"name": name, "task": "강의 영상·첨부 파일 보관"})
    if notify.channel_ready("email"):
        out.append({"name": _mail_company(), "task": "알림 이메일 발송"})
    if notify.channel_ready("sms"):
        out.append({"name": _sms_company(), "task": "알림 문자 발송"})
    if notify.channel_ready("kakao"):
        out.append({"name": "카카오", "task": "카카오 알림톡 발송"})
    if payments.status()["toss"]["ready"]:
        out.append({"name": "토스페이먼츠", "task": "유료 강의 결제·환불 처리"})
    if config.ANTHROPIC_API_KEY:
        overseas.append({"name": "Anthropic, PBC", "country": "미국", "task": "AI 기능(질문 답변·요약·채점 보조·과제 피드백·학습 코칭)",
                         "items": "AI 기능을 쓸 때 입력한 질문, 채점·피드백을 위한 답안·과제 글, 학습 통계(이름·연락처는 보내지 않음)",
                         "when": "AI 기능을 쓸 때마다 암호화된 통신으로 전송", "keep": "업체 정책에 따라 처리 후 일정 기간 내 삭제"})
    if config.OPENAI_API_KEY:
        overseas.append({"name": "OpenAI, L.L.C.", "country": "미국", "task": "강의 영상 자막 만들기(음성 인식)·AI 기능",
                         "items": "강의 영상의 음성, AI 기능을 쓸 때 입력한 글(이름·연락처는 보내지 않음)",
                         "when": "자막을 만들거나 AI 기능을 쓸 때 암호화된 통신으로 전송", "keep": "업체 정책에 따라 처리 후 일정 기간 내 삭제"})
    return {"processors": out, "overseas": overseas}


def _social() -> list:
    names = {"google": "Google", "kakao": "카카오", "naver": "네이버"}
    return [names[k] for k, v in config.OAUTH.items() if v.get("client_id") and k in names]


def _payments_on(db: Session) -> bool:
    """결제 조항(이용약관 제10조·처리방침 결제 항목)을 보일지. 예전엔 운영자 토스 키가 있을 때만 켜서
    연회비 무통장입금·강사 계좌/토스로 돈이 오가는데도 판매자 고지가 숨겨졌다(2026-11-26)."""
    if payments.status()["toss"]["ready"] or saas.bank_settings(db):
        return True
    from ..models import TenantPaymentConfig
    q = unscoped(select(TenantPaymentConfig.id).where(
        or_(TenantPaymentConfig.bank_enabled.is_(True), TenantPaymentConfig.toss_enabled.is_(True))).limit(1))
    return db.scalar(q) is not None


@router.get("/legal")
def legal_info(request: Request, db: Session = Depends(get_db), x_tenant: Optional[str] = Header(None)):
    tenant = None
    try:
        t, _ = resolve_tenant_via(db, request.headers.get("host", ""), x_tenant or request.query_params.get("tenant"))
        if t is not None and t.status == "active" and t.slug != config.GENERAL_TENANT:
            tenant = t
    except Exception:  # 기관을 못 찾아도 약관은 보여 준다
        tenant = None
    general = db.scalar(unscoped(select(Tenant).where(Tenant.slug == config.GENERAL_TENANT)))
    base = merged_settings(tenant or general) if (tenant or general) else None
    retention = int((base or {}).get("privacy", {}).get("retention_days_after_withdraw") or 365)
    out = {
        "site": config.PORTAL_TITLE,
        "url": config.PUBLIC_BASE_URL.rstrip("/"),
        "effective_date": config.LEGAL_EFFECTIVE_DATE,
        "instructor_effective_date": config.LEGAL_INSTRUCTOR_EFFECTIVE_DATE,
        "revised_date": config.LEGAL_REVISED_DATE,
        "operator": _filled({"name": config.SITE_OPERATOR, "ceo": config.SITE_OPERATOR_CEO, "biz_no": config.SITE_BIZ_NO,
                             "address": config.SITE_ADDRESS, "contact": config.SITE_CONTACT}),
        "officer": _filled({"name": config.PRIVACY_OFFICER, "contact": config.PRIVACY_OFFICER_CONTACT or config.SITE_CONTACT}),
        "hosting": config.SITE_HOSTING or None,
        "retention_days": retention,
        "social_login": _social(),
        "payments": _payments_on(db),
        # 강사 이용약관(/terms/instructor)에 들어가는 숫자 — 실제 계산(services/saas.py)과 같은 값
        "saas": {"grace_days": saas.GRACE_DAYS, "renew_window_days": saas.RENEW_WINDOW_DAYS, "notice_days": list(saas.NOTICE_DAYS),
                 "refund_full_days": saas.REFUND_FULL_DAYS, "refund_fee_pct": int(round(saas.REFUND_FEE_RATE * 100))},
        "tenant": None,
        **processors(),
    }
    if tenant is not None:
        lg = merged_settings(tenant).get("legal") or {}
        out["tenant"] = {"name": tenant.name, **_filled({
            "officer": (lg.get("privacy_officer") or "").strip(), "contact": (lg.get("privacy_contact") or "").strip(),
            "terms_extra": (lg.get("terms_extra") or "").strip(), "privacy_extra": (lg.get("privacy_extra") or "").strip()})}
        if tenant.plan_id:
            # 강사 기관은 강사가 판매자다 → 화면 아래에 판매자 정보를 따로 보여 준다(전자상거래법 표시 항목)
            from ..models import TenantPaymentConfig
            cfg = db.scalar(unscoped(select(TenantPaymentConfig).where(TenantPaymentConfig.tenant_id == tenant.id)))
            seller = {k: v for k, v in ((cfg.seller if cfg else {}) or {}).items() if v}
            out["tenant"]["seller"] = seller or None
    return out
