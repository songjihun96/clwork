"""비동기 학습 소통: 게시판·Q&A·댓글·추천·신고·1:1 문의·후기·만족도 조사.
(실시간 채팅·화상은 범위 밖)"""

import csv
import io
import secrets
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, principal, require, tenant_db
from ..core.errors import bad_request, conflict, forbidden, not_found
from ..core.security import sha256
from ..core.util import audit, paginate, to_dict
from ..models import (Attachment, Board, Comment, Course, Inquiry, InquiryReply,
                      Post, PostLike, Report, Review, Survey, SurveyResponse, User)
from ..services import access, exports, gamification, notify
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key
from ..services.tenants import merged_settings

router = APIRouter(prefix="/api", tags=["community"])


def _forbidden_words(db: Session) -> List[str]:
    return [w for w in merged_settings(db.info["tenant"])["community"].get("forbidden_words", []) if w]


def _check_words(db: Session, *texts: str) -> None:
    bad = [w for w in _forbidden_words(db) if any(w in (t or "") for t in texts)]
    if bad:
        raise bad_request(f"사용할 수 없는 단어가 들어 있습니다: {', '.join(bad[:3])}", "forbidden_word")


def _author(db: Session, uid: Optional[int]) -> dict:
    u = db.get(User, uid) if uid else None
    return {"id": u.id, "name": u.name} if u else {"id": None, "name": "(알 수 없음)"}


def _moderator(p: Principal, board: Board) -> bool:
    if p.scope_of("board.moderate") == "tenant":
        return True
    return bool(board.course_id and p.can_for_course("board.moderate", board.course_id))


def _board(db: Session, p: Principal, bid: int) -> Board:
    b = db.get(Board, bid)
    if b is None:
        raise not_found("게시판")
    if b.course_id:
        ok, why = access.can_view(db, p, db.get(Course, b.course_id))
        if not ok:
            raise forbidden(why)
    return b


# ── 게시판 ──────────────────────────────────────────────────
@router.get("/boards")
def boards(course_id: Optional[int] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    stmt = select(Board)
    if course_id:
        c = db.get(Course, course_id)
        if c is None:
            raise not_found("강의")
        ok, why = access.can_view(db, p, c)
        if not ok:
            raise forbidden(why)
        stmt = stmt.where(Board.course_id == course_id)
        # 강의 게시판(Q&A·자유)은 처음 열 때 만든다
        if not db.scalar(stmt.limit(1)):
            for key, name, kind in (("qna", "질문과 답변", "qna"), ("free", "강의 게시판", "free")):
                db.add(Board(course_id=course_id, key=key, name=name, kind=kind))
            db.commit()
    else:
        stmt = stmt.where(Board.course_id.is_(None))
    return {"items": [to_dict(b) for b in db.scalars(stmt.order_by(Board.id))]}


class BoardIn(BaseModel):
    key: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)
    kind: str = Field("free", pattern="^(notice|qna|free)$")
    course_id: Optional[int] = None
    write_perm: Optional[str] = None
    allow_attachments: bool = True


@router.post("/admin/boards")
def create_board(body: BoardIn, p: Principal = Depends(require("board.moderate")), db: Session = Depends(tenant_db)):
    if body.course_id and not p.can_for_course("board.moderate", body.course_id) and p.scope_of("board.moderate") != "tenant":
        raise forbidden()
    b = Board(**body.model_dump())
    db.add(b)
    try:
        db.commit()
    except IntegrityError:
        raise conflict("같은 키의 게시판이 있습니다.")
    return to_dict(b)


