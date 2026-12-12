"""준비해에서 나가는 메일(선생님 계정 안내, 비밀번호 설정·찾기, 공지·게시판 알림).

backend/.env 와 같은 SMTP 값을 쓴다. 비어 있으면 메일을 보내지 않고 발송 기록에 실패로 남긴다.

    SMTP_HOST=smtp.naver.com
    SMTP_PORT=587
    SMTP_USER=계정@naver.com
    SMTP_PASSWORD=앱비밀번호
    SMTP_FROM=알림 전용 주소(비우면 SMTP_USER)
    SMTP_SSL=false

개발할 때는 MAIL_OUTBOX_DIR 를 정하면 실제로 보내지 않고 그 폴더에 .eml 로 저장한다.
"""

import os
import re
import smtplib
import threading
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Iterable, Tuple

TIMEOUT = 20
FROM_NAME = "준비해"


def _env(key: str, default: str = "") -> str:
    # " #주석"만 잘라낸다(비밀번호에 #이 들어갈 수 있음)
    return re.split(r"\s+#", os.getenv(key, default) or "", maxsplit=1)[0].strip()


def site_url() -> str:
    return (_env("READYHAE_SITE_URL") or "https://readyhae.ggm.kr").rstrip("/")


def is_ready() -> bool:
    if _env("MAIL_OUTBOX_DIR"):
        return True
    return bool(_env("SMTP_HOST") and (_env("SMTP_FROM") or _env("SMTP_USER")) and _env("SMTP_PASSWORD"))


def send(to_addr: str, subject: str, body: str) -> Tuple[bool, str]:
    if not (to_addr or "").strip():
        return False, "받는 사람 주소가 없습니다."
    sender = _env("SMTP_FROM") or _env("SMTP_USER") or "noreply@readyhae.ggm.kr"
    msg = EmailMessage()
    msg["From"] = formataddr((FROM_NAME, sender))
    msg["To"] = to_addr.strip()
    msg["Subject"] = subject
    msg.set_content(body)

    outbox = _env("MAIL_OUTBOX_DIR")
    if outbox:
        p = Path(outbox)
        p.mkdir(parents=True, exist_ok=True)
        (p / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".eml")).write_bytes(bytes(msg))
        return True, ""
    if not is_ready():
        return False, "메일 계정이 설정되지 않았습니다."
    try:
        port = int(_env("SMTP_PORT", "587") or 587)
        if _env("SMTP_SSL").lower() in ("1", "true", "yes"):
            server = smtplib.SMTP_SSL(_env("SMTP_HOST"), port, timeout=TIMEOUT)
        else:
            server = smtplib.SMTP(_env("SMTP_HOST"), port, timeout=TIMEOUT)
            server.starttls()
        with server:
            if _env("SMTP_USER"):
                server.login(_env("SMTP_USER"), _env("SMTP_PASSWORD"))
            server.send_message(msg)
        return True, ""
    except Exception as e:  # noqa: BLE001 — 메일 실패가 업무를 멈추면 안 된다
        return False, str(e)[:300]


def send_many_later(log_id: int, recipients: Iterable[str], subject: str, body: str) -> None:
    """알림 메일을 뒤에서 한 통씩 보내고, 끝나면 발송 기록(MailLog)에 실패 수를 적는다."""
    targets = [r for r in recipients if r]

    def run():
        from .database import SessionLocal
        from .models import MailLog

        failed, last_err = 0, ""
        for addr in targets:
            ok, err = send(addr, subject, body)
            if not ok:
                failed += 1
                last_err = err
        db = SessionLocal()
        try:
            log = db.get(MailLog, log_id)
            if log:
                log.failed = failed
                log.error = last_err
                db.commit()
        finally:
            db.close()

    threading.Thread(target=run, daemon=True).start()
