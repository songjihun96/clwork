"""여러 역할이 함께 쓰는 것: 건의하기, 공지, 첫 화면 강사 미리보기."""
from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Inquiry, Instructor, User
from ..security import current_user, rate_limit
from ..services import cert_fields_bulk, fields_map, inst_fields, is_pro, photo_url, region_str, review_stats
from ..util import ASK_TYPES, bad, clean, ds

router = APIRouter(prefix="/api", tags=["common"])


@router.get("/inquiries")
def my_inquiries(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Inquiry).where(Inquiry.user_id == u.id).order_by(Inquiry.created_at.desc())).all()
    out = [{"id": q.id, "type": q.type, "title": q.title, "body": q.body, "reply": q.reply, "status": q.status,
            "date": ds(q.created_at.date()), "new": bool(q.reply and not q.seen)} for q in rows]
    for q in rows:  # 본 답변은 읽음으로
        if q.reply and not q.seen:
            q.seen = True
    db.commit()
    return {"items": out, "types": ASK_TYPES}


@router.post("/inquiries")
def ask(body: dict = Body(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role == "admin":
        bad("관리자는 건의함에서 답변해요")
    rate_limit(db, f"ask:{u.id}", 10, 60 * 24, "오늘은 글을 너무 많이 보냈어요. 내일 다시 보내주세요")
    t = clean(body.get("type"))
    if t == "멤버십 신청" and u.role != "instructor":
        bad("프로 멤버십은 강사 계정에서 신청할 수 있어요")
    if t not in ASK_TYPES and t != "멤버십 신청":  # 멤버십 신청은 멤버십 화면에서만(카드 결제 전까지)
        t = ASK_TYPES[0]
    title, text = clean(body.get("title"), 80), clean(body.get("body"), 5000)
    if not title or not text:
        bad("제목과 내용을 입력해주세요")
    who = ""
    if u.teacher:
        who = f"{u.teacher.name} 선생님 · {u.teacher.school}"
    elif u.instructor:
        who = f"{u.instructor.name} 강사"
    db.add(Inquiry(user_id=u.id, role=u.role, who=who, type=t, title=title, body=text))
    db.commit()
    return {"ok": True}


@router.get("/public/landing")
def landing(db: Session = Depends(get_db)):
    """첫 화면 '강사 미리보기': 평점이 높은 강사 6명(점수·연락처는 넣지 않는다)."""
    fm = fields_map(db)
    insts = db.scalars(select(Instructor).join(User, User.id == Instructor.user_id)
                       .where(User.deleted.is_(False), User.suspended.is_(False), User.email_verified.is_(True))).all()
    insts = [p for p in insts if p.fields and p.appeal]
    st = review_stats(db, [p.user_id for p in insts])
    cf = cert_fields_bulk(db, [p.user_id for p in insts])
    insts.sort(key=lambda p: (-(1 if is_pro(p) and cf.get(p.user_id) else 0), -st.get(p.user_id, {}).get("avg", 0)))
    return {"instructors": [{"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "appeal": p.appeal,
                             "region": region_str(p), "cert": bool(is_pro(p) and cf.get(p.user_id)),
                             "fields": [fm[f].name for f in inst_fields(p) if f in fm][:3]} for p in insts[:6]],
            "count": len(insts)}
