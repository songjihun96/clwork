"""알림 보내기.

  notify(...)       알림 하나를 만든다. 웹 알림은 바로 알림함에 넣고, 이메일·문자·알림톡·푸시는
                    발송 대기(NotificationDelivery)로 만든다. dedupe 가 같으면 다시 만들지 않는다.
  deliver_pending() 스케줄러가 대기 건을 실제로 보낸다. 실패하면 3번까지 다시 시도.

채널 설정(SMTP·문자 API 키)이 없으면 그 채널 발송은 'skipped(연결 대기)' 로 남는다.
사용자가 수신 거부한 채널은 보내지 않는다(웹 알림함은 예외 — 서비스 안내라서).
"""

import base64
import hashlib
import hmac
import re
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Iterable, Optional

import requests
from sqlalchemy import select

from ..core import config
from ..core.db import TenantScope, utcnow
from ..core.util import system_log
from ..models import (Notification, NotificationDelivery, NotificationTemplate,
                      PushSubscription, Tenant, User)

CHANNELS = ("inapp", "email", "sms", "kakao", "push")

# 기관이 따로 만들지 않았을 때 쓰는 기본 문구
DEFAULT_TEMPLATES = {
    "user.welcome": ("{{site}} 가입을 환영합니다", "{{name}}님, {{site}} 계정이 만들어졌습니다."),
    "enrollment.assigned": ("교육과정이 배정되었습니다", "{{name}}님께 '{{title}}' 과정이 배정되었습니다.{{due_line}}"),
    "enrollment.started": ("수강을 시작했습니다", "'{{title}}' 수강을 시작했습니다."),
    "due.reminder": ("수강 마감 {{days}}일 전입니다", "'{{title}}' 마감이 {{due}} 입니다. 현재 진행률 {{progress}}%."),
    "not_started.reminder": ("아직 수강을 시작하지 않았어요", "'{{title}}' 과정을 아직 시작하지 않았습니다.{{due_line}}"),
    "inactive.reminder": ("학습을 이어가 볼까요?", "{{days}}일 동안 학습 기록이 없습니다. '{{title}}' 을 이어서 들어 보세요."),
    "enrollment.completed": ("수강을 완료했습니다", "'{{title}}' 을 모두 마쳤습니다. 수고하셨습니다."),
    "exam.scheduled": ("시험 안내", "'{{title}}' 시험이 {{open}} 부터 열립니다."),
    "exam.result": ("시험 결과가 나왔습니다", "'{{title}}' 점수는 {{score}}점입니다({{result}})."),
    "assignment.due": ("과제 마감 안내", "'{{title}}' 과제 마감은 {{due}} 입니다."),
    "assignment.feedback": ("과제 피드백이 도착했습니다", "'{{title}}' 과제에 피드백이 등록되었습니다."),
    "assignment.resubmit": ("과제 재제출 요청", "'{{title}}' 과제 재제출 요청이 있습니다."),
    "qna.answered": ("질문에 답변이 달렸습니다", "'{{title}}' 질문에 답변이 등록되었습니다."),
    "inquiry.answered": ("문의 답변 안내", "'{{title}}' 문의에 답변이 등록되었습니다."),
    "course.changed": ("강의 변경 안내", "'{{title}}' 강의 내용이 변경되었습니다."),
    "announcement": ("{{title}}", "{{body}}"),
    "payment.paid": ("결제가 완료되었습니다", "'{{title}}' {{amount}}원 결제가 완료되었습니다."),
    "payment.failed": ("결제에 실패했습니다", "'{{title}}' 결제가 완료되지 않았습니다: {{reason}}"),
    "payment.refunded": ("환불이 처리되었습니다", "'{{title}}' {{amount}}원이 환불되었습니다."),
    "payment.awaiting_deposit": ("입금을 기다리고 있습니다", "'{{title}}' {{amount}}원을 {{due}}까지 {{bank}} 으로 입금해 주세요(입금자명: {{depositor}}). 입금이 확인되면 바로 수강할 수 있습니다."),
    "payment.deposit_expired": ("입금 기한이 지나 주문이 취소되었습니다", "'{{title}}' 주문의 입금 기한이 지나 취소되었습니다. 이미 입금하셨다면 판매자에게 문의해 주세요."),
    "entitlement.expiring": ("이용권 만료 안내", "'{{title}}' 이용권이 {{ends}} 에 만료됩니다."),
    "system.alert": ("[시스템] {{title}}", "{{body}}"),
    "saas.trial_ending": ("무료 체험이 {{days}}일 남았습니다", "{{site}} 무료 체험이 {{ends}}에 끝납니다. 연회비를 결제하면 만든 강의와 회원을 그대로 이어 씁니다."),
    "saas.expiring": ("연회비 기간이 {{days}}일 남았습니다", "{{site}} 이용 기간이 {{ends}}에 끝납니다. 관리 화면의 '이용권·연회비'에서 다음 해를 미리 결제할 수 있습니다."),
    "saas.grace": ("이용 기간이 끝났습니다(유예 중)", "{{site}} 이용 기간이 끝났습니다. {{until}}까지 결제하지 않으면 관리 기능과 새 판매가 잠깁니다."),
    "saas.awaiting_deposit": ("연회비 입금을 기다리고 있습니다", "{{site}} '{{title}}' {{amount}}원을 {{due}}까지 {{bank}} 으로 입금해 주세요(입금자명: {{depositor}}). 운영자가 입금을 확인하면 바로 이용 기간이 열립니다."),
    "saas.deposit_expired": ("연회비 입금 기한이 지나 신청이 취소되었습니다", "{{site}} '{{title}}' 무통장입금 신청이 입금 기한이 지나 취소되었습니다. 이미 입금하셨다면 운영자에게 알려 주세요."),
    "saas.refunded": ("연회비를 환불했습니다", "{{site}} '{{title}}' 결제에서 {{amount}}원을 환불했습니다. 카드 결제는 카드사 사정에 따라 며칠 걸릴 수 있습니다."),
    "saas.locked": ("관리 기능이 잠겼습니다", "{{site}} 이용 기간이 끝나 관리 기능과 새 판매가 잠겼습니다. 학습자는 이미 받은 강의를 계속 볼 수 있고, 연회비를 결제하면 바로 풀립니다."),
}


