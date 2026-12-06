"""고민 게시판 규칙(작업지시서 3-⑤ + 2026-12-03 사용자 결정).

  학생 질문 → 강사잇다 강사 답변 → 학생 채택.
  채택이 안 되면: 3일 뒤 학생에게 알림 → 7일 뒤 담당 선생님이 답변 추천(채택 1회로 셈) → 14일 뒤 미채택 종료.
  먼저 단 답변을 자동으로 채택하지 않는다. '답변 다시 받기'를 하면 3·7·14일을 그때부터 다시 센다.
  강사 인증마크: 채택 30·60·100회 = 반딧불·가로등·등대. 같은 학생에게 받은 채택은 3회까지만 센다(부정 방지 제안안).
  강사 화면에는 학생 이름·학교·반·회사를 보이지 않는다(글 속에 쓴 것도 가린다).
  AI 첫 답변: 학생이 동의했을 때만, 위험한 글에는 하지 않는다(대신 도움받을 곳 안내).
"""

import os
import re
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import llm, privacy
from .common import all_company_names
from .database import SessionLocal
from .models import Answer, Counselor, Member, Post, School, TeacherComment

REMIND_DAYS = 3
RECOMMEND_DAYS = 7
CLOSE_DAYS = 14
# 아래 두 값은 기본값이다. 운영자가 settings 'badge_rules'(settings_flags.badge_rules)에 넣으면 그 값을 쓴다(2026-12-06).
SAME_STUDENT_CAP = 3
BADGES = [(100, "등대", "b-dd"), (60, "가로등", "b-gr"), (30, "반딧불", "b-bd")]
_BADGE_NAMES = [("반딧불", "b-bd"), ("가로등", "b-gr"), ("등대", "b-dd")]   # 낮은 단계부터

# ── 위험한 내용 ────────────────────────────────────────────
# 놓치는 것보다 지나치게 잡는 편이 낫다(잡히면 선생님이 한 번 더 보는 것뿐). 낱말은 어간만 적는다.
DANGER_WORDS = [
    "죽고 싶", "죽고싶", "죽어버리", "죽을래", "자살", "자해", "손목을", "목을 매", "뛰어내리", "사라지고 싶", "살기 싫",
    "때렸", "때려", "맞았", "폭행", "멱살", "성희롱", "성추행", "몸을 만", "만지", "협박", "가두", "감금",
    "다쳤", "피가 났", "피가 나", "끼였", "끼어서", "절단", "화상", "쓰러졌", "의식을 잃", "가스가 새", "숨이 막",
]


def danger_words(text: str) -> List[str]:
    t = (text or "").replace("\n", " ")
    return [w for w in DANGER_WORDS if w in t]


