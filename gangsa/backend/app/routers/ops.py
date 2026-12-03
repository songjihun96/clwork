"""운영 점검 API: 화면 오류 신고·접속 기록(누구나), 학교 찾기(공개), 관리자 운영 점검 화면."""
import os
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, mailer
from ..db import get_db
from ..models import ErrorLog, User
from ..ops import add_pageview, mail_log, record_error, search_schools, traffic
from ..security import client_ip, current_user_optional, need_admin, rate_limit
from ..services import audit
from ..util import EMAIL_RE, bad, clean, email_norm

router = APIRouter(prefix="/api", tags=["ops"])


@router.post("/pv")
def pageview(body: dict = Body(...), u: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    path = clean(body.get("path"), 120)
    if not path.startswith("/"):
        return {"ok": True}
    add_pageview(db, path, clean(body.get("vid"), 64), u.role if u else "guest")
    return {"ok": True}


@router.post("/client-error")
def client_error(request: Request, body: dict = Body(...), u: User | None = Depends(current_user_optional),
                 db: Session = Depends(get_db)):
    rate_limit(db, f"cerr:{client_ip(request)}", 20, 10)
    msg = clean(body.get("message"), 400)
    if not msg:
        return {"ok": True}
    record_error("client", msg, clean(body.get("stack"), 4000), "PAGE", clean(body.get("path"), 200), u.id if u else None)
    return {"ok": True}


@router.get("/public/schools")
def schools(request: Request, q: str = "", track: str = "voc", db: Session = Depends(get_db)):
    rate_limit(db, f"school:{client_ip(request)}", 120, 10, "검색이 너무 많아요. 잠시 뒤에 다시 시도해주세요")
    return {"items": search_schools(q, "mid" if track == "mid" else "voc")}


# ---------------- 관리자: 운영 점검 ----------------
def _backup_state() -> dict:
    d = Path(config.env("BACKUP_DIR", "/srv/gangsa/backups"))
    files = sorted(d.glob("gangsa-*.dump")) if d.exists() else []
    last = files[-1] if files else None
    off = d / ".offsite-ok"
    return {"count": len(files), "last": last.name if last else "",
            "lastAt": datetime.fromtimestamp(last.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if last else "",
            "offsiteAt": datetime.fromtimestamp(off.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if off.exists() else ""}


@router.get("/admin/ops")
def ops(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    errs = db.scalars(select(ErrorLog).order_by(ErrorLog.resolved, ErrorLog.last_at.desc()).limit(60)).all()
    return {"traffic": traffic(db),
            "errors": [{"id": e.id, "kind": e.kind, "method": e.method, "path": e.path, "message": e.message,
                        "trace": e.trace[-3000:], "count": e.count, "first": e.first_at.strftime("%m-%d %H:%M"),
                        "last": e.last_at.strftime("%m-%d %H:%M"), "resolved": e.resolved} for e in errs],
            "mails": mail_log(db), "smtp": bool(config.SMTP_HOST), "mailFrom": config.MAIL_FROM,
            "backup": _backup_state(), "env": config.APP_ENV}


@router.post("/admin/errors/{eid}/resolve")
def resolve(eid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    e = db.get(ErrorLog, eid)
    if not e:
        raise HTTPException(404, "오류를 찾을 수 없어요")
    e.resolved = not e.resolved
    db.commit()
    return {"ok": True}


@router.post("/admin/mail-test")
def mail_test(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """교육청 메일 도달 확인용(명세서 8-1): 관리자가 적은 주소로 시험 메일을 보내고 결과를 바로 본다."""
    to = email_norm(body.get("to"))
    if not EMAIL_RE.match(to):
        bad("받는 주소를 확인해주세요")
    rate_limit(db, f"mailtest:{u.id}", 20, 60, "시험 메일은 1시간에 20통까지예요")
    if not config.SMTP_HOST:
        bad("메일 서버(SMTP)가 연결되지 않았어요")
    audit(db, u, "mail.test", to)
    db.commit()
    st = mailer.send(db, to, "메일 받기 시험", "강사잇다에서 보낸 시험 메일이에요.\n받은편지함(또는 스팸함)에 이 메일이 보이면 강사잇다 알림 메일을 받을 수 있어요.",
                     kind="mail_test", wait=True)
    row = mail_log(db, 1)[0]
    return {"status": st, "error": row["error"]}