def render(text: str, ctx: dict) -> str:
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(ctx.get(m.group(1), "")), text or "")


def template_for(db, key: str, channel: str):
    t = db.scalar(select(NotificationTemplate).where(NotificationTemplate.key == key, NotificationTemplate.channel == channel))
    if t is None:
        t = db.scalar(select(NotificationTemplate).where(NotificationTemplate.key == key, NotificationTemplate.channel == "inapp"))
    if t is not None:
        return t.subject or "", t.body, t.kakao_template_code
    subj, body = DEFAULT_TEMPLATES.get(key, ("알림", "{{body}}"))
    return subj, body, None


def channel_ready(channel: str) -> bool:
    if channel == "inapp":
        return True
    if channel == "email":
        return bool(config.SMTP_HOST and config.SMTP_FROM)
    if channel == "sms":
        return bool(config.SMS_PROVIDER and config.SMS_API_KEY and config.SMS_API_SECRET and config.SMS_SENDER)
    if channel == "kakao":
        return bool(config.KAKAO_ALIMTALK_KEY and config.KAKAO_SENDER_KEY and config.SMS_API_KEY)
    if channel == "push":
        return bool(config.VAPID_PUBLIC_KEY and config.VAPID_PRIVATE_KEY and _has_pywebpush())
    return False


def _has_pywebpush() -> bool:
    try:
        import pywebpush  # noqa: F401
        return True
    except ImportError:
        return False


