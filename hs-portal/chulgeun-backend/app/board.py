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
from datetime import datetime
from typing import Dict, List, Optional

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
    """강사별 인정 채택 수: (강사, 학생)마다 같은 학생 상한(기본 3회)까지만 더한다."""
    cap = same_student_cap(badge_rules(db))
    q = (db.query(Answer.counselor_id, Post.member_id, func.count(Post.id))
         .join(Post, Post.adopted_answer_id == Answer.id))
    if counselor_ids is not None:
        q = q.filter(Answer.counselor_id.in_(counselor_ids or [-1]))
    out: Dict[int, int] = {}
    for cid, _mid, n in q.group_by(Answer.counselor_id, Post.member_id).all():
        out[cid] = out.get(cid, 0) + min(int(n), cap)
    return out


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


def answer_out(a: Answer, c: Optional[Counselor], counts: Dict[int, int], adopted_id: Optional[int]) -> dict:
    n = counts.get(a.counselor_id, 0)
    return {"id": a.id, "body": a.body, "counselor": (c.name if c else "") or "강사",
            "certified": bool(c and c.certified), "adopt_count": n, "badge": badge(n),
            "adopted": a.id == adopted_id, "created_at": a.created_at.isoformat(timespec="minutes") + "Z"}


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