# ── 강사에게 보여 줄 때 가리기 ─────────────────────────────
_PHONE = re.compile(r"0\d{1,2}[-–.\s]?\d{3,4}[-–.\s]?\d{4}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _school_names(name: str) -> List[str]:
    """'선일이비지니스고등학교' → 그 이름과 줄임('선일이비지니스고', '선일이비지니스')."""
    n = (name or "").strip()
    out = [n] if n else []
    if n.endswith("고등학교"):
        base = n[:-4]
        out += [base + "고", base]
    return [x for x in out if len(x) >= 2]


def mask_for_counselor(text: str, student: Member, school: Optional[School]) -> str:
    t = text or ""
    words = []
    if student:
        # 회사는 지금 회사만이 아니라 회사 이력의 모든 이름(지난 회사 포함)을 가린다(2026-12-06)
        words += [student.name or "", student.class_name or ""] + all_company_names(student)
        if student.name and len(student.name) >= 3:
            words.append(student.name[1:])          # 성 빼고 이름만 부르는 경우
    if school:
        words += _school_names(school.name)
    for w in sorted({w.strip() for w in words if w and len(w.strip()) >= 2}, key=len, reverse=True):
        t = t.replace(w, "OO")
    t = _PHONE.sub("(번호 가림)", t)
    t = _EMAIL.sub("(메일 가림)", t)
    return t


# ── 상태 ──────────────────────────────────────────────────
def days_since(at: datetime) -> int:
    return max(0, (datetime.utcnow() - at).days)


def state(p: Post, answer_count: int) -> str:
    if p.adopted_answer_id:
        return "adopted"
    if p.closed_at:
        return "closed"
    return "answered" if answer_count else "waiting"


def can_recommend(p: Post) -> bool:
    return not p.adopted_answer_id and not p.closed_at and days_since(p.clock_at) >= RECOMMEND_DAYS


# ── 살아 있는 답변(운영자가 숨기지 않은 것) ─────────────────────
def live_answer():
    """학생·선생님·강사 화면 목록·개수·알림·채택 수에 쓰는 거르기.
    강사가 채택 전에 지운 답은 줄째 지우므로(DB 협의, 유니크 제약 때문에 하드 삭제) 따로 거를 것이 없다."""
    return Answer.hidden.is_(False)


# ── 강사 채택 수·인증마크 ──────────────────────────────────
# 기준 값(채택 수 단계·같은 학생 상한·부정 방지 값)은 settings_flags.badge_rules 에서 읽는다.
# 설정 줄이 없거나 값이 틀리면 위 기본값(30/60/100, 같은 학생 3회)을 쓴다 — 지금 결과와 같다.
DEFAULT_GUARD = {"min_students": 0, "min_schools": 0, "min_adopt_rate": 0,
                 "revoke_on_report": False, "revoke_report_count": 0}
_last_rules: Optional[dict] = None   # 마지막으로 읽은 기준(badge(n) 이 db 없이 불릴 때 씀, 모든 강사 공통 값)


def _default_rules() -> dict:
    return {"thresholds": sorted(need for need, _, _ in BADGES), "same_student_cap": SAME_STUDENT_CAP,
            **DEFAULT_GUARD}


def _clean_rules(raw) -> dict:
    """틀린 값은 버리고 기본값을 쓴다(설정 실수로 인증마크가 바뀌지 않게)."""
    r = _default_rules()
    if not isinstance(raw, dict):
        return r
    th = raw.get("thresholds")
    if (isinstance(th, list) and len(th) == len(_BADGE_NAMES)
            and all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in th)
            and th == sorted(set(th))):
        r["thresholds"] = list(th)
    cap = raw.get("same_student_cap")
    if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 1:
        r["same_student_cap"] = cap
    for k in ("min_students", "min_schools", "revoke_report_count"):
        v = raw.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            r[k] = v
    v = raw.get("min_adopt_rate")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1:
        r["min_adopt_rate"] = v
    if isinstance(raw.get("revoke_on_report"), bool):
        r["revoke_on_report"] = raw["revoke_on_report"]
    return r


def badge_rules(db: Optional[Session] = None) -> dict:
    """인증마크 기준. settings_flags 가 없거나 db 가 없으면 기본값."""
    global _last_rules
    raw = None
    if db is not None:
        try:
            from . import settings_flags
            raw = settings_flags.badge_rules(db)
        except ImportError:
            raw = None
    r = _clean_rules(raw)
    if db is not None:
        _last_rules = r
    return r


def badges(rules: Optional[dict] = None) -> List[tuple]:
    """[(필요 채택 수, 이름, css)] 높은 단계부터(BADGES 와 같은 모양)."""
    r = rules or _last_rules or _default_rules()
    return [(need, name, css) for need, (name, css) in reversed(list(zip(r["thresholds"], _BADGE_NAMES)))]


def same_student_cap(rules: Optional[dict] = None) -> int:
    return int((rules or _last_rules or _default_rules())["same_student_cap"])


def adopt_counts(db: Session, counselor_ids: Optional[List[int]] = None) -> Dict[int, int]:
    """강사별 인정 채택 수: (강사, 학생)마다 같은 학생 상한(기본 3회)까지만 더한다. 선생님 추천 채택도 1회로 센다.
    담당 선생님 코멘트는 답변이 아니라서 여기 들어오지 않는다."""
    cap = same_student_cap(badge_rules(db))
    q = (db.query(Answer.counselor_id, Post.member_id, func.count(Post.id))
         .join(Post, Post.adopted_answer_id == Answer.id).filter(live_answer()))
    if counselor_ids is not None:
        q = q.filter(Answer.counselor_id.in_(counselor_ids or [-1]))
    out: Dict[int, int] = {}
    for cid, _mid, n in q.group_by(Answer.counselor_id, Post.member_id).all():
        out[cid] = out.get(cid, 0) + min(int(n), cap)
    return out


def answer_counts(db: Session, counselor_ids: Optional[List[int]] = None) -> Dict[int, int]:
    """강사별 살아 있는(숨김 제외) 답변 수."""
    q = db.query(Answer.counselor_id, func.count(Answer.id)).filter(live_answer())
    if counselor_ids is not None:
        q = q.filter(Answer.counselor_id.in_(counselor_ids or [-1]))
    return {cid: int(n) for cid, n in q.group_by(Answer.counselor_id).all()}