@router.get("/boards/{bid}/posts")
def list_posts(bid: int, q: Optional[str] = None, category: Optional[str] = None, answer_status: Optional[str] = None,
               lesson_id: Optional[int] = None, page: int = 1, size: int = 20,
               p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    b = _board(db, p, bid)
    stmt = select(Post).where(Post.board_id == bid, Post.deleted_at.is_(None))
    if not _moderator(p, b):
        stmt = stmt.where(or_(Post.hidden.is_(False), Post.author_id == p.id))
    if q:
        stmt = stmt.where(or_(Post.title.ilike(f"%{q}%"), Post.body.ilike(f"%{q}%")))
    if category:
        stmt = stmt.where(Post.category == category)
    if answer_status:
        stmt = stmt.where(Post.answer_status == answer_status)
    if lesson_id:
        stmt = stmt.where(Post.lesson_id == lesson_id)
    res = paginate(db, stmt.order_by(Post.pinned.desc(), Post.created_at.desc()), page, size,
                   mapper=lambda x: {**to_dict(x, exclude=("body",)), "author": _author(db, x.author_id),
                                     "excerpt": (x.body or "")[:120]})
    res["board"] = to_dict(b)
    return res


class PostIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50000)
    category: Optional[str] = Field(None, max_length=60)
    pinned: bool = False
    lesson_id: Optional[int] = None
    video_at: Optional[float] = Field(None, ge=0)


