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
SAME_STUDENT_CAP = 3
BADGES = [(100, "등대", "b-dd"), (60, "가로등", "b-gr"), (30, "반딧불", "b-bd")]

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
def adopt_counts(db: Session, counselor_ids: Optional[List[int]] = None) -> Dict[int, int]:
    """강사별 인정 채택 수: (강사, 학생)마다 3회까지만 더한다."""
    q = (db.query(Answer.counselor_id, Post.member_id, func.count(Post.id))
         .join(Post, Post.adopted_answer_id == Answer.id))
    if counselor_ids is not None:
        q = q.filter(Answer.counselor_id.in_(counselor_ids or [-1]))
    out: Dict[int, int] = {}
    for cid, _mid, n in q.group_by(Answer.counselor_id, Post.member_id).all():
        out[cid] = out.get(cid, 0) + min(int(n), SAME_STUDENT_CAP)
    return out


def badge(n: int) -> Optional[dict]:
    for need, name, css in BADGES:
        if n >= need:
            return {"name": name, "css": css}
    return None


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