def badge(n: int, rules: Optional[dict] = None) -> Optional[dict]:
    for need, name, css in badges(rules):
        if n >= need:
            return {"name": name, "css": css}
    return None


def guard_ok(stats: dict, rules: Optional[dict] = None) -> bool:
    """부정 방지 기준(자리만, 2026-12-06 대표 '제안대로': 설정 값만 만들고 지금 방식 유지).
    stats: {students: 서로 다른 학생 수, schools: 서로 다른 학교 수, adopt_rate: 0~1, reports: 신고 수}.
    기준 값이 0/False 면 그 항목은 보지 않는다 — 기본값에서는 늘 True. 아직 판정 경로(badge)에는 연결하지 않았다."""
    r = rules or _default_rules()
    if r["min_students"] and int(stats.get("students", 0)) < r["min_students"]:
        return False
    if r["min_schools"] and int(stats.get("schools", 0)) < r["min_schools"]:
        return False
    if r["min_adopt_rate"] and float(stats.get("adopt_rate", 0)) < r["min_adopt_rate"]:
        return False
    if r["revoke_on_report"] and r["revoke_report_count"] and int(stats.get("reports", 0)) >= r["revoke_report_count"]:
        return False
    return True


MARK_LEVELS = {"반딧불": 1, "가로등": 2, "등대": 3}


def mark(n: int, rules: Optional[dict] = None) -> Optional[dict]:
    """API 약속 mark: null|{name:'반딧불'|'가로등'|'등대', level:1|2|3}(기본 30/60/100, 기준은 badge_rules)."""
    b = badge(n, rules)
    return {"name": b["name"], "level": MARK_LEVELS[b["name"]]} if b else None


def answer_out(a: Answer, c: Optional[Counselor], counts: Dict[int, int], adopted_id: Optional[int]) -> dict:
    """학생·선생님 화면의 답 한 개(강사 이름·인증·출근해 기준 badge 그대로, 2026-12-06 변경 없음)."""
    n = counts.get(a.counselor_id, 0)
    return {"id": a.id, "body": a.body, "counselor": (c.name if c else "") or "강사",
            "certified": bool(c and c.certified), "adopt_count": n, "badge": badge(n),
            "adopted": a.id == adopted_id, "created_at": a.created_at.isoformat(timespec="minutes") + "Z"}


# ── 강사 답변 규칙(2026-12-06, /api/c 와 강사잇다 창구가 똑같이 쓴다) ─────
ANSWER_MIN = 30        # 새로 쓰거나 고칠 때만 검사(이미 저장된 20~29자 답은 그대로 둔다)
ANSWER_MAX = 3000


class ApiError(HTTPException):
    """API 약속 error_rule: 몸통은 FastAPI 기본 {"detail": 한국어 문장} 하나. 오류 이름(code)은 시험·문서용으로
    X-Error-Code 머리글에만 싣는다(몸통에 code 칸을 넣지 않는다)."""

    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(status_code=status_code, detail=detail, headers={"X-Error-Code": code})
        self.code = code


def check_answer_text(raw) -> str:
    """30~3000자, 전화번호·이메일이 있으면 가리지 않고 거절."""
    s = raw.strip() if isinstance(raw, str) else ""
    if len(s) > ANSWER_MAX:
        raise ApiError(400, "too_long", f"답변은 {ANSWER_MAX}자까지 쓸 수 있어요.")
    if len(s) < ANSWER_MIN:
        raise ApiError(400, "too_short", f"답변은 {ANSWER_MIN}자 이상 써 주세요.")
    if _PHONE.search(s) or _EMAIL.search(s):
        raise ApiError(400, "contact_blocked", "답변에 전화번호·이메일 같은 연락처는 쓸 수 없어요.")
    return s


def lock_post(db: Session, pid: int) -> Optional[Post]:
    """쓰기·고치기·지우기 전에 글 줄을 잠근다(PG: SELECT … FOR UPDATE, SQLite 는 무시)."""
    return db.query(Post).filter(Post.id == pid).populate_existing().with_for_update().first()


def my_answer(db: Session, pid: int, counselor_id: Optional[int]) -> Optional[Answer]:
    """이 강사의 답(숨긴 것 포함, UNIQUE(post_id, counselor_id) 라 많아야 하나)."""
    if not counselor_id:
        return None
    return db.query(Answer).filter(Answer.post_id == pid, Answer.counselor_id == counselor_id).first()