def channel_status() -> dict:
    reasons = {
        "email": "SMTP_HOST·SMTP_FROM 환경변수가 필요합니다.",
        "sms": "SMS_PROVIDER·SMS_API_KEY·SMS_API_SECRET·SMS_SENDER 가 필요합니다(문자 발송 업체 계약).",
        "kakao": "카카오 비즈니스 채널·알림톡 템플릿 승인 후 KAKAO_ALIMTALK_KEY·KAKAO_SENDER_KEY 가 필요합니다.",
        "push": "VAPID 키와 pywebpush 패키지가 필요합니다.",
    }
    return {c: {"ready": channel_ready(c), "reason": None if channel_ready(c) else reasons.get(c)} for c in CHANNELS}


def opted_out(user: User, channel: str, key: str) -> bool:
    prefs = (user.preferences or {}).get("notify", {})
    if channel == "inapp":
        return False
    if prefs.get(channel) is False:
        return True
    return key in (prefs.get("muted_keys") or [])


def notify(db, user: User, key: str, ctx: dict, channels: Optional[Iterable[str]] = None,
           dedupe: Optional[str] = None, link: Optional[str] = None, scheduled_at: Optional[datetime] = None) -> int:
    """만든 발송 건수(웹 알림 포함)를 돌려준다."""
    if user is None or user.status != "active":
        return 0
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    base = {"name": user.name, "site": (tenant.branding or {}).get("site_title") or (tenant.name if tenant else "LMS")}
    base.update(ctx)
    if "due_line" not in base:
        base["due_line"] = f" 마감: {base['due']}" if base.get("due") else ""
    channels = list(channels or ["inapp", "email"])
    dedupe = dedupe or f"{key}:{user.id}:{secrets.token_hex(6)}"
    made = 0
    for ch in channels:
        if ch not in CHANNELS or opted_out(user, ch, key):
            continue
        exists = db.scalar(select(NotificationDelivery.id).where(NotificationDelivery.dedupe_key == dedupe,
                                                                 NotificationDelivery.channel == ch))
        if exists:
            continue
        subj, body, _ = template_for(db, key, ch)
        subject, text = render(subj, base), render(body, base)
        if ch in ("email", "sms", "kakao") and tenant is not None:
            # 받은 사람이 바로 들어올 수 있게 주소를 붙인다(공용 주소면 기관까지 붙은 주소)
            from .tenants import tenant_url
            text = f"{text}\n\n바로가기: {tenant_url(db, tenant, link or '/')}"
        to = {"email": user.email, "sms": user.phone, "kakao": user.phone}.get(ch)
        d = NotificationDelivery(tenant_id=user.tenant_id, user_id=user.id, channel=ch, template_key=key,
                                 dedupe_key=dedupe, to_address=to, subject=subject[:200], body=text,
                                 scheduled_at=scheduled_at or utcnow(), status="queued")
        if ch == "inapp" and (scheduled_at is None or scheduled_at <= utcnow()):
            db.add(Notification(tenant_id=user.tenant_id, user_id=user.id, kind=key, title=subject[:200], body=text, link=link))
            d.status, d.sent_at, d.attempts = "sent", utcnow(), 1
        elif ch != "inapp" and not to and ch != "push":
            d.status, d.error = "skipped", "받을 주소(이메일·전화번호)가 없습니다."
        db.add(d)
        made += 1
    db.flush()
    return made


# ── 실제 발송 ───────────────────────────────────────────────
def _send_email(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.SMTP_FROM, to, subject
    msg.set_content(body)
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, 465, context=ssl.create_default_context(), timeout=20) as s:
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
            if config.SMTP_TLS:
                s.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)


