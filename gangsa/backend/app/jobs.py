"""매일 도는 일(명세서 9장 운영). 운영 서버에서는 systemd 타이머가 매일 아침 `python -m app.manage daily` 로 부른다.

1) 마감일 지난 공고 마감  2) 프로 기간 다시 계산·만료 7일 전·당일 안내  3) 보류 7일째 재도전 안내
4) 강의 다음 날 후기 부탁  5) 관리자 하루 요약  6) 월요일: 무료 강사 주간 공고 모음  7) 오래된 교사 서류 지우기
8) 오래된 기록 정리  9) 학생 고민 답변 채택 수 다시 맞추기(출근해, 2026-12-06)  10) 에타 1년 보관 정리(purge_eta)
"""
import logging
from datetime import datetime, time, timedelta

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from . import mailer
from .config import PUBLIC_BASE_URL
from .models import (Application, Cert, Instructor, Posting, Review, Teacher, User)
from .security import prune_rate_events
from .services import fields_map, get_setting, inst_fields, is_pro, recompute_pro, rule
from .storage import delete_file
from .util import ds, now, today

log = logging.getLogger("gangsa.jobs")


def run_daily(db: Session) -> dict:
    t0 = today()
    out = {}
    # 1) 공고 자동 마감
    n = 0
    for x in db.scalars(select(Posting).where(Posting.status == "open", Posting.deadline < t0)):
        x.status, x.auto_closed = "closed", True
        n += 1
    db.commit()
    out["closed"] = n

    # 2) 프로 기간
    n7 = n0 = 0
    for p in db.scalars(select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False))):
        before = p.pro_until
        recompute_pro(db, p)
        db.commit()
        if p.pro_until == t0 + timedelta(days=7):
            mailer.to_user(db, p.user, "프로 멤버십이 7일 뒤 끝나요",
                           f"{p.name} 강사님, 프로 멤버십이 {ds(p.pro_until)}에 끝나요.\n끝나면 인증 표시·전화번호·현장 영상·교육계획서가 "
                           f"선생님 화면에서 숨겨져요(지우지는 않아요). 연장: {PUBLIC_BASE_URL}/i/plan", "pro_expiring")
            n7 += 1
        if before and before == t0 - timedelta(days=1) and not is_pro(p):
            mailer.to_user(db, p.user, "프로 멤버십이 끝났어요",
                           f"{p.name} 강사님, 프로 멤버십이 어제 끝나 무료로 바뀌었어요. 올려 두신 자료는 그대로 있고, "
                           f"다시 프로가 되면 바로 보여요. {PUBLIC_BASE_URL}/i/plan", "pro_expired")
            n0 += 1
    out["proMail"] = [n7, n0]

    # 3) 보류 7일째
    r = rule(db)
    fm = fields_map(db)
    n = 0
    for c in db.scalars(select(Cert).where(Cert.status == "held", Cert.retry_mailed.is_(False))):
        if c.decided_at and c.decided_at.date() + timedelta(days=int(r["cooldown"])) <= t0:
            p = db.get(Instructor, c.instructor_id)
            mailer.to_user(db, p.user, "시강 영상을 다시 올릴 수 있어요",
                           f"{p.name} 강사님, '{fm[c.field_id].name}' 분야 시강을 새 영상으로 다시 올릴 수 있어요.\n{PUBLIC_BASE_URL}/i/cert",
                           "cert_retry")
            c.retry_mailed = True
            n += 1
    db.commit()
    out["retry"] = n

    # 4) 강의 다음 날 후기 부탁(강의일이 지났고 아직 후기가 없는 건, 한 번만)
    n = 0
    rows = db.scalars(select(Application).join(Posting, Posting.id == Application.posting_id)
                      .outerjoin(Review, Review.application_id == Application.id)
                      .where(Application.status == "selected", Application.review_mail_sent.is_(False),
                             Review.id.is_(None), Posting.date < t0)).all()
    for a in rows:
        x = db.get(Posting, a.posting_id)
        t = db.get(Teacher, x.teacher_id)
        p = db.get(Instructor, a.instructor_id)
        if t:
            mailer.to_user(db, t.user, "강의는 어떠셨나요? 후기를 부탁드려요",
                           f"{t.name} 선생님, {ds(x.date)} '{x.title}' 강의를 맡은 {p.name} 강사님 후기를 남겨주세요.\n"
                           f"10점 만점 후기는 강사 본인에게 공개되지 않고, 인증된 선생님들만 봐요.\n\n{PUBLIC_BASE_URL}/t/review/{a.id}",
                           "review_request")
        a.review_mail_sent = True
        n += 1
    db.commit()
    out["reviewMail"] = n

    # 5) 관리자 하루 요약
    from .routers.admin import todo_items
    items = [x for x in todo_items(db) if x["n"]]
    if items:
        body = "오늘 처리할 일이에요.\n\n" + "\n".join(f"· {x['t']}: {x['n']}건" for x in items) + f"\n\n{PUBLIC_BASE_URL}/a/home"
        for a in db.scalars(select(User).where(User.role == "admin", User.suspended.is_(False))):
            if a.pw_hash:
                mailer.to_user(db, a, f"오늘 할 일 {sum(x['n'] for x in items)}건", body, "admin_daily")
    out["adminTodo"] = sum(x["n"] for x in items)

    # 6) 월요일: 무료 강사 주간 공고 모음
    if t0.weekday() == 0:
        out["weekly"] = weekly_digest(db)

    # 7) 승인된 교사 서류는 보관 기간 뒤 지운다(명세서 8-3)
    keep = int(get_setting(db, "doc_keep_days") or 90)
    n = 0
    for t in db.scalars(select(Teacher).where(Teacher.verify == "approved", Teacher.doc_file_id.is_not(None))):
        if t.verified_at and t.verified_at < now() - timedelta(days=keep):
            delete_file(db, t.doc_file_id)
            t.doc_file_id = None
            n += 1
    db.commit()
    out["docsDeleted"] = n
    # 8) 오래된 기록 정리: 메일 기록 본문 30일, 접속 기록(방문자) 400일, 해결한 오류 90일
    from .models import ErrorLog, MailLog, VisitorDaily
    db.query(MailLog).filter(MailLog.created_at < now() - timedelta(days=30), MailLog.body != "").update({"body": ""})
    db.query(VisitorDaily).filter(VisitorDaily.day < t0 - timedelta(days=400)).delete()
    db.query(ErrorLog).filter(ErrorLog.resolved.is_(True), ErrorLog.last_at < now() - timedelta(days=90)).delete()
    db.commit()
    # 9) 학생 고민 답변 채택 수 하루 한 번 다시 맞추기(출근해 전체, 덮어쓰기). 실패해도 다른 일은 계속.
    from .counsel import sync_all
    try:
        out["counselSync"] = sync_all(db)
    except Exception as e:  # noqa: BLE001
        db.rollback()
        log.exception("채택 수 맞추기 실패")
        out["counselSync"] = {"error": type(e).__name__}
    prune_rate_events(db)
    # 10) 에타 보관 기간(기본 365일) 지난 것 정리
    out["etaPurged"] = purge_eta(db)
    log.info("daily %s", out)
    return out