def add_answer(db: Session, p: Post, c: Counselor, raw) -> Answer:
    """새 답(한 글에 강사 1명당 1개). 없는 글 404, 채택·닫힌 글 409 post_closed,
    이미 답했으면(숨긴 답 포함) 409 already_answered. 커밋은 부르는 쪽이 한다(commit_new_answer)."""
    text = check_answer_text(raw)
    p = lock_post(db, p.id)
    if not p or p.deleted_at:
        raise ApiError(404, "post_not_found", "글을 찾지 못했어요.")
    if p.adopted_answer_id or p.closed_at:
        raise ApiError(409, "post_closed", "채택·추천이 끝났거나 닫힌 글이에요.")
    if my_answer(db, p.id, c.id):
        raise ApiError(409, "already_answered", "이 글에는 이미 답했어요. 내 답변을 고쳐 주세요.")
    now = datetime.utcnow()
    a = Answer(post_id=p.id, counselor_id=c.id, body=text, created_at=now, updated_at=now)
    db.add(a)
    return a


def commit_new_answer(db: Session) -> None:
    """add_answer 뒤 커밋. 같은 강사가 동시에 두 번 보내 (post_id, counselor_id) 중복에 걸리면 409."""
    from sqlalchemy.exc import IntegrityError
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "already_answered", "이 글에는 이미 답했어요. 내 답변을 고쳐 주세요.")


def _changeable(db: Session, pid: int, c: Counselor, deleting: bool) -> Answer:
    """고치기·지우기 공통 검사: 글 없음 404 post_not_found · 내 답 없음 404 answer_not_found ·
    숨김 403 answer_hidden · 내 답이 채택(학생·선생님 추천)됨 409 answer_adopted(지우기)/post_closed(고치기) ·
    다른 답 채택·닫힌 글 409 post_closed."""
    p = lock_post(db, pid)
    if not p or p.deleted_at:
        raise ApiError(404, "post_not_found", "글을 찾지 못했어요.")
    a = my_answer(db, pid, c.id)
    if not a:
        raise ApiError(404, "answer_not_found", "내 답변을 찾지 못했어요.")
    if a.hidden:
        raise ApiError(403, "answer_hidden", "운영자가 숨긴 답변은 고치거나 지울 수 없어요.")
    if deleting and p.adopted_answer_id == a.id:
        raise ApiError(409, "answer_adopted", "채택된 답변은 지울 수 없어요.")
    if p.adopted_answer_id or p.closed_at:
        raise ApiError(409, "post_closed", "채택되었거나 닫힌 글의 답변은 고치거나 지울 수 없어요.")
    return a


def edit_answer(db: Session, pid: int, c: Counselor, raw) -> Answer:
    """채택 전·닫히기 전에만 고친다(body·updated_at 만). 학생에게 다시 알리지 않는다. 커밋은 부르는 쪽이 한다."""
    text = check_answer_text(raw)
    a = _changeable(db, pid, c, False)
    a.body, a.updated_at = text, datetime.utcnow()
    return a


def delete_answer(db: Session, pid: int, c: Counselor) -> None:
    """채택 전·닫히기 전에만 지운다. 줄을 실제로 지운다(DB 협의: UNIQUE 때문에 다시 쓸 수 있게 하드 삭제).
    이미 학생에게 보낸 알림(notify_logs·메일)은 그대로 둔다. 커밋은 부르는 쪽이 한다."""
    a = _changeable(db, pid, c, True)
    db.delete(a)


def adopt(db: Session, pid: int, answer_id: int, by: str) -> Answer:
    """채택(학생·선생님 추천). 조건부 UPDATE 로 한 번만 되게 하고, 같은 처리 안에서 답이 아직 살아 있는지 다시 본다."""
    now = datetime.utcnow()
    n = (db.query(Post).filter(Post.id == pid, Post.adopted_answer_id.is_(None), Post.closed_at.is_(None))
         .update({Post.adopted_answer_id: answer_id, Post.adopted_by: by, Post.adopted_at: now},
                 synchronize_session=False))
    if n == 0:
        db.rollback()
        raise HTTPException(status_code=409, detail="이미 채택했거나 닫힌 글이에요.")
    a = db.query(Answer).filter(Answer.id == answer_id).first()
    if not a or a.post_id != pid or a.hidden:
        db.rollback()
        raise HTTPException(status_code=404, detail="답변을 찾지 못했어요.")
    db.commit()
    db.expire_all()
    return a