@router.post("/boards/{bid}/posts")
def create_post(bid: int, body: PostIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    b = _board(db, p, bid)
    if b.write_perm and not (p.can(b.write_perm) or _moderator(p, b)):
        raise forbidden("이 게시판에 글을 쓸 권한이 없습니다.")
    _check_words(db, body.title, body.body)
    post = Post(board_id=bid, author_id=p.id, title=body.title, body=body.body, category=body.category,
                pinned=body.pinned and _moderator(p, b), lesson_id=body.lesson_id, video_at=body.video_at,
                answer_status="open" if b.kind == "qna" else None)
    db.add(post)
    db.commit()
    return to_dict(post)


def _post(db: Session, p: Principal, pid: int):
    post = db.get(Post, pid)
    if post is None or post.deleted_at:
        raise not_found("글")
    b = _board(db, p, post.board_id)
    if post.hidden and not (_moderator(p, b) or post.author_id == p.id):
        raise not_found("글")
    return post, b


def _attachments(db: Session, owner_type: str, oid: int) -> list:
    return [{"id": a.id, "filename": a.filename, "size": a.size, "url": f"/api/attachments/{a.id}"}
            for a in db.scalars(select(Attachment).where(Attachment.owner_type == owner_type, Attachment.owner_id == oid))]


@router.get("/posts/{pid}")
def get_post(pid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    post.views += 1
    db.commit()
    comments = [{**to_dict(c), "author": _author(db, c.author_id), "body": "(삭제된 댓글)" if c.deleted_at else c.body}
                for c in db.scalars(select(Comment).where(Comment.post_id == pid).order_by(Comment.id))
                if not c.hidden or _moderator(p, b) or c.author_id == p.id]
    liked = bool(db.scalar(select(PostLike.id).where(PostLike.post_id == pid, PostLike.user_id == p.id)))
    return {**to_dict(post), "author": _author(db, post.author_id), "board": to_dict(b), "comments": comments,
            "attachments": _attachments(db, "post", pid), "liked": liked, "can_moderate": _moderator(p, b),
            "is_author": post.author_id == p.id}


@router.patch("/posts/{pid}")
def edit_post(pid: int, body: PostIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    if post.author_id != p.id and not _moderator(p, b):
        raise forbidden("본인 글만 고칠 수 있습니다.")
    _check_words(db, body.title, body.body)
    post.title, post.body, post.category = body.title, body.body, body.category
    if _moderator(p, b):
        post.pinned = body.pinned
    db.commit()
    return to_dict(post)


@router.delete("/posts/{pid}")
def delete_post(pid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    if post.author_id != p.id and not _moderator(p, b):
        raise forbidden("본인 글만 지울 수 있습니다.")
    post.deleted_at = utcnow()
    if post.author_id != p.id:
        audit(db, p, "board.delete", "post", pid, f"게시글 삭제(관리) {post.title}")
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/attachments")
def attach(pid: int, file: UploadFile = File(...), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    if post.author_id != p.id:
        raise forbidden()
    if not b.allow_attachments:
        raise forbidden("첨부를 허용하지 않는 게시판입니다.")
    return _save_attachment(db, p, "post", pid, file)


def _save_attachment(db: Session, p: Principal, owner_type: str, oid: int, file: UploadFile) -> dict:
    if db.scalar(select(func.count()).select_from(Attachment).where(Attachment.owner_type == owner_type,
                                                                   Attachment.owner_id == oid)) >= 5:
        raise bad_request("첨부는 5개까지입니다.")
    name = (file.filename or "file").replace("\\", "/").split("/")[-1][:200]
    head = file.file.read(2048)
    why = check_upload(name, head, DOC_TYPES)
    if why:
        raise bad_request(why, "bad_file")
    file.file.seek(0)
    data = file.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise bad_request("첨부는 20MB 이하여야 합니다.")
    key = tenant_key(db.info["tenant"].id, "attachments", owner_type, f"{secrets.token_hex(8)}.{ext_of(name)}")
    storage().save_bytes(key, data)
    a = Attachment(owner_type=owner_type, owner_id=oid, file_key=key, filename=name, mime=mime_for(name), size=len(data),
                   uploaded_by=p.id)
    db.add(a)
    from ..models import StoredFile
    db.add(StoredFile(key=key, kind="attachment", size=len(data), owner_type=owner_type, owner_id=oid))
    db.commit()
    return {"id": a.id, "filename": name, "url": f"/api/attachments/{a.id}"}


@router.get("/attachments/{aid}")
def download_attachment(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = db.get(Attachment, aid)
    if a is None:
        raise not_found("첨부")
    if a.owner_type == "post":
        _post(db, p, a.owner_id)
    elif a.owner_type in ("inquiry", "inquiry_reply"):
        iid = a.owner_id if a.owner_type == "inquiry" else db.get(InquiryReply, a.owner_id).inquiry_id
        _inquiry(db, p, iid)
    return Response(storage().read_bytes(a.file_key), media_type=a.mime,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(a.filename)}"})


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    parent_id: Optional[int] = None


@router.post("/posts/{pid}/comments")
def add_comment(pid: int, body: CommentIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    _check_words(db, body.body)
    if body.parent_id:
        parent = db.get(Comment, body.parent_id)
        if parent is None or parent.post_id != pid:
            raise bad_request("댓글을 찾을 수 없습니다.")
        if parent.parent_id:
            raise bad_request("대댓글에는 답글을 달 수 없습니다.")
    staff = b.kind == "qna" and (_moderator(p, b) or (b.course_id and access.is_staff_for(p, b.course_id)))
    c = Comment(post_id=pid, parent_id=body.parent_id, author_id=p.id, body=body.body, is_staff_answer=bool(staff))
    db.add(c)
    post.comments_count += 1
    if b.kind == "qna" and post.author_id != p.id and post.answer_status == "open":
        post.answer_status = "answered"
        notify.notify(db, db.get(User, post.author_id), "qna.answered", {"title": post.title},
                      dedupe=f"qna-answered:{pid}", link=f"/posts/{pid}")
    db.commit()
    return {**to_dict(c), "author": _author(db, p.id)}


@router.delete("/comments/{cid}")
def delete_comment(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Comment, cid)
    if c is None:
        raise not_found("댓글")
    post, b = _post(db, p, c.post_id)
    if c.author_id != p.id and not _moderator(p, b):
        raise forbidden()
    c.deleted_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/accept/{cid}")
def accept_answer(pid: int, cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, b = _post(db, p, pid)
    if post.author_id != p.id and not _moderator(p, b):
        raise forbidden("질문한 사람만 답변을 채택할 수 있습니다.")
    c = db.get(Comment, cid)
    if c is None or c.post_id != pid:
        raise not_found("댓글")
    post.accepted_comment_id, post.answer_status = cid, "resolved"
    if c.author_id and c.author_id != post.author_id:
        gamification.award(db, c.author_id, "qna_answer_accepted", f"accept:{pid}")
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/like")
def like(pid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    post, _ = _post(db, p, pid)
    existing = db.scalar(select(PostLike).where(PostLike.post_id == pid, PostLike.user_id == p.id))
    if existing:
        db.delete(existing)
        post.likes = max(0, post.likes - 1)
        liked = False
    else:
        db.add(PostLike(post_id=pid, user_id=p.id))
        post.likes += 1
        liked = True
    db.commit()
    return {"liked": liked, "likes": post.likes}


class ReportIn(BaseModel):
    target_type: str = Field(pattern="^(post|comment|review)$")
    target_id: int
    reason: str = Field(min_length=2, max_length=300)


@router.post("/reports")
def report(body: ReportIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    model = {"post": Post, "comment": Comment, "review": Review}[body.target_type]
    if not db.get(model, body.target_id):
        raise not_found("신고 대상")
    db.add(Report(reporter_id=p.id, **body.model_dump()))
    try:
        db.commit()
    except IntegrityError:
        raise conflict("이미 신고했습니다.")
    return {"ok": True}


@router.get("/admin/reports")
def list_reports(status: str = "open", p: Principal = Depends(require("board.moderate")), db: Session = Depends(tenant_db)):
    out = []
    for r in db.scalars(select(Report).where(Report.status == status).order_by(Report.id.desc()).limit(300)):
        model = {"post": Post, "comment": Comment, "review": Review}[r.target_type]
        t = db.get(model, r.target_id)
        out.append({**to_dict(r), "reporter": _author(db, r.reporter_id),
                    "target": {"text": (getattr(t, "title", None) or getattr(t, "body", None) or "")[:200] if t else None,
                               "author": _author(db, getattr(t, "author_id", None) or getattr(t, "user_id", None)) if t else None,
                               "hidden": getattr(t, "hidden", None)}})
    return {"items": out}


class ModerateIn(BaseModel):
    action: str = Field(pattern="^(hide|unhide|delete|dismiss)$")
    reason: Optional[str] = Field(None, max_length=200)


@router.post("/admin/moderate/{target_type}/{tid}")
def moderate(target_type: str, tid: int, body: ModerateIn, p: Principal = Depends(require("board.moderate")),
             db: Session = Depends(tenant_db)):
    model = {"post": Post, "comment": Comment, "review": Review}.get(target_type)
    if model is None:
        raise not_found("대상")
    t = db.get(model, tid)
    if t is None:
        raise not_found("대상")
    if body.action in ("hide", "unhide"):
        t.hidden = body.action == "hide"
        if target_type == "post":
            t.hidden_reason = body.reason
    elif body.action == "delete" and hasattr(t, "deleted_at"):
        t.deleted_at = utcnow()
    elif body.action == "delete":
        db.delete(t)
    for r in db.scalars(select(Report).where(Report.target_type == target_type, Report.target_id == tid, Report.status == "open")):
        r.status, r.handled_by = ("dismissed" if body.action in ("dismiss", "unhide") else "hidden"), p.id
    audit(db, p, f"board.{body.action}", target_type, tid, f"게시물 관리 {body.action}: {body.reason or ''}")
    db.commit()
    return {"ok": True}


# ── 1:1 문의 ────────────────────────────────────────────────
class InquiryIn(BaseModel):
    category: str = Field("general", pattern="^(general|payment|technical|course|account)$")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    course_id: Optional[int] = None


def _inquiry(db: Session, p: Principal, iid: int) -> Inquiry:
    q = db.get(Inquiry, iid)
    if q is None or (q.user_id != p.id and not p.can("inquiry.manage") and q.assignee_id != p.id):
        raise not_found("문의")
    return q


@router.get("/inquiries")
def my_inquiries(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(q) for q in db.scalars(select(Inquiry).where(Inquiry.user_id == p.id).order_by(Inquiry.id.desc()))]}


@router.post("/inquiries")
def create_inquiry(body: InquiryIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = Inquiry(user_id=p.id, **body.model_dump())
    db.add(q)
    db.commit()
    return to_dict(q)


@router.post("/inquiries/{iid}/attachments")
def inquiry_attach(iid: int, file: UploadFile = File(...), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = _inquiry(db, p, iid)
    if q.user_id != p.id:
        raise forbidden()
    return _save_attachment(db, p, "inquiry", iid, file)


@router.get("/inquiries/{iid}")
def get_inquiry(iid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = _inquiry(db, p, iid)
    return {**to_dict(q), "user": _author(db, q.user_id), "attachments": _attachments(db, "inquiry", iid),
            "replies": [{**to_dict(r), "author": _author(db, r.author_id)}
                        for r in db.scalars(select(InquiryReply).where(InquiryReply.inquiry_id == iid).order_by(InquiryReply.id))]}


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    close: bool = False


@router.post("/inquiries/{iid}/replies")
def reply_inquiry(iid: int, body: ReplyIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = _inquiry(db, p, iid)
    staff = q.user_id != p.id
    db.add(InquiryReply(inquiry_id=iid, author_id=p.id, body=body.body, staff=staff))
    if staff:
        q.status = "closed" if body.close else "answered"
        notify.notify(db, db.get(User, q.user_id), "inquiry.answered", {"title": q.title},
                      dedupe=f"inq:{iid}:{secrets.token_hex(3)}", link=f"/inquiries/{iid}")
    else:
        q.status = "closed" if body.close else ("assigned" if q.assignee_id else "open")
    db.commit()
    return {"ok": True, "status": q.status}


@router.get("/admin/inquiries")
def admin_inquiries(status: Optional[str] = None, category: Optional[str] = None, page: int = 1, size: int = 30,
                    p: Principal = Depends(require("inquiry.manage")), db: Session = Depends(tenant_db)):
    stmt = select(Inquiry)
    if status:
        stmt = stmt.where(Inquiry.status == status)
    if category:
        stmt = stmt.where(Inquiry.category == category)
    return paginate(db, stmt.order_by(Inquiry.id.desc()), page, size,
                    mapper=lambda q: {**to_dict(q), "user": _author(db, q.user_id), "assignee": _author(db, q.assignee_id)})


class AssignInquiryIn(BaseModel):
    assignee_id: int


@router.post("/admin/inquiries/{iid}/assign")
def assign_inquiry(iid: int, body: AssignInquiryIn, p: Principal = Depends(require("inquiry.manage")),
                   db: Session = Depends(tenant_db)):
    q = _inquiry(db, p, iid)
    if not db.get(User, body.assignee_id):
        raise not_found("담당자")
    q.assignee_id, q.status = body.assignee_id, "assigned" if q.status == "open" else q.status
    db.commit()
    return to_dict(q)


# ── 후기 ────────────────────────────────────────────────────
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    body: Optional[str] = Field(None, max_length=5000)


@router.get("/courses/{cid}/reviews")
def reviews(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Course, cid)
    if c is None or c.deleted_at:
        raise not_found("강의")
    if not (access.is_staff_for(p, cid) or access.enrollment_for_course(db, p.id, cid)
            or (access.course_is_live(c) and c.visibility == "tenant")):
        raise forbidden()
    rows = db.scalars(select(Review).where(Review.course_id == cid, Review.hidden.is_(False)).order_by(Review.id.desc())).all()
    dist = {i: 0 for i in range(1, 6)}
    for r in rows:
        dist[r.rating] += 1
    return {"items": [{**to_dict(r), "author": _author(db, r.user_id), "mine": r.user_id == p.id} for r in rows],
            "average": round(sum(r.rating for r in rows) / len(rows), 2) if rows else None, "distribution": dist}


@router.put("/courses/{cid}/reviews")
def upsert_review(cid: int, body: ReviewIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Course, cid)
    if c is None or not access.enrollment_for_course(db, p.id, cid):
        raise forbidden("수강한 강의에만 후기를 남길 수 있습니다.")
    _check_words(db, body.body or "")
    r = db.scalar(select(Review).where(Review.course_id == cid, Review.user_id == p.id))
    if r is None:
        r = Review(course_id=cid, user_id=p.id, rating=body.rating, body=body.body)
        db.add(r)
    else:
        r.rating, r.body = body.rating, body.body
    db.commit()
    return to_dict(r)


@router.delete("/courses/{cid}/reviews")
def delete_review(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    r = db.scalar(select(Review).where(Review.course_id == cid, Review.user_id == p.id))
    if r is None:
        raise not_found("후기")
    db.delete(r)
    db.commit()
    return {"ok": True}


# ── 만족도 조사 ─────────────────────────────────────────────
class SurveyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    course_id: Optional[int] = None
    curriculum_id: Optional[int] = None
    anonymous: bool = False
    status: str = Field("draft", pattern="^(draft|open|closed)$")
    open_at: Optional[datetime] = None
    close_at: Optional[datetime] = None
    questions: List[dict] = Field(min_length=1, max_length=100)


def _check_survey_questions(qs: List[dict]) -> List[dict]:
    out, ids = [], set()
    for i, q in enumerate(qs, 1):
        t = q.get("type")
        if t not in ("single", "multi", "text", "scale"):
            raise bad_request(f"{i}번 문항 유형이 잘못되었습니다.")
        qid = str(q.get("id") or f"q{i}")
        if qid in ids:
            raise bad_request("문항 id 가 겹칩니다.")
        ids.add(qid)
        opts = [str(o) for o in (q.get("options") or [])]
        if t in ("single", "multi") and len(opts) < 2:
            raise bad_request(f"{i}번 문항에 보기가 두 개 이상 필요합니다.")
        out.append({"id": qid, "type": t, "text": str(q.get("text") or "")[:500], "options": opts,
                    "required": bool(q.get("required", True)), "scale": int(q.get("scale") or 5)})
    return out


@router.post("/admin/surveys")
def create_survey(body: SurveyIn, p: Principal = Depends(require("survey.manage")), db: Session = Depends(tenant_db)):
    data = body.model_dump()
    data["questions"] = _check_survey_questions(data["questions"])
    s = Survey(**data)
    db.add(s)
    db.commit()
    return to_dict(s)


@router.patch("/admin/surveys/{sid}")
def update_survey(sid: int, body: SurveyIn, p: Principal = Depends(require("survey.manage")), db: Session = Depends(tenant_db)):
    s = db.get(Survey, sid)
    if s is None:
        raise not_found("설문")
    data = body.model_dump()
    if db.scalar(select(SurveyResponse.id).where(SurveyResponse.survey_id == sid)) and data["questions"] != s.questions:
        raise conflict("응답이 있는 설문은 문항을 바꿀 수 없습니다.")
    data["questions"] = _check_survey_questions(data["questions"])
    for k, v in data.items():
        setattr(s, k, v)
    db.commit()
    return to_dict(s)


@router.get("/surveys")
def my_surveys(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    now = utcnow()
    out = []
    for s in db.scalars(select(Survey).where(Survey.status == "open")):
        if (s.open_at and now < s.open_at) or (s.close_at and now > s.close_at):
            continue
        if s.course_id and not access.enrollment_for_course(db, p.id, s.course_id):
            continue
        if s.curriculum_id:
            from ..models import Enrollment
            if not db.scalar(select(Enrollment.id).where(Enrollment.user_id == p.id, Enrollment.curriculum_id == s.curriculum_id)):
                continue
        done = bool(db.scalar(select(SurveyResponse.id).where(SurveyResponse.survey_id == s.id,
                                                              SurveyResponse.respondent_hash == _rhash(s, p.id))))
        out.append({**to_dict(s), "responded": done})
    return {"items": out}


def _rhash(s: Survey, uid: int) -> str:
    return sha256(f"survey:{s.id}:{s.tenant_id}:{uid}")


class SurveyAnswerIn(BaseModel):
    answers: dict


@router.post("/surveys/{sid}/responses")
def respond(sid: int, body: SurveyAnswerIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Survey, sid)
    now = utcnow()
    if s is None or s.status != "open" or (s.open_at and now < s.open_at) or (s.close_at and now > s.close_at):
        raise forbidden("응답 기간이 아닙니다.")
    clean = {}
    for q in s.questions:
        v = body.answers.get(q["id"])
        if v in (None, "", []):
            if q["required"]:
                raise bad_request(f"'{q['text']}' 에 답해 주세요.")
            continue
        if q["type"] == "single" and str(v) not in q["options"]:
            raise bad_request("보기에 없는 답입니다.")
        if q["type"] == "multi":
            v = [x for x in (v if isinstance(v, list) else [v]) if str(x) in q["options"]]
        if q["type"] == "scale":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise bad_request("척도 문항은 숫자로 답해야 합니다.")
            if not 1 <= v <= q["scale"]:
                raise bad_request("척도 범위를 벗어났습니다.")
        if q["type"] == "text":
            v = str(v)[:5000]
        clean[q["id"]] = v
    db.add(SurveyResponse(survey_id=sid, user_id=None if s.anonymous else p.id, respondent_hash=_rhash(s, p.id), answers=clean))
    try:
        db.commit()
    except IntegrityError:
        raise conflict("이미 응답했습니다.")
    return {"ok": True}


@router.get("/admin/surveys")
def admin_surveys(p: Principal = Depends(require("survey.manage")), db: Session = Depends(tenant_db)):
    return {"items": [{**to_dict(s), "responses": db.scalar(select(func.count()).select_from(SurveyResponse).where(
        SurveyResponse.survey_id == s.id)) or 0} for s in db.scalars(select(Survey).order_by(Survey.id.desc()))]}


@router.get("/admin/surveys/{sid}/results")
def survey_results(sid: int, p: Principal = Depends(require("survey.manage")), db: Session = Depends(tenant_db)):
    s = db.get(Survey, sid)
    if s is None:
        raise not_found("설문")
    rows = db.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == sid)).all()
    out = []
    for q in s.questions:
        vals = [r.answers.get(q["id"]) for r in rows if q["id"] in r.answers]
        item = {"id": q["id"], "text": q["text"], "type": q["type"], "count": len(vals)}
        if q["type"] in ("single", "multi"):
            cnt = {o: 0 for o in q["options"]}
            for v in vals:
                for x in (v if isinstance(v, list) else [v]):
                    cnt[str(x)] = cnt.get(str(x), 0) + 1
            item["options"] = cnt
        elif q["type"] == "scale":
            item["average"] = round(sum(vals) / len(vals), 2) if vals else None
            item["distribution"] = {i: vals.count(i) for i in range(1, q["scale"] + 1)}
        else:
            item["texts"] = vals[:500]
        out.append(item)
    return {"survey": to_dict(s), "responses": len(rows), "questions": out}


@router.get("/admin/surveys/{sid}/export")
def survey_export(sid: int, fmt: str = "csv", p: Principal = Depends(require("survey.manage")), db: Session = Depends(tenant_db)):
    s = db.get(Survey, sid)
    if s is None:
        raise not_found("설문")
    rows = db.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == sid)).all()
    headers = (["응답자"] if not s.anonymous else []) + ["응답 시각"] + [q["text"] for q in s.questions]
    data = []
    for r in rows:
        line = ([_author(db, r.user_id)["name"]] if not s.anonymous else []) + [r.created_at]
        for q in s.questions:
            v = r.answers.get(q["id"], "")
            line.append(", ".join(map(str, v)) if isinstance(v, list) else v)
        data.append(line)
    return exports.export(fmt, headers, data, f"설문_{s.title}", s.title)