def eta_keep_days(db: Session) -> int:
    """에타 보관 일수. settings 에 eta_keep_days 줄이 없으면 365일."""
    try:
        return max(1, int(get_setting(db, "eta_keep_days") or 365))
    except (TypeError, ValueError):
        return 365


def purge_eta_messages(db: Session, at: datetime | None = None, keep_days: int | None = None) -> int:
    """보관 기간보다 오래된 1:1 대화 메시지를 지운다. at 은 '지금'(시험에서 미래 시각을 넣을 수 있게). 지운 개수를 돌려준다."""
    from .models import EtaMessage
    at = at or now()
    cutoff = at - timedelta(days=keep_days if keep_days is not None else eta_keep_days(db))
    n = db.query(EtaMessage).filter(EtaMessage.created_at < cutoff).delete(synchronize_session=False)
    db.commit()
    return n


def purge_eta(db: Session, at: datetime | None = None) -> dict:
    """에타 1년 보관 정리(DB 협의 9번).
    a) 지운 지 보관 기간 지난 글·댓글 완전 삭제(댓글·공감은 FK CASCADE)
    b) 오래된 1:1 메시지 삭제, 메시지가 없고 두 사람 모두 나간 대화방 삭제(그 방의 공개 정보 EtaReveal·settings eta_rv 도)
    c) 처리 끝난 신고(status != open) 중 처리한 지 보관 기간 지난 것 삭제(snapshot 에 개인정보가 있어서)
    d) 기간 끝난 에타 이용 정지 삭제
    탈퇴만 하고 지우지 않은 글은 남긴다('탈퇴한 회원' 표시)."""
    from .models import EtaChat, EtaComment, EtaMessage, EtaPost, EtaReport, EtaReveal, EtaSanction, Setting
    at = at or now()
    keep = eta_keep_days(db)
    cutoff = at - timedelta(days=keep)
    out = {}
    out["comments"] = db.query(EtaComment).filter(EtaComment.deleted.is_(True), EtaComment.deleted_at.is_not(None),
                                                  EtaComment.deleted_at < cutoff).delete(synchronize_session=False)
    out["posts"] = db.query(EtaPost).filter(EtaPost.deleted.is_(True), EtaPost.deleted_at.is_not(None),
                                            EtaPost.deleted_at < cutoff).delete(synchronize_session=False)
    db.commit()
    out["messages"] = purge_eta_messages(db, at, keep)
    has_msg = exists().where(EtaMessage.chat_id == EtaChat.id)
    dead = [cid for (cid,) in db.query(EtaChat.id).filter(EtaChat.a_left.is_(True), EtaChat.b_left.is_(True),
                                                          ~has_msg).all()]
    # 공개한 정보는 대화방과 함께 지운다. FK CASCADE 는 SQLite PRAGMA·DB 설정에 달려 있어 직접 지운다.
    # 표(EtaReveal)와 지금 API 가 쓰는 settings 'eta_rv:<chat_id>:<user_id>' 를 모두 정리한다.
    out["reveals"] = 0
    for i in range(0, len(dead), 500):
        part = dead[i:i + 500]
        out["reveals"] += db.query(EtaReveal).filter(EtaReveal.chat_id.in_(part)).delete(synchronize_session=False)
        for cid in part:
            out["reveals"] += db.query(Setting).filter(Setting.key.like(f"eta\\_rv:{cid}:%", escape="\\")) \
                                .delete(synchronize_session=False)
        db.query(EtaChat).filter(EtaChat.id.in_(part)).delete(synchronize_session=False)
    out["chats"] = len(dead)
    out["reports"] = db.query(EtaReport).filter(EtaReport.status != "open", EtaReport.handled_at.is_not(None),
                                                EtaReport.handled_at < cutoff).delete(synchronize_session=False)
    out["sanctions"] = db.query(EtaSanction).filter(EtaSanction.until.is_not(None),
                                                    EtaSanction.until < at).delete(synchronize_session=False)
    db.commit()
    return out


def weekly_digest(db: Session) -> int:
    since = datetime.combine(today() - timedelta(days=7), time())
    fm = fields_map(db)
    posts = db.scalars(select(Posting).where(Posting.status == "open", Posting.created_at >= since,
                                             Posting.deadline >= today())).all()
    if not posts:
        return 0
    n = 0
    for p in db.scalars(select(Instructor).join(User, User.id == Instructor.user_id)
                        .where(User.deleted.is_(False), User.email_verified.is_(True))):
        if is_pro(p):
            continue
        mine = set(inst_fields(p))
        lines = [f"· {x.title} ({fm[x.field_id].name} · {x.region} · 마감 {ds(x.deadline)})" for x in posts if x.field_id in mine]
        if not lines:
            continue
        mailer.to_user(db, p.user, f"이번 주 새 공고 {len(lines)}건",
                       f"{p.name} 강사님 분야의 새 공고예요.\n\n" + "\n".join(lines) + f"\n\n지원하기: {PUBLIC_BASE_URL}/i/jobs",
                       "weekly_digest")
        n += 1
    return n