# ── 노동·근로조건 질문(고용노동부 1350 안내, 읽을 때 낱말로 판정, DB 칸 없음) ──────
LABOR_WORDS = [
    "임금", "월급", "급여", "시급", "수당", "주휴", "최저임금", "퇴직금", "돈을 안 줘", "돈을 못 받",
    "근로시간", "근로 시간", "근무시간", "근무 시간", "야근", "연장근로", "연장 근로", "연장근무", "연장 근무", "특근",
    "휴게", "쉬는 시간", "쉬는시간", "계약서", "근로계약", "해고", "잘렸", "자르겠", "산재", "산업재해",
    "4대보험", "4대 보험",
]
LABOR_HOTLINE = "1350"


def is_labor(text: str) -> bool:
    t = (text or "").replace("\n", " ")
    return any(w in t for w in LABOR_WORDS)


# ── 강사에게 보여 줄 학생 정보(이름·학교·반·회사 없이) ───────────────
def _grad_date(school: Optional[School]):
    """졸업 날 = school.period_end 의 1년 앞(이용 기간 = 졸업 후 1년까지). 모르면 None."""
    if not school or not school.period_end:
        return None
    try:
        return school.period_end.replace(year=school.period_end.year - 1)
    except ValueError:                       # 2월 29일
        return school.period_end.replace(year=school.period_end.year - 1, day=28)


def student_profile(stu: Optional[Member], school: Optional[School]) -> dict:
    """API 약속 profile {grade, status, industry, job}(모두 string). 이름·학교·반·회사는 넣지 않는다.
    grade '직업계고 3학년'|'졸업생', status '현장실습 n주차'|'현장실습 전'|'취업 n개월차'.
    업종·직무는 학생이 넣은 글이라 가림 처리한다. 출근해에는 학과 칸이 없어 비면 ''(화면이 '업종 미입력')."""
    from . import jobfields
    from .common import today_kst, week_no
    if not jobfields.is_open():          # 개인정보 처리방침 개정 시행일 전: 강사에게 학생 정보 줄을 주지 않는다
        return {"grade": "", "status": "", "industry": "", "job": ""}
    today = today_kst()
    grad = _grad_date(school)
    if grad and today > grad:
        months = (today.year - grad.year) * 12 + (today.month - grad.month) + (0 if today.day >= grad.day else -1)
        grade, status = "졸업생", f"취업 {max(1, months)}개월차"
    else:
        w = week_no(stu) if stu else None
        grade, status = "직업계고 3학년", (f"현장실습 {w}주차" if w else "현장실습 전")
    industry = mask_for_counselor((stu.industry or "").strip(), stu, school) if stu else ""
    job = mask_for_counselor((stu.job_role or "").strip(), stu, school) if stu else ""
    return {"grade": grade, "status": status, "industry": industry, "job": job}


def profile_line(stu: Optional[Member], school: Optional[School]) -> str:
    """API 약속 who: '직업계고 3학년 · 현장실습 3주차 · 제조업 · 용접'. 빈 값은 뺀다. 이름·학교·반·회사는 넣지 않는다."""
    pf = student_profile(stu, school)
    return " · ".join(x for x in (pf["grade"], pf["status"], pf["industry"], pf["job"]) if x)


# 12/5 에 선생님께 '강사에게 안 보인다'고 안내했으므로, 이 시각(UTC) 뒤에 쓴 코멘트만 강사에게 보인다.
# 운영 배포 때 .env COMMENT_VISIBLE_FROM 에 배포 시각을 넣으면 그 값을 쓴다(안 넣으면 아래 기본값).
COMMENT_VISIBLE_DEFAULT = datetime(2026, 12, 6, 0, 0)


def comment_visible_from() -> datetime:
    raw = (os.getenv("COMMENT_VISIBLE_FROM", "") or "").split("#", 1)[0].strip()
    if not raw:
        return COMMENT_VISIBLE_DEFAULT
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return COMMENT_VISIBLE_DEFAULT
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def counselor_comments(db: Session, p: Post, stu: Optional[Member], school: Optional[School]) -> List[dict]:
    """강사 화면용 담당 선생님 코멘트 [{label:'담당 선생님', body(가림), created_at(UTC 분+Z), edited}].
    선생님 이름·member_id·코멘트 id 는 넘기지 않는다."""
    rows = (db.query(TeacherComment)
            .filter(TeacherComment.post_id == p.id, TeacherComment.deleted_at.is_(None),
                    TeacherComment.created_at > comment_visible_from())
            .order_by(TeacherComment.id).all())
    return [{"label": "담당 선생님", "body": mask_for_counselor(c.body, stu, school),
             "created_at": c.created_at.isoformat(timespec="minutes") + "Z",
             "edited": bool(c.updated_at and c.updated_at > c.created_at)} for c in rows]


