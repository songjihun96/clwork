"""메일 보내기. SMTP 가 없으면 mail_log 에만 남긴다(개발·연결 전).

알림 메일에는 수신 거부 링크를 붙이고, 수신 거부한 사람에게는 보내지 않는다.
인증코드·비밀번호·가입 확인 메일(kind 가 ESSENTIAL)은 수신 거부와 상관없이 보낸다.
"""
import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from sqlalchemy.orm import Session

from . import config
from .models import MailLog, User

log = logging.getLogger("gangsa.mail")
# teacher_code_issued: 관리자가 승인한 교사인증코드(2026-12-06). teacher_code 는 예전 교육청 메일 코드(지금은 안 보냄)
ESSENTIAL = {"verify_email", "teacher_code", "teacher_code_issued", "reset_pw", "admin_invite"}
NO_LINK = {"teacher_code"}  # 본문·바닥글에 링크를 하나도 넣지 않는 메일


def _send_smtp(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["From"] = f"{config.SERVICE_NAME} <{config.MAIL_FROM}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=(config.MAIL_FROM.split("@")[-1] or "localhost"))
    msg.set_content(body)
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, 465, context=ssl.create_default_context(), timeout=20) as s:
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
            if config.SMTP_STARTTLS:
                s.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)


def send(db: Session, to: str, subject: str, body: str, kind: str = "", user: User | None = None,
         wait: bool = False) -> str:
    """보내고 상태를 돌려준다(sent / logged / skipped / failed)."""
    if not to or to.endswith("@deleted.invalid"):
        return "skipped"
    if user is not None and kind not in ESSENTIAL:
        if user.unsubscribed or user.deleted or user.suspended:
            db.add(MailLog(to=to, subject=subject, body="", kind=kind, status="skipped", error="수신 거부"))
            db.commit()
            return "skipped"
        from .security import make_token
        tok = make_token("unsub", user.id, minutes=60 * 24 * 365)
        body += f"\n\n—\n이런 알림 메일을 그만 받으려면: {config.PUBLIC_BASE_URL}/unsubscribe?token={tok}"
    if kind in NO_LINK:
        # 교육청 메일로 가는 인증코드 메일에는 사이트 주소를 넣지 않는다(ggm.kr 이 스팸 링크 목록에 올라 있어 차단될 수 있음)
        body += f"\n\n{config.SERVICE_NAME} · 현직 교사가 검증한 강사님들"
    else:
        body += f"\n\n{config.SERVICE_NAME} · 현직 교사가 검증한 강사님들\n{config.PUBLIC_BASE_URL}"
    subject = f"[{config.SERVICE_NAME}] {subject}"
    # 운영에서는 인증코드·비밀번호·초대 링크가 든 본문은 DB 에 남기지 않는다(DB 가 새도 링크를 못 쓰게)
    kept = "(본문 생략: 인증·비밀번호 메일)" if (config.IS_PRODUCTION and kind in ESSENTIAL) else body
    row = MailLog(to=to, subject=subject, body=kept, kind=kind, status="logged")
    db.add(row)
    db.commit()
    if not config.SMTP_HOST:
        log.info("메일(SMTP 없음, 기록만) → %s | %s\n%s", to, subject, body)
        return "logged"

    rid = row.id

    def work():
        from .db import SessionLocal
        s = SessionLocal()
        try:
            _send_smtp(to, subject, body)
            st, err = "sent", ""
        except Exception as e:  # noqa: BLE001 — 메일 실패로 서비스가 멈추면 안 된다
            log.warning("메일 실패 %s: %s", to, e)
            st, err = "failed", str(e)[:300]
        r = s.get(MailLog, rid)
        if r:
            r.status, r.error = st, err
            s.commit()
        s.close()

    if wait or config.IS_TEST:
        work()
        r = db.get(MailLog, rid)
        db.refresh(r)
        return r.status
    threading.Thread(target=work, daemon=True).start()
    return "queued"


def to_user(db: Session, user: User | None, subject: str, body: str, kind: str):
    if not user:
        return
    send(db, user.email, subject, body, kind=kind, user=user)