def _solapi_headers() -> dict:
    # 솔라피 HMAC 인증: date + salt 를 시크릿으로 서명
    date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    salt = secrets.token_hex(16)
    sig = hmac.new(config.SMS_API_SECRET.encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
    return {"Authorization": f"HMAC-SHA256 apiKey={config.SMS_API_KEY}, date={date}, salt={salt}, signature={sig}",
            "Content-Type": "application/json"}


def _send_sms(to: str, body: str) -> None:
    if config.SMS_PROVIDER != "solapi":
        raise RuntimeError(f"지원하지 않는 문자 업체입니다: {config.SMS_PROVIDER}")
    msg = {"to": re.sub(r"\D", "", to), "from": config.SMS_SENDER, "text": body[:1000]}
    r = requests.post("https://api.solapi.com/messages/v4/send", json={"message": msg}, headers=_solapi_headers(), timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f"문자 발송 실패({r.status_code}): {r.text[:200]}")


def _send_kakao(to: str, body: str, template_code: Optional[str]) -> None:
    if not template_code:
        raise RuntimeError("알림톡은 승인된 템플릿 코드가 있어야 보낼 수 있습니다.")
    msg = {"to": re.sub(r"\D", "", to), "from": config.SMS_SENDER, "text": body,
           "kakaoOptions": {"pfId": config.KAKAO_SENDER_KEY, "templateId": template_code}}
    r = requests.post("https://api.solapi.com/messages/v4/send", json={"message": msg}, headers=_solapi_headers(), timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f"알림톡 발송 실패({r.status_code}): {r.text[:200]}")


def _send_push(db, user_id: int, title: str, body: str) -> None:
    from pywebpush import webpush  # 설치돼 있을 때만 여기까지 온다
    import json
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()
    if not subs:
        raise RuntimeError("등록된 푸시 구독이 없습니다.")
    for s in subs:
        webpush(subscription_info={"endpoint": s.endpoint, "keys": s.keys},
                data=json.dumps({"title": title, "body": body}),
                vapid_private_key=config.VAPID_PRIVATE_KEY, vapid_claims={"sub": f"mailto:{config.SMTP_FROM or 'admin@example.com'}"})


def deliver_pending(db, limit: int = 200) -> dict:
    """대기 중인 발송을 보낸다. 플랫폼 범위 세션으로 부른다."""
    now = utcnow()
    rows = db.scalars(select(NotificationDelivery).where(
        NotificationDelivery.status == "queued", NotificationDelivery.scheduled_at <= now,
        NotificationDelivery.attempts < 3).order_by(NotificationDelivery.id).limit(limit)).all()
    stats = {"sent": 0, "failed": 0, "skipped": 0}
    for d in rows:
        d.attempts += 1
        if d.channel == "inapp":
            db.add(Notification(tenant_id=d.tenant_id, user_id=d.user_id, kind=d.template_key, title=d.subject or "", body=d.body))
            d.status, d.sent_at = "sent", now
            stats["sent"] += 1
            continue
        if not channel_ready(d.channel):
            d.status, d.error = "skipped", "채널이 연결되지 않았습니다(연결 대기)."
            stats["skipped"] += 1
            continue
        try:
            if d.channel == "email":
                _send_email(d.to_address, d.subject or "", d.body or "")
            elif d.channel == "sms":
                _send_sms(d.to_address, d.body or "")
            elif d.channel == "kakao":
                with_scope = db.info.get("tenant_scope")
                db.info["tenant_scope"] = TenantScope(d.tenant_id)
                try:
                    _, _, code = template_for(db, d.template_key, "kakao")
                finally:
                    db.info["tenant_scope"] = with_scope
                _send_kakao(d.to_address, d.body or "", code)
            elif d.channel == "push":
                _send_push(db, d.user_id, d.subject or "", d.body or "")
            d.status, d.sent_at, d.error = "sent", utcnow(), None
            stats["sent"] += 1
        except Exception as exc:  # noqa: BLE001
            d.error = str(exc)[:500]
            if d.attempts >= 3:
                d.status = "failed"
                system_log("error", "notify", f"{d.channel} 발송 실패", {"delivery": d.id, "error": d.error[:200]}, d.tenant_id)
            else:
                d.scheduled_at = utcnow() + timedelta(minutes=5 * d.attempts)
            stats["failed"] += 1
    db.commit()
    return stats


def resend(d: NotificationDelivery) -> None:
    d.status, d.attempts, d.error, d.scheduled_at = "queued", 0, None, utcnow()