# ── 담당 선생님 코멘트(채택·인증마크와 상관없음) ──────────────
COMMENT_MAX = 1000


def comments(db: Session, post_id: int, viewer_id: Optional[int] = None) -> List[dict]:
    rows = (db.query(TeacherComment, Member).join(Member, Member.id == TeacherComment.member_id)
            .filter(TeacherComment.post_id == post_id, TeacherComment.deleted_at.is_(None))
            .order_by(TeacherComment.id).all())
    return [{"id": c.id, "body": c.body, "teacher": (t.name or "담당") + " 선생님",
             "created_at": c.created_at.isoformat(timespec="minutes") + "Z",
             "edited": bool(c.updated_at and c.updated_at > c.created_at),
             "mine": viewer_id is not None and c.member_id == viewer_id} for c, t in rows]


def comment_count(db: Session, post_id: int) -> int:
    return (db.query(TeacherComment).filter(TeacherComment.post_id == post_id, TeacherComment.deleted_at.is_(None))
            .count())


# ── AI 첫 답변 ─────────────────────────────────────────────
AI_SYSTEM = (
    "너는 '출근해'의 고민 게시판 도우미다. 직업계고 3학년 현장실습생(또는 졸업 1년 안의 신입)이 회사 생활 고민을 올리면, "
    "전문 강사님 답변이 달리기 전에 먼저 짧게 답한다.\n"
    "- 3문장 이내, 해요체. 먼저 마음을 알아주는 말 한 문장, 그다음 오늘 바로 해 볼 수 있는 작은 행동 한두 가지.\n"
    "- 참으라고, 버티라고 하지 마라. 학생 잘못이라고 단정하지 마라.\n"
    "- 법·임금·근로시간·안전 문제는 판단하지 말고 '한 주 체크하기에서 선생님께 알려 주세요' 또는 "
    "'고용노동부 상담센터 1350'을 알려 줘라.\n"
    "- 모르는 사실을 지어내지 마라. [[NAME_1]] 같은 자리표는 그대로 두어라.\n"
    "- 마지막 문장은 '강사님 답변도 곧 달려요.'로 끝내라."
)
AI_MAX_CHARS = 400


def _ai_job(post_id: int) -> None:
    db = SessionLocal()
    try:
        p = db.get(Post, post_id)
        if not p or p.ai_state != "wait":
            return
        m = db.get(Member, p.member_id)
        s = db.get(School, p.school_id)
        mask = privacy.build(m, extra=[])
        mask.learn("SCHOOL", s.name if s else "")
        mask.learn_many("PLACE", all_company_names(m) if m else [])
        text = mask.mask(f"제목: {p.title}\n내용: {p.body}")
        if privacy.find_leaks(text):
            p.ai_state = "skip"      # 가리지 못한 연락처가 남았다 → 보내지 않는다
            db.commit()
            return
        res = llm.generate(text, temperature=0.4, max_tokens=400, op="cg_first_answer",
                           model=llm.FAST_MODEL, system=AI_SYSTEM)
        if res.ok and (res.text or "").strip():
            out = mask.unmask(res.text.strip())
            p.ai_answer = out[:AI_MAX_CHARS]
            p.ai_state = "done"
        else:
            p.ai_state = "fail"
        db.commit()
    finally:
        db.close()


def start_ai(db: Session, p: Post, member: Member) -> None:
    """글을 올린 뒤 부른다. 상태만 정하고 실제 AI 호출은 뒤에서 한다."""
    if p.danger:
        p.ai_state = "danger"
    elif not member.ai_ok:
        p.ai_state = "off"
    elif not llm.available():
        p.ai_state = "skip"
    else:
        p.ai_state = "wait"
    db.commit()
    if p.ai_state == "wait":
        if (os.getenv("CHULGEUN_SYNC_NOTIFY", "") or "").strip() == "1":
            _ai_job(p.id)
        else:
            threading.Thread(target=_ai_job, args=(p.id,), daemon=True).start()
