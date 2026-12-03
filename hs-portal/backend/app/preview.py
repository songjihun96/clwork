"""학교 미리보기 (2026-11-30 처음, 2026-12-01 최종판 v30 · 작업지시서 W1~W13 · 명세서 1-1장).

우동직 학교 상세(/schools/{id}) = 학교 미리보기. 우동직 학교 검색 → 학교 클릭 하나로 들어온다.
학교 홈페이지에 붙이기(배너·iframe)는 하지 않는다(12/1). 카톡 공유만 ?from=share 로 따로 센다.

플랜(명세서 1-1장): 미리보기 기능은 우동직 학교 플랜(무료·베이직·프리미엄) 혜택이다.
  - 무료: 학교 정보·학과 소개·언론 보도·문의(답변 메일·자료 발송) · 총괄 1명
  - 베이직: + 졸업 후 진로, 설명회 신청 받기, 자료실·영상·학과 찾기 테스트, 자주 묻는 문의 · 5명까지
  - 프리미엄: + 선배 이야기 · 계정 제한 없음
  어느 플랜에 무엇이 켜지는지는 관리자 화면 플랜 혜택(main.PERK_CATALOG 의 pv_*)에서 바꾼다.
  중학생 화면은 플랜에 없는 칸을 숨기고, 선생님 화면은 🔒 로 보인다. 플랜을 내려도 데이터는 남는다.

데이터는 한 곳에만 둔다(명세서 7장).
  - 학교 기본 정보·연락처·사진·학과 목록 → School (우동직 학교 정보 그대로)
  - 졸업 후 진로 → AdmissionStat / AdmissionDeptStat (우동직 취업·진학 정보와 같은 행)
  - 설명회 → AdmissionEvent(kind="briefing") (우동직 학교 일정과 같은 행 → 양방향 동기화가 저절로)
  - 문의 → Inquiry (우동직 문의 관리에 칸을 더함)
  - 기사 → Article.school_id (특성화고신문 기사 수집기가 붙인 학교 태그)
미리보기에만 있는 것(학과 설명, 선배 이야기, 공용 아이디, 설명회 신청, 자료실, 영상 칸, 지표)은
models.py 의 Preview* 표.

권한(명세서 2장)
  - 총괄 = 학교 계정(Role.school). 선생님 계정 만들기·학과 추가·민감 문의 열람 기록.
  - 입학 담당 = Role.teacher + staff_role="admission". 학교 문의.
  - 학과 담당 = Role.teacher + department. 자기 학과 문의·학과 정보·학과 진로·학과 영상.
  - 선배 공용 아이디 = users 표 밖(PreviewSeniorAccount). 토큰은 X-Senior-Token 머리글로만 받고,
    우동직 로그인 토큰과 섞이지 않는다 → 선배 이야기 쓰기 말고는 아무것도 못 한다.

예전의 운영자 켜기(School.preview_enabled)는 2026-12-01 부터 쓰지 않는다(칸은 남겨 둠).
"""

import csv
import hashlib
import json
import io
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException,
                     Query, Request, UploadFile)
from fastapi.responses import FileResponse, Response
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from . import dept_defaults
from . import dept_fields as dept_fields_mod
from . import mailer
from .auth import (ALGORITHM, SECRET_KEY, get_current_user, get_current_user_optional,
                   hash_password, require_admin, require_school, require_school_staff,
                   verify_password)
from .database import SessionLocal, get_db
from .models import (AdmissionDeptEmployment, AdmissionDeptRecord, AdmissionDeptSetting,
                     AdmissionDeptStat, AdmissionEvent, AdmissionStat, Article, DeliveryStatus,
                     Inquiry, InquiryStatus, Plan, PLAN_RANK, PreviewDept, PreviewEvent, PreviewInquiryFile,
                     PreviewInquiryView, PreviewInvite, PreviewJobLog, PreviewLibrary, PreviewNotice, PreviewReport,
                     PreviewSeniorAccount, PreviewSessionApp, PreviewStory, PreviewVideo, PreviewView, Role,
                     School, SchoolExposure, SchoolMaterialSubscription, Setting, User, Favorite)

router = APIRouter(prefix="/api", tags=["school-preview"])

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")              # /api/uploads 로 공개(자료실·설명회 이미지)
PRIVATE_DIR = os.path.join(BASE_DIR, "private_uploads", "preview")   # 요청한 본인만(자료 요청 파일)

MAIL_FROM = "우리동네 직업계고"
# 들어온 길. 배너·QR(학교 홈페이지 붙이기)은 12/1 에 없앴다. link 는 프리미엄 전용 주소(명세서 1-3장, 아직 안 만듦).
SOURCES = ("udj", "share", "link", "direct")
OUT_LABELS = ["취업", "진학", "군대·부사관", "기타"]

QTYPES_SCHOOL = ["입학·전형", "학교생활·기숙사", "장학·비용", "자료 요청", "기타"]
QTYPES_DEPT = ["수업·실습", "자격증·취업", "진학", "학과생활", "자료 요청"]
REQ = "자료 요청"
LIB_CATEGORIES = ["입학 안내", "학교·학과 소개", "입학 전 준비", "서식"]
GRADES = ("1", "2", "3", "grad")
WHO_CHOICES = ("중학생 본인", "학부모", "중학생과 학부모")

LIB_MAX = 20 * 1024 * 1024
REQ_FILE_MAX = 10 * 1024 * 1024
IMAGE_MAX = 5 * 1024 * 1024
FILE_KEEP_DAYS = 30
APP_KEEP_DAYS = 30
OVERDUE_DAYS = 3
STORY_BURST = (3, 10)      # 같은 공용 아이디로 10분 안에 3편 넘게는 막는다
LIB_EXT = {".pdf", ".hwp", ".hwpx", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
           ".jpg", ".jpeg", ".png", ".zip", ".txt"}
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

# 문의에 연락처를 남기면 중학생 개인정보가 학교 밖으로 새기 쉽다 — 아예 막는다(명세서 4-1).
_PHONE_RE = re.compile(r"(01[016789]|0\d{1,2})[\s.\-]?\d{3,4}[\s.\-]?\d{4}")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_CONTACT_RE = re.compile(r"(카톡|카카오톡|오픈채팅|오픈톡|인스타|instagram|insta|텔레그램|telegram|라인\s*아이디|디엠|\bdm\b)", re.I)
_BAD_RE = re.compile(r"(씨발|시발|ㅅㅂ|ㅆㅂ|병신|ㅂㅅ|개새|좆|존나|ㅈㄴ|미친놈|미친년|꺼져|닥쳐)")


def _site() -> str:
    return (os.getenv("SITE_BASE_URL", "") or "https://udjschool.ggm.kr").rstrip("/")


def _is_dev() -> bool:
    return (os.getenv("ENV", "") or "").lower().strip() in ("", "development", "dev", "local")


def _kst_today() -> date:
    return (datetime.utcnow() + timedelta(hours=9)).date()


def _lines(text: str) -> List[str]:
    return [x.strip() for x in (text or "").splitlines() if x.strip()]


def _join(items) -> str:
    return "\n".join(x.strip() for x in (items or []) if x and x.strip())


def school_depts(school: School) -> List[str]:
    """학과 목록·순서의 원본(우동직 학교 정보의 개설 학과)."""
    out = []
    for d in _lines(school.departments or ""):
        if d not in out:
            out.append(d)
    return out


def _send(to: str, subject: str, body: str) -> bool:
    """메일 한 통. 실패해도 조용히 넘어간다(기록만)."""
    to = (to or "").strip()
    if not to:
        return False
    cfg = mailer.system_config()
    if not cfg.is_ready():
        print(f"[학교 미리보기 메일] 메일 서버 미설정 — 보내지 않음: {to} / {subject}", flush=True)
        return False
    ok, err = mailer.send_email(cfg, to, subject, body, from_name=MAIL_FROM)
    if not ok:
        print(f"[학교 미리보기 메일] 실패({to}): {err}", flush=True)
    return ok


def _send_many(tos: List[str], subject: str, body: str) -> int:
    sent = 0
    for t in dict.fromkeys(x.strip().lower() for x in tos if x and x.strip()):
        sent += 1 if _send(t, subject, body) else 0
    return sent


def _school_or_404(db: Session, school_id: int) -> School:
    s = db.get(School, school_id)
    if not s or (s.school_level or "high") == "middle":
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    return s


# 플랜에 따라 열리는 미리보기 기능 → 우동직 플랜 혜택 키(main.PERK_CATALOG).
FEATURES = {"career": "pv_career", "session": "pv_session", "content": "pv_content",
            "faq": "pv_faq", "story": "pv_story",
            # 명세서 1-2장 통계 · 1-3장 전용 주소
            "interest": "pv_interest", "report": "pv_report", "link": "pv_link"}
FEATURE_TOPIC = {"career": "졸업 후 진로는", "session": "학교설명회 신청은",
                 "content": "자료실·영상·학과 찾기 테스트는", "faq": "자주 묻는 문의는", "story": "선배 이야기는",
                 "interest": "관심 행동 통계는", "report": "연말 성과 리포트는", "link": "학교 전용 주소·QR은"}


def _plan_of(s: School) -> Plan:
    from .main import effective_plan   # 기간 정지=무료, 2027-12-31까지는 모두 프리미엄
    return effective_plan(s)


def _free_until() -> Optional[str]:
    from .main import free_until_iso
    return free_until_iso()


def _plan_conds(plans) -> list:
    """자동 작업이 '이 혜택이 켜진 학교'를 고르는 조건(기간 정지 제외). 모두 무료 기간에는 저장된 플랜과 상관없이 모두."""
    from .main import free_promo_on
    if free_promo_on() and Plan.premium in (plans or []):
        return [School.plan_paused.isnot(True)]
    return [School.plan.in_(plans or []), School.plan_paused.isnot(True)]


def features(db: Session, s: School) -> Dict[str, bool]:
    """이 학교 플랜에서 켜진 미리보기 기능."""
    from .main import school_has_perk
    return {k: bool(s) and school_has_perk(db, s, perk) for k, perk in FEATURES.items()}


def feature_plans(db: Session) -> Dict[str, str]:
    """기능마다 가장 낮은 플랜 이름(선생님 화면 「🔒 베이직」 표시용). 어느 플랜에도 없으면 빈 값."""
    from .main import PLAN_META, plans_with_perk
    out = {}
    for k, perk in FEATURES.items():
        ps = plans_with_perk(db, perk)
        out[k] = PLAN_META[min(ps, key=lambda p: PLAN_RANK.get(p, 0))]["label"] if ps else ""
    return out


def need(db: Session, s: School, key: str) -> None:
    if not features(db, s)[key]:
        plan = feature_plans(db)[key]
        when = f"{plan} 플랜부터 쓸 수 있어요." if plan else "지금 플랜에서는 쓸 수 없어요."
        raise HTTPException(status_code=403, detail=f"{FEATURE_TOPIC[key]} {when}")


def account_limit(s: School) -> Optional[int]:
    from .main import PLAN_ACCOUNT_LIMIT
    return PLAN_ACCOUNT_LIMIT.get(_plan_of(s))


def check_account_limit(db: Session, s: School, adding: int = 1) -> None:
    """선생님 계정을 새로 쓰게 하기 전에 플랜 한도를 본다(학교 계정=총괄 포함, 쓰는 계정만).
    한도를 넘은 학교의 이미 있는 계정은 그대로 둔다 — 새로 만들기만 막는다(명세서 1-1장)."""
    lim = account_limit(s)
    if lim is None:
        return
    n = db.query(func.count(User.id)).filter(
        User.school_id == s.id, User.role.in_([Role.school, Role.teacher]),
        User.is_active.is_(True)).scalar() or 0
    if n + adding > lim:
        from .main import PLAN_META
        label = PLAN_META[_plan_of(s)]["label"]
        if lim <= 1:
            msg = f"{label} 플랜은 총괄(학교 계정) 1명만 쓸 수 있어요. 선생님 계정은 베이직 플랜부터 만들 수 있어요."
        else:
            msg = f"{label} 플랜은 총괄을 포함해 계정 {lim}개까지 쓸 수 있어요(지금 {n}개). 더 만들려면 플랜을 올려 주세요."
        raise HTTPException(status_code=403, detail=msg)


def _age(birth: Optional[date]) -> Optional[int]:
    if not birth:
        return None
    t = _kst_today()
    return t.year - birth.year - ((t.month, t.day) < (birth.month, birth.day))


def _child_blocked(user: User) -> bool:
    """만 14세 미만 계정은 문의·계정 설명회 신청을 막는다(2026-12-01 대표 결정 1 A안).
    가입 때 받은 보호자 동의는 '학교에 문의 내용 제공'까지 포함하지 않고(개인정보 보호법 제22조의2),
    처리방침 9장도 '학교 문의는 만 14세 이상만'이다. 보호자 계정이나 보호자 비회원 신청으로 안내한다."""
    a = _age(user.birth_date)
    return a is not None and a < 14


CHILD_MSG_ASK = "만 14세 미만은 직접 문의할 수 없어요. 보호자 계정으로 문의해 주세요."
CHILD_MSG_APPLY = "만 14세 미만은 계정으로 신청할 수 없어요. 로그아웃한 뒤 보호자가 비회원으로 신청해 주세요(보호자 휴대폰 인증)."


# ══════════════════════════════════════════════════════════════
#  선생님 담당과 권한
# ══════════════════════════════════════════════════════════════
class Staff:
    def __init__(self, user: User, school: School):
        self.user = user
        self.school = school
        if user.role == Role.school:
            self.role, self.dept = "admin", ""
        elif (user.staff_role or "") == "admission":
            self.role, self.dept = "admission", ""
        else:
            self.role, self.dept = "dept", (user.department or "").strip()

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def label(self) -> str:
        return role_label(self.role, self.dept)

    def can_inquiry(self, inq: Inquiry) -> bool:
        d = (inq.department or "").strip()
        if self.is_admin:
            return True
        if self.role == "admission":
            return d == ""
        return bool(self.dept) and d == self.dept

    def can_dept(self, name: str) -> bool:
        return self.is_admin or (self.role == "dept" and self.dept == name)


def role_label(role: str, dept: str = "") -> str:
    if role == "admin":
        return "총괄 선생님"
    if role == "admission":
        return "입학 담당"
    return f"{dept} 담당" if dept else "학과 담당"


def staff_ctx(db: Session = Depends(get_db), user: User = Depends(require_school_staff)) -> Staff:
    s = db.get(School, user.school_id)
    if not s:
        raise HTTPException(status_code=400, detail="계정에 연결된 학교가 없습니다.")
    return Staff(user, s)


def admin_ctx(db: Session = Depends(get_db), user: User = Depends(require_school)) -> Staff:
    s = db.get(School, user.school_id)
    if not s:
        raise HTTPException(status_code=400, detail="계정에 연결된 학교가 없습니다.")
    return Staff(user, s)


def _st_career(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)) -> Staff:
    need(db, st.school, "career")
    return st


def _st_session(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)) -> Staff:
    need(db, st.school, "session")
    return st


def _st_content(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)) -> Staff:
    need(db, st.school, "content")
    return st


def _st_faq(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)) -> Staff:
    need(db, st.school, "faq")
    return st


def _st_story(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)) -> Staff:
    need(db, st.school, "story")
    return st


def staff_can_see_inquiry(user: User, inq: Inquiry) -> bool:
    """우동직 '문의 관리' 화면도 같은 규칙을 쓴다(학과 담당은 자기 학과 문의만)."""
    s = inq.school
    if s is None:
        return True
    return Staff(user, s).can_inquiry(inq)


def _staff_emails(db: Session, school: School, dept: str = "", kind: str = "inquiry") -> List[str]:
    """알림 받을 선생님 주소. 학교 문의=입학 담당, 학과 문의=그 학과 담당, 선배 글=입학 담당.
    담당이 없으면 총괄(문의 알림 주소, 없으면 학교 계정 이메일)."""
    q = db.query(User).filter(User.school_id == school.id, User.role == Role.teacher,
                              User.is_active.is_(True))
    if kind == "inquiry" and dept:
        rows = [u for u in q.all() if (u.department or "") == dept and (u.staff_role or "") != "admission"]
    else:
        rows = [u for u in q.all() if (u.staff_role or "") == "admission"]
    emails = [u.email for u in rows if u.email]
    if not emails:
        if school.inquiry_notify_email:
            emails = [school.inquiry_notify_email]
        else:
            emails = [u.email for u in db.query(User).filter(
                User.school_id == school.id, User.role == Role.school, User.is_active.is_(True)).all()]
    return emails


# ══════════════════════════════════════════════════════════════
#  설명회 상태(우동직 학교 일정에도 그대로 쓰인다)
# ══════════════════════════════════════════════════════════════
def applied_people(db: Session, event_id: int) -> int:
    return int(db.query(func.coalesce(func.sum(PreviewSessionApp.people), 0)).filter(
        PreviewSessionApp.event_id == event_id, PreviewSessionApp.cancelled_at.is_(None)).scalar() or 0)


def session_state(e: AdmissionEvent, db: Optional[Session] = None) -> str:
    """명세서 4-3: 날짜 지남=past / 선생님 마감·마감일 지남=closed / 신청 ≥ 정원=full / 그 외 open."""
    today = date.today()
    if (e.end_date or e.start_date) < today:
        return "past"
    if e.is_closed or (e.close_date and e.close_date < today):
        return "closed"
    db = db or object_session(e)
    if e.capacity and db is not None and applied_people(db, e.id) >= e.capacity:
        return "full"
    return "open"


def event_apply_state(e: AdmissionEvent) -> dict:
    if (e.kind or "") != "briefing" or not e.capacity:
        return {"apply_enabled": False, "apply_status": ""}
    return {"apply_enabled": True, "apply_status": session_state(e)}


# ══════════════════════════════════════════════════════════════
#  중학생 화면(공개)
# ══════════════════════════════════════════════════════════════
def _dept_info(name: str, r: Optional[PreviewDept]) -> dict:
    """학과 상세의 코드·한 줄 소개·자격증·하는 일. 학교가 비워 둔 칸은 학과 이름으로 정리한 기본 정보로 채우고,
    채운 칸 이름을 auto 에 적는다(화면이 '학교마다 다를 수 있어요' 안내를 붙인다)."""
    out = {"code": (r.code if r else "") or "", "one_line": (r.one_line if r else "") or "",
           "certs": _lines(r.certs) if r else [], "jobs": _lines(r.jobs) if r else []}
    auto = []
    dd = dept_defaults.lookup(name)
    if dd:
        for k in ("code", "one_line", "certs", "jobs"):
            if not out[k] and dd.get(k):
                out[k] = dd[k]
                auto.append(k)
    out["auto"] = auto
    return out


def _dept_rows(db: Session, school: School) -> Dict[str, PreviewDept]:
    return {d.name: d for d in db.query(PreviewDept).filter(PreviewDept.school_id == school.id).all()}


def _dept_fields(name: str, row: Optional[PreviewDept]) -> List[str]:
    if row and (row.fields or "").strip():
        return [f for f in row.fields.split(",") if f in dept_fields_mod.FIELD_LABEL]
    return dept_fields_mod.classify_one(name)


def _out4(st) -> List[int]:
    """[취업, 진학, 군대·부사관, 기타]. 진학=4년제+전문대+기타 교육기관, 기타=군입대·미진학 등에서 군대를 뺀 것."""
    mil = int(getattr(st, "military_count", 0) or 0)
    return [int(st.employment_count or 0),
            int((st.four_year_count or 0) + (st.junior_college_count or 0) + (st.other_higher_count or 0)),
            mil, max(0, int(st.other_count or 0) - mil)]


def _vis_ok(db: Session, school: School, vis: Optional[str], user: Optional[User]) -> bool:
    """우동직 「취업/진학 정보」 공개 범위를 따른다(2026-12-01 대표 결정 2 A안).
    공개 범위를 정한 적 없는 학교·학과(설정 행이 없음)는 보인다. 유료 여부는 따지지 않는다."""
    if vis is None or vis == "PUBLIC":
        return True
    if vis == "MEMBERS":
        return user is not None
    if vis == "STUDENTS":
        from .admission import _belongs_to
        return user is not None and _belongs_to(db, user, school.id)
    return False                     # PRIVATE


def career_visibility(db: Session, school: School) -> dict:
    """선생님 화면용: 지금 공개 범위와 미리보기에 보이는지(로그인 안 한 중학생 기준)."""
    from .admission import VISIBILITY
    from .models import AdmissionDeptSetting, AdmissionSetting
    setting = db.get(AdmissionSetting, school.id)
    dsets = {r.department: r.visibility for r in db.query(AdmissionDeptSetting).filter(
        AdmissionDeptSetting.school_id == school.id).all()}

    def one(vis):
        return {"value": vis or "", "label": VISIBILITY.get(vis, "정한 적 없음") if vis else "정한 적 없음",
                "shown": _vis_ok(db, school, vis, None)}
    return {"school": one(setting.visibility if setting else None),
            "depts": {d: one(dsets.get(d)) for d in school_depts(school)},
            "hold": bool(setting and getattr(setting, "admin_hold", False)),
            "small_count_threshold": int(setting.small_count_threshold or 0) if setting else 0}


def _hide_small(n: List[int], threshold: int) -> List[Optional[int]]:
    """우동직 '적은 인원 숨김' 기준보다 작은 칸(0 은 빼고)은 숫자 대신 None → 화면에 '소수'(법률 검토 7)."""
    if threshold <= 0:
        return n
    return [None if 0 < v < threshold else v for v in n]


def career_public(db: Session, school: School, user: Optional[User] = None) -> Optional[dict]:
    """졸업 후 진로(명세서 4-4). 우동직 「취업/진학 정보」의 공개 범위를 따른다(대표 결정 2 A안):
    비공개(또는 로그인·재학생 한정)로 둔 학교·학과는 그 조건대로 숨기고, 공개 범위를 정한 적 없는
    학교·학과는 보인다. 운영자가 진학정보를 보류(admin_hold)한 학교는 숨긴다. 학교 전체가 없으면 박스를 숨긴다."""
    from .models import AdmissionDeptSetting, AdmissionSetting
    setting = db.get(AdmissionSetting, school.id)
    if setting is not None and getattr(setting, "admin_hold", False):
        return None
    if not _vis_ok(db, school, setting.visibility if setting else None, user):
        return None
    threshold = int(setting.small_count_threshold or 0) if setting else 0
    dvis = {r.department: r.visibility for r in db.query(AdmissionDeptSetting).filter(
        AdmissionDeptSetting.school_id == school.id).all()}
    st = (db.query(AdmissionStat).filter(AdmissionStat.school_id == school.id,
                                         AdmissionStat.is_published.is_(True),
                                         AdmissionStat.total_graduates > 0)
          .order_by(AdmissionStat.year.desc()).first())
    if not st:
        return None
    order = school_depts(school)
    rows = db.query(AdmissionDeptStat).filter(
        AdmissionDeptStat.school_id == school.id, AdmissionDeptStat.year == st.year,
        AdmissionDeptStat.is_published.is_(True), AdmissionDeptStat.total_graduates > 0).all()
    rows.sort(key=lambda r: order.index(r.department) if r.department in order else 999)
    return {
        "year": st.year, "total": st.total_graduates, "n": _hide_small(_out4(st), threshold),
        "labels": OUT_LABELS, "small_count_threshold": threshold,
        "depts": [{"name": r.department, "total": r.total_graduates, "n": _hide_small(_out4(r), threshold)}
                  for r in rows if r.department in order and _vis_ok(db, school, dvis.get(r.department), user)],
    }


def _video_rows(db: Session, school: School) -> List[dict]:
    rows = db.query(PreviewVideo).filter(PreviewVideo.school_id == school.id).order_by(
        PreviewVideo.department, PreviewVideo.slot).all()
    out = [{"id": v.id, "department": v.department, "slot": v.slot, "title": v.title, "url": v.url,
            "video_id": _youtube_id(v.url)} for v in rows]
    # 학교 영상 칸을 아직 안 채운 학교는 우동직 학교 소개 영상(앞 3개)을 학교 영상으로 보여 준다.
    if not any(v["department"] == "" for v in out):
        from .schemas import youtube_videos
        old = youtube_videos(school.youtube_urls or "")[:3]
        # 옛 영상엔 제목이 없어 「학교 영상 1·2·3」으로 구분한다(대표 점검 3-5).
        for i, v in enumerate(old, start=1):
            out.append({"department": "", "slot": i, "title": f"학교 영상 {i}" if len(old) > 1 else "학교 소개 영상",
                        "url": f"https://youtu.be/{v['video_id']}", "video_id": v["video_id"]})
    return out


_YT_RE = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/|live/))([\w-]{11})")


def _youtube_id(url: str) -> str:
    m = _YT_RE.search(url or "")
    return m.group(1) if m else ""


def _story_public(s: PreviewStory) -> dict:
    """중학생에게 나가는 선배 글. 작성자 이름·글 비밀번호는 절대 넣지 않는다."""
    return {"id": s.id, "year": s.year, "grade": s.grade, "department": s.department,
            "gender": s.gender or "", "before": s.before_text, "after": s.after_text,
            "title": s.title, "body": s.body,
            "date": (s.published_at or s.created_at).date().isoformat()}


def _session_public(db: Session, e: AdmissionEvent) -> dict:
    used = applied_people(db, e.id) if e.capacity else 0
    return {
        "id": e.id, "title": e.title, "date": e.start_date.isoformat(),
        "end_date": e.end_date.isoformat() if e.end_date else None,
        "start": e.start_time or "", "end": e.end_time or "",
        "close": e.close_date.isoformat() if e.close_date else None,
        "mode": e.mode or "offline", "target": e.target or "", "place": e.location or "",
        "capacity": e.capacity, "remaining": max(0, e.capacity - used) if e.capacity else None,
        "link": e.registration_url or "", "button_label": e.button_label or "",
        "image": e.image_url or "", "description": e.description or "",
        "program": _lines(e.program), "exp_depts": _lines(e.exp_depts),
        "state": session_state(e, db), "apply_enabled": bool(e.capacity),
        "d_day": (e.start_date - date.today()).days,
        "close_d_day": (e.close_date - date.today()).days if e.close_date else None,
    }


def _faq_public(i: Inquiry) -> dict:
    return {"id": i.id, "department": i.department or "", "qtype": i.qtype or "",
            "text": i.question, "answer": i.answer, "pinned": bool(i.faq_pinned),
            "date": i.created_at.date().isoformat(),
            "answer_date": i.answered_at.date().isoformat() if i.answered_at else None}


def _faq_ok(i: Inquiry) -> bool:
    return i.status == InquiryStatus.answered and not i.sensitive and (i.qtype or "") != REQ


@router.get("/preview/schools/{school_id}")
def preview_bundle(school_id: int, db: Session = Depends(get_db),
                   user: Optional[User] = Depends(get_current_user_optional)):
    """중학생 화면 한 번에(학교 기본 정보는 /api/schools/{id} 그대로). 비어 있는 칸은 화면이 숨긴다."""
    s = _school_or_404(db, school_id)
    f = features(db, s)
    rows = _dept_rows(db, s)
    stories = db.query(PreviewStory).filter(PreviewStory.school_id == s.id,
                                            PreviewStory.status == "pub").order_by(
        PreviewStory.published_at.desc(), PreviewStory.id.desc()).all() if f["story"] else []
    # 영상 칸(학교·학과 3칸)은 베이직부터. 무료 학교는 우동직 학교 정보의 유튜브 영상을 화면이 그대로 보인다.
    videos = _video_rows(db, s) if f["content"] else []
    depts = []
    for name in school_depts(s):
        r = rows.get(name)
        depts.append({
            "name": name, **_dept_info(name, r),
            "fields": _dept_fields(name, r),
            "videos": sum(1 for v in videos if v["department"] == name),
            "stories": sum(1 for x in stories if x.department == name),
        })
    # 학교설명회(일정·신청)는 베이직부터(명세서 1-1장). 무료 학교는 설명회 탭·박스가 아예 없다.
    evs = db.query(AdmissionEvent).filter(AdmissionEvent.school_id == s.id,
                                          AdmissionEvent.kind == "briefing").order_by(
        AdmissionEvent.start_date.asc()).all() if f["session"] else []
    sessions = [_session_public(db, e) for e in evs]
    faq = [_faq_public(i) for i in db.query(Inquiry).filter(
        Inquiry.school_id == s.id, Inquiry.is_faq.is_(True)).order_by(
        Inquiry.faq_pinned.desc(), Inquiry.answered_at.desc()).all() if _faq_ok(i)] if f["faq"] else []
    library = [_lib_out(x) for x in db.query(PreviewLibrary).filter(
        PreviewLibrary.school_id == s.id).order_by(PreviewLibrary.created_at.desc()).all()] if f["content"] else []
    press_count = db.query(func.count(Article.id)).filter(Article.school_id == s.id).scalar() or 0
    notices = [_notice_out(x) for x in _notice_q(db, s.id).limit(NOTICE_PUBLIC_MAX).all()] if f["content"] else []
    return {
        "school_id": s.id, "f": f, "short_name": s.short_name or "",
        "depts": depts, "career": career_public(db, s, user) if f["career"] else None, "sessions": sessions,
        "stories": [_story_public(x) for x in stories], "videos": videos, "faq": faq,
        "library": library, "lib_categories": LIB_CATEGORIES, "press_count": press_count, "notices": notices,
        "qtypes": {"school": QTYPES_SCHOOL, "dept": QTYPES_DEPT},
        "senior_open": _senior_open(db.get(PreviewSeniorAccount, s.id)) if f["story"] else False,
        # 공용 아이디가 있는지(대표 점검 3-3: 없으면 재학생·졸업생 입구를 아예 숨김)
        "senior_account": bool(f["story"] and db.get(PreviewSeniorAccount, s.id)),
        "me": {"logged_in": bool(user), "role": user.role.value if user else None,
               "child_blocked": bool(user and _child_blocked(user))},
    }


@router.get("/preview/schools/{school_id}/press")
def press(school_id: int, page: int = Query(1, ge=1), per: int = Query(5, ge=1, le=20),
          db: Session = Depends(get_db)):
    """언론에 보도된 우리학교(명세서 4-5). 특성화고신문 기사 중 이 학교 태그(school_id)가 붙은 것만,
    최신순 5개씩. 태그는 기사 수집기가 정식 이름·약칭으로 붙이고, 운영자가 손으로도 고친다."""
    _school_or_404(db, school_id)
    q = db.query(Article).filter(Article.school_id == school_id)
    total = q.count()
    rows = q.order_by(Article.published_at.desc().nullslast(), Article.id.desc()).offset(
        (page - 1) * per).limit(per).all()
    return {"total": total, "page": page, "pages": max(1, (total + per - 1) // per),
            "items": [{"id": a.id, "title": a.title, "url": a.url, "summary": a.summary or "",
                       "thumbnail": a.thumbnail or "", "date": a.published_at.isoformat() if a.published_at else None} for a in rows]}


class HitIn(BaseModel):
    # act = 관심 행동(즐겨찾기·자료 받기·설명회 신청·문의 중 하나, 명세서 1-2장 ④). 하루에 한 사람 1번.
    kind: str = Field("visit", pattern="^(visit|test_start|test_done|act)$")
    source: str = "direct"
    visitor: str = Field("", max_length=80)


_BOT_RE = re.compile(r"bot|crawl|spider|slurp|facebookexternalhit|kakaotalk-scrap|scrap|yeti|daum|headless|"
                     r"lighthouse|preview|curl|wget|python-requests", re.I)


def _skip_hit(request: Request, user: Optional[User], school_id: int) -> bool:
    """그 학교 선생님·운영자·봇은 방문에서 뺀다(명세서 1-2장 ③)."""
    ua = request.headers.get("user-agent", "")
    if not ua or _BOT_RE.search(ua):
        return True
    if user is not None and (user.role == Role.admin or (
            user.role in (Role.school, Role.teacher) and user.school_id == school_id)):
        return True
    return False


def _visitor_hash(school_id: int, day: date, request: Request, given: str) -> str:
    """원래 값은 저장하지 않는다(처리방침 2장: 학교·날짜와 함께 되돌릴 수 없게 바꾼 값)."""
    raw = given or (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                    or (request.client.host if request.client else "")) + \
        request.headers.get("user-agent", "")[:80]
    return hashlib.sha256(f"{school_id}|{day}|{raw}".encode()).hexdigest()[:40]


@router.post("/preview/schools/{school_id}/hit")
def hit(school_id: int, payload: HitIn, request: Request, db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_current_user_optional)):
    """방문·테스트·관심 행동 지표. 같은 사람 하루 1번(명세서 4-7·1-2장)."""
    _school_or_404(db, school_id)
    if _skip_hit(request, user, school_id):
        return {"ok": True, "counted": False}
    day = _kst_today()
    visitor = _visitor_hash(school_id, day, request, payload.visitor)
    src = payload.source if payload.source in SOURCES else "direct"
    try:
        db.add(PreviewEvent(school_id=school_id, day=day, kind=payload.kind, source=src, visitor=visitor))
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"ok": True}


class ViewIn(BaseModel):
    ref: str = Field(..., pattern=r"^(dept|story|video|lib):.{1,80}$")
    visitor: str = Field("", max_length=80)


@router.post("/preview/schools/{school_id}/view")
def view_hit(school_id: int, payload: ViewIn, request: Request, db: Session = Depends(get_db),
             user: Optional[User] = Depends(get_current_user_optional)):
    """학과 상세·선배 이야기·영상·자료를 연 사람(같은 사람 하루 1번). 학과별 관심도·많이 본 콘텐츠(명세서 1-2장 ⑤)."""
    _school_or_404(db, school_id)
    if _skip_hit(request, user, school_id):
        return {"ok": True, "counted": False}
    day = _kst_today()
    try:
        db.add(PreviewView(school_id=school_id, day=day, ref=payload.ref[:90],
                           visitor=_visitor_hash(school_id, day, request, payload.visitor)))
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"ok": True}


@router.post("/preview/stories/{story_id}/report")
def report_story(story_id: int, db: Session = Depends(get_db)):
    st = db.get(PreviewStory, story_id)
    if not st or st.status != "pub":
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    st.report_count = (st.report_count or 0) + 1
    db.commit()
    return {"ok": True, "message": "신고했어요. 학교 선생님이 확인할게요."}


class AskIn(BaseModel):
    department: str = ""          # 비면 학교에 문의
    qtype: str
    text: str = Field(min_length=1, max_length=2000)
    sensitive: bool = False
    consent: bool = False             # [필수] 수집·이용 동의
    provide_consent: bool = False     # [필수] 학교(제3자) 제공 동의
    sensitive_consent: bool = False   # 민감한 내용이면 [필수] 민감정보 처리 동의


def check_text(text: str) -> None:
    t = (text or "").strip()
    if len(t) < 5:
        raise HTTPException(status_code=400, detail="5자 이상 적어 주세요.")
    if _PHONE_RE.search(t) or _EMAIL_RE.search(t) or _CONTACT_RE.search(t):
        raise HTTPException(status_code=400, detail="전화번호·카톡·인스타 같은 연락처는 적을 수 없어요. 답변은 우동직 「내 문의」와 이메일로 받아요.")
    if _BAD_RE.search(t):
        raise HTTPException(status_code=400, detail="쓸 수 없는 말이 들어 있어요. 고쳐서 다시 남겨 주세요.")


def _file_out(f: PreviewInquiryFile, db: Session) -> Optional[dict]:
    if f.kind == "lib":
        lib = db.get(PreviewLibrary, f.library_id) if f.library_id else None
        if not lib:
            return None
        return {"id": f.id, "kind": "lib", "title": lib.title, "size": lib.size, "library_id": lib.id}
    if f.kind == "link":
        return {"id": f.id, "kind": "link", "title": f.title or f.url, "url": f.url}
    return {"id": f.id, "kind": "file", "title": f.file_name, "size": f.size,
            "until": f.expires_at.date().isoformat() if f.expires_at else None,
            "expired": bool(f.deleted_at)}


def _my_inquiry_out(i: Inquiry, db: Session) -> dict:
    files = db.query(PreviewInquiryFile).filter(PreviewInquiryFile.inquiry_id == i.id).all()
    return {"id": i.id, "department": i.department or "", "qtype": i.qtype or "",
            "text": i.question, "sensitive": bool(i.sensitive),
            "date": i.created_at.date().isoformat(), "status": i.status.value,
            "answer": i.answer if i.status == InquiryStatus.answered else "",
            "answer_date": i.answered_at.date().isoformat() if i.answered_at else None,
            "files": [x for x in (_file_out(f, db) for f in files) if x]}


@router.get("/preview/schools/{school_id}/my-inquiries")
def my_inquiries(school_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _school_or_404(db, school_id)
    rows = db.query(Inquiry).filter(Inquiry.school_id == school_id, Inquiry.user_id == user.id).order_by(
        Inquiry.created_at.desc()).all()
    return [_my_inquiry_out(i, db) for i in rows]


def _notify_new_inquiry(inq_id: int) -> None:
    db = SessionLocal()
    try:
        i = db.get(Inquiry, inq_id)
        if not i:
            return
        s = i.school
        place = f"{i.department}에" if i.department else "학교에"
        body = (f"{s.name} 학교 미리보기에서 {place} 새 문의가 들어왔습니다.\n\n"
                f"유형: {i.qtype or '-'}\n"
                + ("내용: (민감한 내용 — 관리 화면에서 열어 보세요)\n" if i.sensitive else f"내용:\n{i.question[:300]}\n")
                + f"\n답변하기: {_site()}/my-school?tab=preview&sub=inbox\n"
                "문의한 사람의 연락처는 메일에 넣지 않습니다.")
        _send_many(_staff_emails(db, s, i.department or ""), f"[학교 미리보기] {s.name} 새 문의", body)
    finally:
        db.close()


@router.post("/preview/schools/{school_id}/inquiries")
def ask(school_id: int, payload: AskIn, background: BackgroundTasks, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    s = _school_or_404(db, school_id)
    if user.role != Role.student:
        raise HTTPException(status_code=403, detail="중학생·학부모 계정으로 남길 수 있어요.")
    if _child_blocked(user):
        raise HTTPException(status_code=403, detail=CHILD_MSG_ASK)
    dept = (payload.department or "").strip()
    if dept and dept not in school_depts(s):
        raise HTTPException(status_code=400, detail="이 학교에 없는 학과입니다.")
    allowed = QTYPES_DEPT if dept else QTYPES_SCHOOL
    if payload.qtype not in allowed:
        raise HTTPException(status_code=400, detail="문의 유형을 골라 주세요.")
    if not payload.consent:
        raise HTTPException(status_code=400, detail="개인정보 수집·이용에 동의해 주세요.")
    if not payload.provide_consent:
        raise HTTPException(status_code=400, detail="문의 내용을 학교에 전달하는 데(제3자 제공) 동의해 주세요.")
    if payload.sensitive and payload.qtype != REQ and not payload.sensitive_consent:
        raise HTTPException(status_code=400, detail="민감한 내용이면 민감정보 처리에 동의해 주세요. 동의하지 않으면 건강 정보는 빼고 남겨 주세요.")
    check_text(payload.text)
    recent = db.query(func.count(Inquiry.id)).filter(
        Inquiry.user_id == user.id, Inquiry.created_at >= datetime.utcnow() - timedelta(minutes=10)).scalar()
    if recent >= 5:
        raise HTTPException(status_code=429, detail="문의를 너무 자주 남겼어요. 잠시 뒤에 다시 해 주세요.")
    i = Inquiry(school_id=s.id, user_id=user.id, asker_name=user.name, contact_email=user.email,
                question=payload.text.strip(), privacy_consent=True, department=dept, qtype=payload.qtype,
                sensitive=bool(payload.sensitive) and payload.qtype != REQ,
                status=InquiryStatus.pending, delivery_status=DeliveryStatus.pending)
    db.add(i)
    db.commit()
    background.add_task(_notify_new_inquiry, i.id)
    who = f"{dept} 담당 선생님" if dept else "입학 담당 선생님"
    return {"ok": True, "message": f"문의를 남겼어요. {who}이 답하면 {user.email}로 알려 드려요.",
            "item": _my_inquiry_out(i, db)}


@router.get("/preview/inquiry-files/{file_id}/download")
def download_req_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """자료 요청으로 받은 자료. 요청한 본인(또는 그 학교 선생님)만."""
    f = db.get(PreviewInquiryFile, file_id)
    i = db.get(Inquiry, f.inquiry_id) if f else None
    if not f or not i:
        raise HTTPException(status_code=404, detail="자료를 찾을 수 없습니다.")
    is_staff = user.role in (Role.school, Role.teacher) and user.school_id == i.school_id
    if i.user_id != user.id and not is_staff:
        raise HTTPException(status_code=403, detail="요청한 본인만 받을 수 있어요.")
    if f.kind == "lib":
        lib = db.get(PreviewLibrary, f.library_id)
        if not lib:
            raise HTTPException(status_code=404, detail="자료실에서 지운 자료입니다.")
        return _lib_file(lib, db)
    if f.kind != "file" or f.deleted_at or not f.file_path:
        raise HTTPException(status_code=410, detail="받을 수 있는 기간(30일)이 지나 지워진 파일이에요. 필요하면 다시 문의해 주세요.")
    path = os.path.join(PRIVATE_DIR, f.file_path)
    if not os.path.exists(path):
        raise HTTPException(status_code=410, detail="파일이 지워졌어요.")
    return FileResponse(path, filename=f.file_name)


# ══════════════════════════════════════════════════════════════
#  설명회 신청(계정 또는 비회원)
# ══════════════════════════════════════════════════════════════
class ApplyIn(BaseModel):
    who: str
    grade: str = Field("", max_length=10)
    people: int = Field(1, ge=1, le=4)
    interest_dept: str = Field("", max_length=60)
    question: str = Field("", max_length=500)
    consent: bool = False             # [필수] 수집·이용 동의
    provide_consent: bool = False     # [필수] 학교(제3자) 제공 동의
    # 비회원만
    guest_name: str = Field("", max_length=40)
    guardian_phone: str = Field("", max_length=30)
    email: str = Field("", max_length=120)
    under14: bool = False             # 신청하는 학생이 만 14세 미만 → 보호자 휴대폰 인증 필수
    guardian_token: str = Field("", max_length=100)   # /api/phone/verify-code(purpose=guardian) 결과


def _event_or_404(db: Session, event_id: int) -> AdmissionEvent:
    e = db.get(AdmissionEvent, event_id)
    if not e or (e.kind or "") != "briefing":
        raise HTTPException(status_code=404, detail="설명회를 찾을 수 없습니다.")
    return e


def _app_out(a: PreviewSessionApp, db: Session, staff: bool = False) -> dict:
    out = {"id": a.id, "event_id": a.event_id, "who": a.who, "grade": a.grade, "people": a.people,
           "interest_dept": a.interest_dept, "question": a.question,
           "date": a.created_at.date().isoformat(), "cancelled": bool(a.cancelled_at),
           "guest": a.user_id is None}
    if staff:
        u = db.get(User, a.user_id) if a.user_id else None
        out.update({"name": (u.name if u else a.guest_name) or ("(지움)" if a.purged_at else ""),
                    # 계정 신청자의 계정 휴대폰은 학교에 넘기지 않는다(최소 제공, 법률 검토 8).
                    # 비회원은 보호자 휴대폰이 연락 수단이라 그대로 보인다.
                    "email": (u.email if u else a.email) or "", "phone": a.guardian_phone or "",
                    "guardian_verified": bool(a.guardian_verified_at),
                    "purged": bool(a.purged_at)})
    return out


def _session_mail_text(e: AdmissionEvent, s: School) -> str:
    when = f"{e.start_date.isoformat()} {e.start_time or ''}{('~' + e.end_time) if e.end_time else ''}".strip()
    where = "온라인" + (f" ({e.registration_url})" if e.registration_url else "") if (e.mode == "online") else (e.location or "")
    return f"설명회: {e.title}\n일시: {when}\n장소: {where}\n학교: {s.name}\n"


@router.post("/preview/sessions/{event_id}/apply")
def apply_session(event_id: int, payload: ApplyIn, background: BackgroundTasks,
                  db: Session = Depends(get_db), user: Optional[User] = Depends(get_current_user_optional)):
    e = _event_or_404(db, event_id)
    s = _school_or_404(db, e.school_id)
    need(db, s, "session")
    if not e.capacity:
        raise HTTPException(status_code=400, detail="이 설명회는 학교 안내에 따라 따로 신청해 주세요.")
    st = session_state(e, db)
    if st != "open":
        raise HTTPException(status_code=400, detail={"full": "정원이 다 찼어요.", "closed": "신청이 마감됐어요.",
                                                     "past": "이미 지난 설명회예요."}[st])
    if payload.who not in WHO_CHOICES:
        raise HTTPException(status_code=400, detail="누가 오는지 골라 주세요.")
    if not payload.consent:
        raise HTTPException(status_code=400, detail="개인정보 수집·이용에 동의해 주세요.")
    if not payload.provide_consent:
        raise HTTPException(status_code=400, detail="신청 정보를 학교에 전달하는 데(제3자 제공) 동의해 주세요.")
    if applied_people(db, e.id) + payload.people > e.capacity:
        raise HTTPException(status_code=400, detail="남은 자리보다 인원이 많아요. 인원을 줄여 주세요.")
    if len(payload.question.strip()) >= 5:
        check_text(payload.question)
    a = PreviewSessionApp(event_id=e.id, school_id=s.id, who=payload.who, grade=payload.grade.strip(),
                          people=payload.people, interest_dept=payload.interest_dept.strip(),
                          question=payload.question.strip(), consent_at=datetime.utcnow())
    if user:
        if user.role != Role.student:
            raise HTTPException(status_code=403, detail="중학생·학부모 계정으로 신청해 주세요(또는 로그아웃 후 비회원 신청).")
        if _child_blocked(user):
            raise HTTPException(status_code=403, detail=CHILD_MSG_APPLY)
        dup = db.query(PreviewSessionApp).filter(PreviewSessionApp.event_id == e.id,
                                                 PreviewSessionApp.user_id == user.id,
                                                 PreviewSessionApp.cancelled_at.is_(None)).first()
        if dup:
            raise HTTPException(status_code=400, detail="이미 신청한 설명회예요. 「내 신청」에서 확인하세요.")
        a.user_id = user.id
        to = user.email
    else:
        name = payload.guest_name.strip()
        phone = re.sub(r"[^\d-]", "", payload.guardian_phone)
        to = payload.email.strip()
        if len(name) < 2:
            raise HTTPException(status_code=400, detail="신청자 이름을 적어 주세요.")
        if len(re.sub(r"\D", "", phone)) < 10:
            raise HTTPException(status_code=400, detail="보호자 휴대폰 번호를 정확히 적어 주세요.")
        if not _EMAIL_RE.fullmatch(to):
            raise HTTPException(status_code=400, detail="안내 받을 이메일을 정확히 적어 주세요.")
        if payload.under14:
            # 시행령 제17조의2의 법정대리인 동의 확인 방법(문자메시지). 우동직 문자 인증을 그대로 쓴다
            # (2026-12-01 대표 결정 3 A안). 토큰은 인증한 번호와 입력한 번호가 같아야 통과한다.
            from .main import consume_phone_token
            consume_phone_token(db, payload.guardian_token, "guardian", phone)
            a.guardian_verified_at = datetime.utcnow()
        a.guest_name, a.guardian_phone, a.email = name, phone, to
        a.cancel_token = secrets.token_urlsafe(24)
    db.add(a)
    db.commit()
    body = (f"{s.name} 설명회 신청이 완료되었습니다.\n\n" + _session_mail_text(e, s)
            + f"인원: {a.people}명\n\n")
    if a.cancel_token:
        body += f"신청을 취소하려면: {_site()}/preview/cancel/{a.cancel_token}\n"
    else:
        body += f"신청 확인·취소: {_site()}/schools/{s.id}?tab=session\n"
    body += f"\n신청자 이름·연락처는 설명회 후 {APP_KEEP_DAYS}일 안에 자동으로 지워집니다."
    background.add_task(_send, to, f"[{s.name}] 설명회 신청 완료", body)
    return {"ok": True, "message": "신청했어요. 확인 메일을 보냈어요.", "item": _app_out(a, db)}


@router.get("/preview/schools/{school_id}/my-apps")
def my_apps(school_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(PreviewSessionApp).filter(PreviewSessionApp.school_id == school_id,
                                              PreviewSessionApp.user_id == user.id,
                                              PreviewSessionApp.cancelled_at.is_(None)).all()
    return [_app_out(a, db) for a in rows]


@router.delete("/preview/apps/{app_id}")
def cancel_my_app(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = db.get(PreviewSessionApp, app_id)
    if not a or a.user_id != user.id:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    a.cancelled_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.get("/preview/cancel/{token}")
def guest_cancel_info(token: str, db: Session = Depends(get_db)):
    a = db.query(PreviewSessionApp).filter(PreviewSessionApp.cancel_token == token).first()
    if not a:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없어요. 이미 지워졌을 수 있어요.")
    e = db.get(AdmissionEvent, a.event_id)
    s = db.get(School, a.school_id)
    return {"school": s.name if s else "", "school_id": a.school_id, "title": e.title if e else "",
            "date": e.start_date.isoformat() if e else None, "people": a.people,
            "cancelled": bool(a.cancelled_at)}


@router.post("/preview/cancel/{token}")
def guest_cancel(token: str, db: Session = Depends(get_db)):
    a = db.query(PreviewSessionApp).filter(PreviewSessionApp.cancel_token == token).first()
    if not a:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없어요.")
    if not a.cancelled_at:
        a.cancelled_at = datetime.utcnow()
        db.commit()
    return {"ok": True, "message": "신청을 취소했어요."}


# ══════════════════════════════════════════════════════════════
#  자료실(공개 내려받기)
# ══════════════════════════════════════════════════════════════
def _lib_out(x: PreviewLibrary) -> dict:
    ext = os.path.splitext(x.file_name)[1].lstrip(".").upper()[:4] or "파일"
    return {"id": x.id, "title": x.title, "category": x.category, "description": x.description or "",
            "file_name": x.file_name, "size": x.size, "type": ext, "downloads": x.download_count,
            "date": x.created_at.date().isoformat()}


def _lib_file(lib: PreviewLibrary, db: Session):
    path = os.path.join(UPLOAD_DIR, lib.file_path)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="파일이 없습니다.")
    lib.download_count = (lib.download_count or 0) + 1
    db.commit()
    return FileResponse(path, filename=lib.file_name)


@router.get("/preview/library/{lib_id}/download")
def download_lib(lib_id: int, db: Session = Depends(get_db)):
    lib = db.get(PreviewLibrary, lib_id)
    if not lib:
        raise HTTPException(status_code=404, detail="자료를 찾을 수 없습니다.")
    return _lib_file(lib, db)


# ══════════════════════════════════════════════════════════════
#  학교 공지사항(2026-12-03) — 자료실과 같은 플랜 기능(content)·같은 선생님이 쓴다
# ══════════════════════════════════════════════════════════════
NOTICE_PUBLIC_MAX = 100
NOTICE_TITLE_MAX, NOTICE_BODY_MAX = 120, 5000


def _notice_q(db: Session, school_id: int):
    return db.query(PreviewNotice).filter(PreviewNotice.school_id == school_id).order_by(
        PreviewNotice.is_pinned.desc(), PreviewNotice.created_at.desc(), PreviewNotice.id.desc())


def _notice_out(x: PreviewNotice) -> dict:
    return {"id": x.id, "title": x.title, "body": x.body or "", "pinned": bool(x.is_pinned),
            "views": x.view_count or 0, "date": x.created_at.date().isoformat(),
            "edited": bool(x.updated_at and x.created_at and (x.updated_at - x.created_at).total_seconds() > 60)}


@router.post("/preview/notices/{notice_id}/view")
def view_notice(notice_id: int, db: Session = Depends(get_db)):
    x = db.get(PreviewNotice, notice_id)
    if not x:
        raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
    x.view_count = (x.view_count or 0) + 1
    db.commit()
    return {"views": x.view_count}


# ══════════════════════════════════════════════════════════════
#  재학생·졸업생 — 학교 공용 아이디
# ══════════════════════════════════════════════════════════════
SENIOR_TTL_HOURS = 12
_senior_fail: Dict[str, List[float]] = {}


def _senior_open(acc: Optional[PreviewSeniorAccount]) -> bool:
    if not acc or not acc.is_open:
        return False
    t = _kst_today()
    return (acc.start_date is None or acc.start_date <= t) and (acc.end_date is None or t <= acc.end_date)


def _senior_token(acc: PreviewSeniorAccount) -> str:
    return jwt.encode({"typ": "senior", "sch": acc.school_id, "v": acc.pw_version,
                       "exp": datetime.utcnow() + timedelta(hours=SENIOR_TTL_HOURS)},
                      SECRET_KEY, algorithm=ALGORITHM)


def senior_ctx(x_senior_token: str = Header("", alias="X-Senior-Token"),
               db: Session = Depends(get_db)) -> PreviewSeniorAccount:
    try:
        p = jwt.decode(x_senior_token or "", SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="학교에서 받은 공용 아이디로 다시 로그인해 주세요.")
    if p.get("typ") != "senior":
        raise HTTPException(status_code=401, detail="학교에서 받은 공용 아이디로 다시 로그인해 주세요.")
    acc = db.get(PreviewSeniorAccount, int(p.get("sch") or 0))
    if not acc or acc.pw_version != p.get("v"):
        raise HTTPException(status_code=401, detail="비밀번호가 바뀌었어요. 선생님께 새 비밀번호를 받아 다시 로그인해 주세요.")
    s = db.get(School, acc.school_id)
    if not s or not features(db, s)["story"]:
        raise HTTPException(status_code=403, detail="지금은 이 학교의 선배 이야기 쓰기를 쓸 수 없어요.")
    return acc


class SeniorLoginIn(BaseModel):
    login_id: str = Field(max_length=40)
    password: str = Field(max_length=80)


def _senior_info(db: Session, acc: PreviewSeniorAccount) -> dict:
    s = db.get(School, acc.school_id)
    return {"school_id": s.id, "school_name": s.name, "login_id": acc.login_id,
            "open": _senior_open(acc), "is_open": bool(acc.is_open),
            "start": acc.start_date.isoformat() if acc.start_date else None,
            "end": acc.end_date.isoformat() if acc.end_date else None,
            "ended": bool(acc.end_date and acc.end_date < _kst_today()),
            "depts": school_depts(s)}


@router.post("/preview/senior/login")
def senior_login(payload: SeniorLoginIn, db: Session = Depends(get_db)):
    key = payload.login_id.strip().lower()
    now = time.time()
    fails = [t for t in _senior_fail.get(key, []) if now - t < 600]
    if len(fails) >= 10:
        raise HTTPException(status_code=429, detail="여러 번 틀렸어요. 10분 뒤에 다시 해 주세요.")
    acc = db.query(PreviewSeniorAccount).filter(func.lower(PreviewSeniorAccount.login_id) == key).first()
    if not acc or not verify_password(payload.password, acc.password_hash):
        _senior_fail[key] = fails + [now]
        raise HTTPException(status_code=401, detail="아이디나 비밀번호가 맞지 않아요. 학교에서 받은 공용 아이디인지 확인해 주세요.")
    s = db.get(School, acc.school_id)
    if not s or not features(db, s)["story"]:
        raise HTTPException(status_code=403, detail="지금은 이 학교의 선배 이야기 쓰기를 쓸 수 없어요.")
    _senior_fail.pop(key, None)
    return {"token": _senior_token(acc), **_senior_info(db, acc)}


@router.get("/preview/senior/me")
def senior_me(db: Session = Depends(get_db), acc: PreviewSeniorAccount = Depends(senior_ctx)):
    return _senior_info(db, acc)


class StoryIn(BaseModel):
    author_name: str = Field(min_length=2, max_length=40)
    year: int = Field(ge=1990, le=2100)
    grade: str
    department: str = Field(max_length=60)
    gender: str = Field("", max_length=4)
    before: str = Field(min_length=2, max_length=200)
    after: str = Field(min_length=2, max_length=200)
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    password: str = Field("", max_length=6)
    news_ok: bool = False
    consent: bool = False


def _check_story(payload: StoryIn, s: School) -> None:
    if payload.grade not in GRADES:
        raise HTTPException(status_code=400, detail="학년을 골라 주세요.")
    if payload.department not in school_depts(s):
        raise HTTPException(status_code=400, detail="학과를 골라 주세요.")
    if len(payload.body.strip()) < 100:
        raise HTTPException(status_code=400, detail=f"이야기는 100자 이상 써 주세요(지금 {len(payload.body.strip())}자).")
    for t in (payload.before, payload.after, payload.title, payload.body):
        if _BAD_RE.search(t):
            raise HTTPException(status_code=400, detail="쓸 수 없는 말이 들어 있어요.")
        if _PHONE_RE.search(t) or _EMAIL_RE.search(t):
            raise HTTPException(status_code=400, detail="전화번호·이메일 같은 연락처는 적을 수 없어요.")


def _story_mine(s: PreviewStory) -> dict:
    return {**_story_public(s), "author_name": s.author_name, "status": s.status,
            "teacher_note": s.teacher_note or "", "news_ok": bool(s.news_ok),
            "created": s.created_at.date().isoformat()}


def _notify_story_pending(story_id: int) -> None:
    db = SessionLocal()
    try:
        st = db.get(PreviewStory, story_id)
        if not st:
            return
        s = db.get(School, st.school_id)
        body = (f"{s.name} 선배 이야기에 확인할 글이 있습니다.\n\n"
                f"학과: {st.department}\n한마디: {st.title}\n\n"
                f"확인·공개: {_site()}/my-school?tab=preview&sub=story\n"
                "공개하려면 내용이 사실인지 확인하고 「사실 확인함」에 체크해 주세요.")
        _send_many(_staff_emails(db, s, kind="story"), f"[학교 미리보기] {s.name} 선배 이야기 확인 대기", body)
    finally:
        db.close()


@router.post("/preview/senior/stories")
def senior_write(payload: StoryIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 acc: PreviewSeniorAccount = Depends(senior_ctx)):
    s = db.get(School, acc.school_id)
    if not _senior_open(acc):
        raise HTTPException(status_code=403, detail="지금은 새 글을 쓰는 기간이 아니에요. 이미 쓴 글은 「내 글」에서 고칠 수 있어요.")
    if not payload.consent:
        raise HTTPException(status_code=400, detail="필수 동의 항목에 모두 체크해 주세요.")
    if not re.fullmatch(r"\d{4,6}", payload.password or ""):
        raise HTTPException(status_code=400, detail="글 비밀번호는 숫자 4~6자리로 정해 주세요.")
    _check_story(payload, s)
    n, mins = STORY_BURST
    recent = db.query(func.count(PreviewStory.id)).filter(
        PreviewStory.school_id == s.id,
        PreviewStory.created_at >= datetime.utcnow() - timedelta(minutes=mins)).scalar()
    if recent >= n:
        raise HTTPException(status_code=429, detail=f"{mins}분 안에 {n}편이 넘게 올라와서 잠시 막았어요. 조금 뒤에 다시 써 주세요.")
    st = PreviewStory(school_id=s.id, author_name=payload.author_name.strip(), year=payload.year,
                      grade=payload.grade, department=payload.department, gender=payload.gender.strip(),
                      before_text=payload.before.strip(), after_text=payload.after.strip(),
                      title=payload.title.strip(), body=payload.body.strip(),
                      pw_hash=hash_password(payload.password), news_ok=payload.news_ok,
                      consent_at=datetime.utcnow(), status="pending")
    db.add(st)
    db.commit()
    background.add_task(_notify_story_pending, st.id)
    return {"ok": True, "id": st.id, "message": "제출했어요. 선생님이 확인하면 공개돼요."}


@router.get("/preview/senior/stories")
def senior_list(db: Session = Depends(get_db), acc: PreviewSeniorAccount = Depends(senior_ctx)):
    """이 공용 아이디로 쓴 글 목록. 여러 학생이 같이 쓰는 아이디라 이름은 빼고, 열려면 글 비밀번호."""
    rows = db.query(PreviewStory).filter(PreviewStory.school_id == acc.school_id).order_by(
        PreviewStory.created_at.desc()).all()
    return [{"id": r.id, "title": r.title, "department": r.department, "grade": r.grade, "year": r.year,
             "status": r.status, "created": r.created_at.date().isoformat()} for r in rows]


class StoryPw(BaseModel):
    password: str = Field(max_length=6)


def _mine_or_403(db: Session, acc: PreviewSeniorAccount, story_id: int, pw: str) -> PreviewStory:
    st = db.get(PreviewStory, story_id)
    if not st or st.school_id != acc.school_id:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없어요.")
    if not verify_password(pw or "", st.pw_hash):
        raise HTTPException(status_code=403, detail="글 비밀번호가 맞지 않아요. 잊었으면 선생님께 초기화를 부탁하세요.")
    return st


@router.post("/preview/senior/stories/{story_id}/open")
def senior_open_story(story_id: int, payload: StoryPw, db: Session = Depends(get_db),
                      acc: PreviewSeniorAccount = Depends(senior_ctx)):
    return _story_mine(_mine_or_403(db, acc, story_id, payload.password))


class StoryEditIn(StoryIn):
    current_password: str = Field(max_length=6)


@router.put("/preview/senior/stories/{story_id}")
def senior_edit(story_id: int, payload: StoryEditIn, background: BackgroundTasks,
                db: Session = Depends(get_db), acc: PreviewSeniorAccount = Depends(senior_ctx)):
    """기간 밖이어도 고치기·지우기는 된다. 고치면 다시 '확인 중'으로 돌아간다."""
    st = _mine_or_403(db, acc, story_id, payload.current_password)
    s = db.get(School, acc.school_id)
    _check_story(payload, s)
    st.author_name, st.year, st.grade = payload.author_name.strip(), payload.year, payload.grade
    st.department, st.gender = payload.department, payload.gender.strip()
    st.before_text, st.after_text = payload.before.strip(), payload.after.strip()
    st.title, st.body, st.news_ok = payload.title.strip(), payload.body.strip(), payload.news_ok
    if payload.password:
        if not re.fullmatch(r"\d{4,6}", payload.password):
            raise HTTPException(status_code=400, detail="글 비밀번호는 숫자 4~6자리예요.")
        st.pw_hash = hash_password(payload.password)
    if st.status in ("pub", "revise"):
        st.status, st.fact_checked = "pending", False
    db.commit()
    background.add_task(_notify_story_pending, st.id)
    return {"ok": True, "item": _story_mine(st), "message": "고쳤어요. 선생님이 다시 확인하면 공개돼요."}


@router.delete("/preview/senior/stories/{story_id}")
def senior_delete(story_id: int, payload: StoryPw, db: Session = Depends(get_db),
                  acc: PreviewSeniorAccount = Depends(senior_ctx)):
    st = _mine_or_403(db, acc, story_id, payload.password)
    db.delete(st)
    db.commit()
    return {"ok": True, "message": "글을 지웠어요. 이름도 함께 지워졌어요."}


# ══════════════════════════════════════════════════════════════
#  초대 메일 링크(선생님이 비밀번호를 직접 정한다 — 총괄도 모름)
# ══════════════════════════════════════════════════════════════
INVITE_DAYS = 7


def _make_invite(db: Session, user: User, kind: str) -> str:
    raw = secrets.token_urlsafe(32)
    db.query(PreviewInvite).filter(PreviewInvite.user_id == user.id, PreviewInvite.used_at.is_(None)).update(
        {PreviewInvite.used_at: datetime.utcnow()}, synchronize_session=False)   # 옛 링크는 못 쓰게
    db.add(PreviewInvite(user_id=user.id, token_hash=hashlib.sha256(raw.encode()).hexdigest(), kind=kind,
                         expires_at=datetime.utcnow() + timedelta(days=INVITE_DAYS)))
    db.commit()
    return f"{_site()}/preview-invite/{raw}"


def _invite_or_404(db: Session, token: str) -> PreviewInvite:
    inv = db.query(PreviewInvite).filter(
        PreviewInvite.token_hash == hashlib.sha256((token or "").encode()).hexdigest()).first()
    if not inv or inv.used_at or inv.expires_at < datetime.utcnow():
        raise HTTPException(status_code=404, detail="링크가 만료됐거나 이미 쓴 링크예요. 총괄 선생님께 다시 보내 달라고 해 주세요.")
    return inv


@router.get("/preview/invite/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    inv = _invite_or_404(db, token)
    u = db.get(User, inv.user_id)
    s = db.get(School, u.school_id) if u else None
    return {"kind": inv.kind, "name": u.name, "email": u.email, "school": s.name if s else "",
            "role": role_label("admission" if (u.staff_role or "") == "admission" else "dept", u.department or "")}


class InviteSetIn(BaseModel):
    password: str = Field(min_length=8, max_length=80)


@router.post("/preview/invite/{token}")
def invite_set(token: str, payload: InviteSetIn, db: Session = Depends(get_db)):
    inv = _invite_or_404(db, token)
    pw = payload.password
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)):
        raise HTTPException(status_code=400, detail="비밀번호는 영문과 숫자를 섞어 8자 이상으로 정해 주세요.")
    u = db.get(User, inv.user_id)
    u.password_hash = hash_password(pw)
    u.must_change_password = False
    u.is_active = True
    inv.used_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "email": u.email, "message": "비밀번호를 정했어요. 이제 이 이메일로 로그인하세요."}


# ══════════════════════════════════════════════════════════════
#  선생님 — 운영 현황
# ══════════════════════════════════════════════════════════════
def _scoped_inquiries(db: Session, st: Staff):
    rows = db.query(Inquiry).filter(Inquiry.school_id == st.school.id).order_by(Inquiry.created_at.desc()).all()
    return [i for i in rows if st.can_inquiry(i)]


def onboarding(db: Session, s: School) -> List[dict]:
    """오픈 전 온보딩 체크리스트(점검답변지 4-3). 학교가 손으로 체크하지 않고, 실제 데이터로 저절로 채워진다.
    sub = 학교 미리보기 관리의 하위 탭, tab = 학교 관리의 상단 탭(학교 정보 등)."""
    depts = school_depts(s)
    rows = _dept_rows(db, s)
    today = date.today()
    teachers = db.query(User).filter(User.school_id == s.id, User.role == Role.teacher, User.is_active.is_(True)).all()
    acc = db.get(PreviewSeniorAccount, s.id)
    evs = db.query(AdmissionEvent).filter(AdmissionEvent.school_id == s.id, AdmissionEvent.kind == "briefing",
                                          AdmissionEvent.start_date >= today).all()
    has_school_video = bool(db.query(PreviewVideo.id).filter(PreviewVideo.school_id == s.id,
                                                             PreviewVideo.department == "").first())         or bool((s.youtube_urls or "").strip())
    filled = [d for d in depts if rows.get(d) and (rows[d].one_line or "").strip()
              and ((rows[d].certs or "").strip() or (rows[d].jobs or "").strip())]
    testable = [d for d in depts if _dept_fields(d, rows.get(d))]

    missing = [n for n, v in (("학교 사진", s.hero_image), ("전화번호", s.phone), ("홈페이지", s.website)) if not v]

    def item(key, title, desc, done, sub="", tab="", note=""):
        return {"key": key, "title": title, "desc": desc, "done": bool(done), "sub": sub, "tab": tab, "note": note}

    # 플랜에 없는 기능의 할 일은 빼고 센다(명세서 1-2장 준비도: 플랜에 있는 항목만).
    f = features(db, s)
    lim = account_limit(s)
    need_key = {"teacher": lim is None or lim > 1, "career": f["career"], "test": f["content"],
                "senior": f["story"], "story": f["story"], "session": f["session"],
                "lib": f["content"], "video": f["content"]}
    items = [
        item("info", "학교 사진·연락처 확인", "학교 사진, 전화번호, 홈페이지 주소가 첫 화면에 보여요.",
             not missing, tab="profile", note=("비어 있음: " + ", ".join(missing)) if missing else ""),
        item("teacher", "입학 담당 선생님 초대", "학교 문의 알림을 받고 답할 선생님을 1명 이상 초대해요.",
             any((u.staff_role or "") == "admission" for u in teachers), tab="teachers"),
        item("dept", "학과 정보 채우기", "학과마다 한 줄 설명과 자격증·하는 일을 넣어요.",
             depts and len(filled) == len(depts), sub="dept", note=f"{len(filled)}/{len(depts)}개 학과"),
        item("career", "졸업 후 진로 입력", "학교 전체 졸업생 진로를 넣으면 첫 화면 두 번째 칸에 보여요.",
             career_public(db, s) is not None, sub="career", note=_career_note(db, s)),
        item("test", "학과 찾기 테스트 계열 확인", "학과마다 계열이 맞게 붙었는지 확인해요(학과 2개 이상).",
             len(testable) >= 2 and len(testable) == len(depts), sub="dept", note=f"{len(testable)}/{len(depts)}개 학과"),
        item("senior", "선배 이야기 공용 아이디 열기", "공용 아이디를 만들고 쓰기 기간을 열어 재학생·졸업생에게 알려요.",
             _senior_open(acc), sub="story"),
        item("story", "선배 이야기 1편 이상 공개", "사실을 확인한 글이 1편 이상 있어야 중학생 화면에 선배 이야기 탭이 생겨요.",
             db.query(PreviewStory.id).filter(PreviewStory.school_id == s.id, PreviewStory.status == "pub").first(),
             sub="story"),
        item("session", "다가오는 설명회 등록", "정원을 넣은 설명회를 1개 이상 등록하면 신청을 받아요.",
             any(e.capacity for e in evs), sub="session"),
        item("lib", "자료실에 자료 1개 이상", "입학 안내 같은 자료를 올리면 자료실 탭이 생겨요.",
             db.query(PreviewLibrary.id).filter(PreviewLibrary.school_id == s.id).first(), sub="lib"),
        item("video", "학교 영상 1편 이상", "학교 소개 영상 칸에 유튜브 링크를 넣어요.", has_school_video, sub="video"),
    ]
    return [x for x in items if need_key.get(x["key"], True)]


@router.get("/preview/admin/summary")
def admin_summary(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    s = st.school
    now = datetime.utcnow()
    inqs = _scoped_inquiries(db, st)
    pending = [i for i in inqs if i.status == InquiryStatus.pending]
    overdue = [i for i in pending if i.created_at <= now - timedelta(days=OVERDUE_DAYS)]
    stories_pending = db.query(func.count(PreviewStory.id)).filter(
        PreviewStory.school_id == s.id, PreviewStory.status == "pending").scalar()
    reported = db.query(func.count(PreviewStory.id)).filter(
        PreviewStory.school_id == s.id, PreviewStory.report_count > 0, PreviewStory.status == "pub").scalar()
    evs = db.query(AdmissionEvent).filter(AdmissionEvent.school_id == s.id, AdmissionEvent.kind == "briefing").all()
    closing = [e for e in evs if e.capacity and session_state(e, db) == "open" and e.close_date
               and (e.close_date - date.today()).days <= 3]
    depts = school_depts(s)
    vids = {(v.department, v.slot) for v in db.query(PreviewVideo).filter(PreviewVideo.school_id == s.id).all()}
    keys = [""] + depts if st.role != "dept" else [st.dept]
    empty_video = sum(1 for k in keys for n in (1, 2, 3) if (k, n) not in vids)
    since = _kst_today() - timedelta(days=30)
    vis = dict(db.query(PreviewEvent.source, func.count(PreviewEvent.id)).filter(
        PreviewEvent.school_id == s.id, PreviewEvent.kind == "visit", PreviewEvent.day >= since).group_by(
        PreviewEvent.source).all())
    tests = dict(db.query(PreviewEvent.kind, func.count(PreviewEvent.id)).filter(
        PreviewEvent.school_id == s.id, PreviewEvent.kind.in_(["test_start", "test_done"]),
        PreviewEvent.day >= since).group_by(PreviewEvent.kind).all())
    answered = [i for i in inqs if i.answered_at]
    avg = (round(sum(max(0.0, (i.answered_at - i.created_at).total_seconds() / 86400) for i in answered)
                 / len(answered), 1) if answered else None)
    apps = db.query(func.count(PreviewSessionApp.id), func.coalesce(func.sum(PreviewSessionApp.people), 0)).filter(
        PreviewSessionApp.school_id == s.id, PreviewSessionApp.cancelled_at.is_(None)).first()
    downloads = db.query(func.coalesce(func.sum(PreviewLibrary.download_count), 0)).filter(
        PreviewLibrary.school_id == s.id).scalar()
    page = f"{_site()}/schools/{s.id}"
    from .main import PLAN_META
    lim = account_limit(s)
    accounts = db.query(func.count(User.id)).filter(
        User.school_id == s.id, User.role.in_([Role.school, Role.teacher]), User.is_active.is_(True)).scalar() or 0
    return {
        "onboarding": onboarding(db, s),
        # 플랜(명세서 1-1장): 켜진 기능, 기능마다 가장 낮은 플랜(🔒 표시), 계정 한도
        "plan": {"key": _plan_of(s).value, "label": PLAN_META[_plan_of(s)]["label"],
                 "paused": bool(getattr(s, "plan_paused", False)), "free_until": _free_until()},
        "features": features(db, s), "feature_plans": feature_plans(db),
        "accounts": {"used": accounts, "limit": lim},
        "me": {"name": st.user.name, "role": st.role, "department": st.dept, "label": st.label()},
        "school": {"id": s.id, "name": s.name, "short_name": s.short_name or "", "depts": depts},
        "todo": {"unanswered": len(pending), "overdue": len(overdue), "stories_pending": stories_pending,
                 "reported": reported, "closing": [{"id": e.id, "title": e.title, "close": e.close_date.isoformat()}
                                                   for e in closing], "empty_video": empty_video},
        "numbers": {"visits_30d": sum(vis.values()), "visits_by_source": vis,
                    "test_start_30d": tests.get("test_start", 0), "test_done_30d": tests.get("test_done", 0),
                    "inquiries": len(inqs), "answered": len(answered), "avg_first_answer_days": avg,
                    "stories_pub": db.query(func.count(PreviewStory.id)).filter(
                        PreviewStory.school_id == s.id, PreviewStory.status == "pub").scalar(),
                    "session_apps": int(apps[0] or 0), "session_people": int(apps[1] or 0),
                    "downloads": int(downloads or 0)},
        "page_url": page,
        "share_url": f"{page}?from=share",
        "link": _link_info(db, s),
        "report_mail": s.preview_report_mail is not False,
        "report_ready": _report_year(_kst_today()) >= REPORT_FIRST_YEAR,
        "report_first": f"{REPORT_FIRST_YEAR}-12-01",
    }


# ══════════════════════════════════════════════════════════════
#  선생님 — 문의 답변
# ══════════════════════════════════════════════════════════════
def _staff_inquiry_out(db: Session, i: Inquiry, st: Staff) -> dict:
    files = db.query(PreviewInquiryFile).filter(PreviewInquiryFile.inquiry_id == i.id).all()
    u = db.get(User, i.user_id) if i.user_id else None
    grade = ""
    if u and u.birth_date:
        a = _age(u.birth_date)
        grade = {13: "중1", 14: "중2", 15: "중3"}.get(a or 0, "")
    return {
        "id": i.id, "department": i.department or "", "qtype": i.qtype or "",
        "place": f"{i.department} 문의" if i.department else "학교 문의",
        "text": "" if i.sensitive else i.question, "sensitive": bool(i.sensitive),
        "asker": (u.name if u else i.asker_name) or "문의자", "grade": grade,
        "from_preview": bool(i.user_id), "date": i.created_at.date().isoformat(),
        "days": (datetime.utcnow() - i.created_at).days,
        "status": i.status.value, "answer": i.answer or "",
        "answer_date": i.answered_at.date().isoformat() if i.answered_at else None,
        "is_faq": bool(i.is_faq), "faq_pinned": bool(i.faq_pinned), "faq_ok": _faq_ok(i),
        "files": [x for x in (_file_out(f, db) for f in files) if x],
        "delivery_status": i.delivery_status.value if i.delivery_status else "",
    }


@router.get("/preview/admin/inquiries")
def admin_inquiries(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    return [_staff_inquiry_out(db, i, st) for i in _scoped_inquiries(db, st)]


def _inq_or_404(db: Session, st: Staff, inquiry_id: int) -> Inquiry:
    i = db.get(Inquiry, inquiry_id)
    if not i or i.school_id != st.school.id or not st.can_inquiry(i):
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    return i


@router.post("/preview/admin/inquiries/{inquiry_id}/open")
def admin_open_sensitive(inquiry_id: int, db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    """민감 문의는 열 때마다 열람 기록(누가·언제)을 남긴다. 기록은 총괄만 본다."""
    i = _inq_or_404(db, st, inquiry_id)
    if i.sensitive:
        db.add(PreviewInquiryView(inquiry_id=i.id, user_id=st.user.id, user_name=f"{st.user.name} ({st.label()})"))
        db.commit()
    return {"text": i.question}


@router.get("/preview/admin/inquiries/{inquiry_id}/views")
def admin_views(inquiry_id: int, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    _inq_or_404(db, st, inquiry_id)
    rows = db.query(PreviewInquiryView).filter(PreviewInquiryView.inquiry_id == inquiry_id).order_by(
        PreviewInquiryView.viewed_at.desc()).all()
    return [{"who": r.user_name, "at": (r.viewed_at + timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")} for r in rows]


def _save_upload(f: UploadFile, root: str, sub: str, limit: int, exts=None) -> tuple:
    name = os.path.basename(f.filename or "file")
    ext = os.path.splitext(name)[1].lower()
    if exts and ext not in exts:
        raise HTTPException(status_code=400, detail=f"올릴 수 없는 파일 형식이에요({ext or '확장자 없음'}).")
    data = f.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="빈 파일이에요.")
    if len(data) > limit:
        raise HTTPException(status_code=400, detail=f"파일은 {limit // (1024 * 1024)}MB 이하만 올릴 수 있어요.")
    rel = os.path.join(sub, f"{datetime.utcnow():%Y%m%d}_{secrets.token_hex(8)}{ext}")
    os.makedirs(os.path.join(root, sub), exist_ok=True)
    with open(os.path.join(root, rel), "wb") as fp:
        fp.write(data)
    return rel.replace("\\", "/"), name, len(data)


def _notify_answer(inq_id: int) -> None:
    db = SessionLocal()
    try:
        i = db.get(Inquiry, inq_id)
        if not i:
            return
        s = i.school
        nfiles = db.query(func.count(PreviewInquiryFile.id)).filter(PreviewInquiryFile.inquiry_id == i.id).scalar()
        body = (f"{s.name}에 남긴 문의에 답변이 달렸습니다.\n\n[문의]\n{i.question[:300]}\n\n[답변]\n{i.answer}\n\n"
                + (f"보낸 자료 {nfiles}개는 로그인해서 받을 수 있어요(파일은 메일에 붙이지 않습니다).\n" if nfiles else "")
                + f"내 문의 보기: {_site()}/schools/{s.id}?tab=qa\n")
        ok = _send(i.contact_email, f"[{s.name}] 문의 답변이 도착했어요", body)
        i.delivery_status = DeliveryStatus.sent if ok else (
            DeliveryStatus.failed if mailer.system_config().is_ready() else DeliveryStatus.not_configured)
        db.commit()
    finally:
        db.close()


@router.post("/preview/admin/inquiries/{inquiry_id}/answer")
def admin_answer(inquiry_id: int, background: BackgroundTasks, answer: str = Form(...),
                 lib_ids: str = Form(""), links: str = Form(""), add_to_library: bool = Form(False),
                 library_category: str = Form("입학 안내"), files: List[UploadFile] = File(default=[]),
                 db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    """답변 등록·고치기. 자료 요청이면 자료실 자료·파일(10MB, 30일 보관)·링크 중 하나 이상이 있어야 보낸다."""
    i = _inq_or_404(db, st, inquiry_id)
    text = (answer or "").strip()
    if len(text) < 2:
        raise HTTPException(status_code=400, detail="답변을 적어 주세요.")
    libs = []
    for x in [y for y in lib_ids.split(",") if y.strip()]:
        lib = db.get(PreviewLibrary, int(x))
        if not lib or lib.school_id != st.school.id:
            raise HTTPException(status_code=400, detail="자료실 자료를 다시 골라 주세요.")
        libs.append(lib)
    link_list = [u for u in _lines(links) if re.match(r"^https?://", u)]
    if _lines(links) and len(link_list) != len(_lines(links)):
        raise HTTPException(status_code=400, detail="링크는 http:// 또는 https:// 로 시작해야 해요.")
    files = [f for f in (files or []) if f and f.filename]
    already = db.query(func.count(PreviewInquiryFile.id)).filter(PreviewInquiryFile.inquiry_id == i.id).scalar()
    if (i.qtype or "") == REQ and not (libs or link_list or files or already):
        raise HTTPException(status_code=400, detail="자료 요청에는 자료실 자료·파일·링크 중 하나 이상을 넣어야 보낼 수 있어요.")
    if add_to_library and library_category not in LIB_CATEGORIES:
        raise HTTPException(status_code=400, detail="자료실 분류를 골라 주세요.")
    for lib in libs:
        db.add(PreviewInquiryFile(inquiry_id=i.id, kind="lib", library_id=lib.id, title=lib.title))
    for u in link_list:
        db.add(PreviewInquiryFile(inquiry_id=i.id, kind="link", url=u[:500], title=u[:200]))
    for f in files:
        rel, name, size = _save_upload(f, PRIVATE_DIR, str(st.school.id), REQ_FILE_MAX)
        db.add(PreviewInquiryFile(inquiry_id=i.id, kind="file", file_path=rel, file_name=name, size=size,
                                  expires_at=datetime.utcnow() + timedelta(days=FILE_KEEP_DAYS)))
        if add_to_library:
            import shutil
            lib_rel = os.path.join("preview", str(st.school.id), os.path.basename(rel)).replace("\\", "/")
            os.makedirs(os.path.join(UPLOAD_DIR, "preview", str(st.school.id)), exist_ok=True)
            shutil.copyfile(os.path.join(PRIVATE_DIR, rel), os.path.join(UPLOAD_DIR, lib_rel))
            db.add(PreviewLibrary(school_id=st.school.id, title=os.path.splitext(name)[0][:120],
                                  category=library_category, file_path=lib_rel, file_name=name, size=size))
    first = i.answered_at is None
    i.answer = text
    i.status = InquiryStatus.answered
    if first:
        i.answered_at = datetime.utcnow()
    i.answered_by = st.user.id
    db.commit()
    background.add_task(_notify_answer, i.id)
    return _staff_inquiry_out(db, i, st)


class FaqIn(BaseModel):
    is_faq: bool
    pinned: bool = False


@router.put("/preview/admin/inquiries/{inquiry_id}/faq")
def admin_faq(inquiry_id: int, payload: FaqIn, db: Session = Depends(get_db), st: Staff = Depends(_st_faq)):
    i = _inq_or_404(db, st, inquiry_id)
    if payload.is_faq and not _faq_ok(i):
        raise HTTPException(status_code=400, detail="답변을 마친 일반 문의만 공개할 수 있어요(민감 문의·자료 요청은 안 돼요).")
    i.is_faq, i.faq_pinned = payload.is_faq, payload.is_faq and payload.pinned
    db.commit()
    return _staff_inquiry_out(db, i, st)


@router.delete("/preview/admin/inquiries/{inquiry_id}")
def admin_delete_inquiry(inquiry_id: int, db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    """장난 글 삭제. 보낸 파일·열람 기록도 함께 지운다."""
    i = _inq_or_404(db, st, inquiry_id)
    for f in db.query(PreviewInquiryFile).filter(PreviewInquiryFile.inquiry_id == i.id).all():
        if f.kind == "file" and f.file_path and not f.deleted_at:
            try:
                os.remove(os.path.join(PRIVATE_DIR, f.file_path))
            except OSError:
                pass
        db.delete(f)
    db.query(PreviewInquiryView).filter(PreviewInquiryView.inquiry_id == i.id).delete()
    db.delete(i)
    db.commit()
    return {"ok": True}


# ══════════════════════════════════════════════════════════════
#  선생님 — 학과 정보(학과 목록 원본은 우동직 학교 정보)
# ══════════════════════════════════════════════════════════════
def _admin_dept_out(db: Session, s: School, name: str, row: Optional[PreviewDept], st: Staff) -> dict:
    return {"name": name, "code": (row.code if row else "") or "", "one_line": (row.one_line if row else "") or "",
            "certs": _lines(row.certs) if row else [], "jobs": _lines(row.jobs) if row else [],
            "fields": _dept_fields(name, row), "fields_custom": bool(row and (row.fields or "").strip()),
            "defaults": dept_defaults.lookup(name),
            "can_edit": st.can_dept(name), "locked_reason": _dept_links(db, s, name)}


def _dept_links(db: Session, s: School, name: str) -> str:
    """삭제를 막는 연결(명세서 4-4: 문의·선배 이야기·설명회가 연결된 학과는 삭제 불가)."""
    why = []
    if db.query(Inquiry.id).filter(Inquiry.school_id == s.id, Inquiry.department == name).first():
        why.append("문의")
    if db.query(PreviewStory.id).filter(PreviewStory.school_id == s.id, PreviewStory.department == name).first():
        why.append("선배 이야기")
    evs = db.query(AdmissionEvent).filter(AdmissionEvent.school_id == s.id, AdmissionEvent.kind == "briefing").all()
    if any(name in _lines(e.exp_depts) for e in evs):
        why.append("설명회")
    return "·".join(why)


@router.get("/preview/admin/depts")
def admin_depts(db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    rows = _dept_rows(db, st.school)
    return {"depts": [_admin_dept_out(db, st.school, n, rows.get(n), st) for n in school_depts(st.school)],
            "field_options": dept_fields_mod.options(), "can_manage": st.is_admin}


class DeptIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)     # 이름 바꾸기(총괄만)
    code: str = Field("", max_length=12)
    one_line: str = Field("", max_length=200)
    certs: List[str] = []
    jobs: List[str] = []
    fields: List[str] = []


def _refresh_fields(s: School) -> None:
    s.dept_fields = dept_fields_mod.to_storage(s.departments or "")


def _rename_dept(db: Session, s: School, old: str, new: str) -> None:
    """학과 이름을 바꾸면 그 이름을 쓰는 곳을 모두 같이 바꾼다(학과 목록은 한 곳)."""
    s.departments = "\n".join(new if d == old else d for d in school_depts(s))
    _refresh_fields(s)
    for model in (PreviewDept,):
        db.query(model).filter(model.school_id == s.id, model.name == old).update(
            {model.name: new}, synchronize_session=False)
    for model in (PreviewStory, PreviewVideo, Inquiry, AdmissionDeptStat, AdmissionDeptRecord,
                  AdmissionDeptEmployment, AdmissionDeptSetting):
        db.query(model).filter(model.school_id == s.id, model.department == old).update(
            {model.department: new}, synchronize_session=False)
    db.query(User).filter(User.school_id == s.id, User.role == Role.teacher, User.department == old).update(
        {User.department: new}, synchronize_session=False)
    for e in db.query(AdmissionEvent).filter(AdmissionEvent.school_id == s.id).all():
        if old in _lines(e.exp_depts):
            e.exp_depts = _join(new if x == old else x for x in _lines(e.exp_depts))
    # 학과별 관심도(열람 기록)도 새 이름으로 이어 센다. 같은 날 같은 사람이 두 이름으로 열었으면 옛 줄은 둔다.
    for v in db.query(PreviewView).filter(PreviewView.school_id == s.id, PreviewView.ref == f"dept:{old}").all():
        clash = db.query(PreviewView.id).filter(PreviewView.school_id == s.id, PreviewView.day == v.day,
                                                PreviewView.visitor == v.visitor,
                                                PreviewView.ref == f"dept:{new}").first()
        if not clash:
            v.ref = f"dept:{new}"[:90]


@router.put("/preview/admin/depts/{name}")
def admin_save_dept(name: str, payload: DeptIn, db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    s = st.school
    if name not in school_depts(s):
        raise HTTPException(status_code=404, detail="학과를 찾을 수 없습니다.")
    if not st.can_dept(name):
        raise HTTPException(status_code=403, detail="담당 학과만 고칠 수 있어요.")
    new = (payload.name or name).strip()
    if new != name:
        if not st.is_admin:
            raise HTTPException(status_code=403, detail="학과 이름은 총괄 선생님만 바꿀 수 있어요.")
        if not new or new in school_depts(s):
            raise HTTPException(status_code=400, detail="이미 있는 학과 이름이에요.")
        _rename_dept(db, s, name, new)
        db.flush()
    row = db.query(PreviewDept).filter(PreviewDept.school_id == s.id, PreviewDept.name == new).first()
    if not row:
        row = PreviewDept(school_id=s.id, name=new)
        db.add(row)
    row.code = re.sub(r"[^A-Za-z0-9]", "", payload.code).upper()[:12]
    row.one_line = payload.one_line.strip()
    row.certs = _join(payload.certs)[:2000]
    row.jobs = _join(payload.jobs)[:2000]
    row.fields = ",".join(f for f in payload.fields if f in dept_fields_mod.FIELD_LABEL)
    db.commit()
    return _admin_dept_out(db, s, new, row, st)


class DeptAddIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)


@router.post("/preview/admin/depts")
def admin_add_dept(payload: DeptAddIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    s = st.school
    name = payload.name.strip()
    if name in school_depts(s):
        raise HTTPException(status_code=400, detail="이미 있는 학과예요.")
    s.departments = "\n".join(school_depts(s) + [name])
    _refresh_fields(s)
    db.commit()
    return {"ok": True, "depts": school_depts(s),
            "message": "학과를 추가했어요. 우동직 학교 정보의 개설 학과에도 같이 들어갔어요."}


class DeptOrderIn(BaseModel):
    names: List[str]


@router.put("/preview/admin/dept-order")
def admin_dept_order(payload: DeptOrderIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    s = st.school
    if sorted(payload.names) != sorted(school_depts(s)):
        raise HTTPException(status_code=400, detail="학과 목록이 바뀌었어요. 새로고침 후 다시 해 주세요.")
    s.departments = "\n".join(payload.names)
    db.commit()
    return {"ok": True, "depts": school_depts(s)}


@router.delete("/preview/admin/depts/{name}")
def admin_delete_dept(name: str, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    s = st.school
    if name not in school_depts(s):
        raise HTTPException(status_code=404, detail="학과를 찾을 수 없습니다.")
    why = _dept_links(db, s, name)
    if why:
        raise HTTPException(status_code=400, detail=f"{why}이(가) 연결된 학과라 지울 수 없어요.")
    s.departments = "\n".join(d for d in school_depts(s) if d != name)
    _refresh_fields(s)
    db.query(PreviewDept).filter(PreviewDept.school_id == s.id, PreviewDept.name == name).delete()
    db.query(PreviewVideo).filter(PreviewVideo.school_id == s.id, PreviewVideo.department == name).delete()
    db.commit()
    return {"ok": True, "depts": school_depts(s)}


# ══════════════════════════════════════════════════════════════
#  선생님 — 졸업생 진로(우동직 취업·진학 정보와 같은 행)
# ══════════════════════════════════════════════════════════════
class CareerRow(BaseModel):
    total: int = Field(0, ge=0, le=100000)
    employment: int = Field(0, ge=0, le=100000)
    four_year: int = Field(0, ge=0, le=100000)
    junior: int = Field(0, ge=0, le=100000)
    other_higher: int = Field(0, ge=0, le=100000)
    military: int = Field(0, ge=0, le=100000)
    other: int = Field(0, ge=0, le=100000)


def _row_out(r) -> Optional[dict]:
    if not r:
        return None
    mil = int(getattr(r, "military_count", 0) or 0)
    return {"total": r.total_graduates, "employment": r.employment_count, "four_year": r.four_year_count,
            "junior": r.junior_college_count, "other_higher": r.other_higher_count, "military": mil,
            "other": max(0, (r.other_count or 0) - mil), "published": bool(r.is_published)}


def _row_gap(r: CareerRow) -> int:
    return r.total - (r.employment + r.four_year + r.junior + r.other_higher + r.military + r.other)


@router.get("/preview/admin/career")
def admin_career(year: Optional[int] = None, db: Session = Depends(get_db), st: Staff = Depends(_st_career)):
    s = st.school
    years = sorted({y for (y,) in db.query(AdmissionStat.year).filter(AdmissionStat.school_id == s.id).all()}
                   | {y for (y,) in db.query(AdmissionDeptStat.year).filter(AdmissionDeptStat.school_id == s.id).all()},
                   reverse=True)
    y = year or (years[0] if years else _kst_today().year - (1 if _kst_today().month < 3 else 0))
    sch = db.query(AdmissionStat).filter(AdmissionStat.school_id == s.id, AdmissionStat.year == y).first()
    drows = {r.department: r for r in db.query(AdmissionDeptStat).filter(
        AdmissionDeptStat.school_id == s.id, AdmissionDeptStat.year == y).all()}
    vis = career_visibility(db, s)
    return {"year": y, "years": years, "school": _row_out(sch),
            "depts": [{"name": d, "row": _row_out(drows.get(d)), "can_edit": st.can_dept(d),
                       "visibility": vis["depts"].get(d)} for d in school_depts(s)],
            "can_school": st.is_admin, "visibility": vis["school"], "hold": vis["hold"],
            "small_count_threshold": vis["small_count_threshold"]}


def _career_note(db: Session, s: School) -> str:
    v = career_visibility(db, s)
    if v["hold"]:
        return "운영자가 진학정보를 보류 중이라 안 보여요"
    if not v["school"]["shown"]:
        return f"우동직 공개 범위가 「{v['school']['label']}」라 안 보여요"
    return ""


class CareerVisIn(BaseModel):
    department: str = ""      # 비면 학교 전체


@router.put("/preview/admin/career/visibility")
def admin_career_public(payload: CareerVisIn, db: Session = Depends(get_db), st: Staff = Depends(_st_career)):
    """미리보기 진로 화면의 「전체 공개로 바꾸기」. 우동직 「취업/진학 정보」 공개 범위와 같은 칸이라
    우동직 화면에도 그대로 적용된다. 공개 범위는 우동직과 같이 총괄(학교 계정)만 바꾼다."""
    from .models import AdmissionDeptSetting, AdmissionSetting
    if not st.is_admin:
        raise HTTPException(status_code=403, detail="공개 범위는 총괄 선생님(학교 계정)만 바꿀 수 있어요.")
    s = st.school
    dept = (payload.department or "").strip()
    if dept:
        if dept not in school_depts(s):
            raise HTTPException(status_code=400, detail="이 학교에 없는 학과입니다.")
        row = db.get(AdmissionDeptSetting, (s.id, dept))
        if row is None:
            row = AdmissionDeptSetting(school_id=s.id, department=dept, major_employers="")
            db.add(row)
    else:
        row = db.get(AdmissionSetting, s.id)
        if row is None:
            row = AdmissionSetting(school_id=s.id, school_type="", small_count_threshold=0)
            db.add(row)
    row.visibility = "PUBLIC"
    row.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True, **admin_career(None, db, st)}


class CareerSaveIn(BaseModel):
    school: Optional[CareerRow] = None
    depts: Dict[str, CareerRow] = {}


def _apply_row(obj, r: CareerRow) -> None:
    obj.total_graduates = r.total
    obj.employment_count = r.employment
    obj.four_year_count, obj.junior_college_count, obj.other_higher_count = r.four_year, r.junior, r.other_higher
    obj.military_count = r.military
    obj.other_count = r.other + r.military      # 우동직 '기타(군입대·미진학 등)' 칸은 군대를 포함한다
    obj.is_published = True


def _publish_if_unset(db: Session, s: School, school_row: bool, depts: List[str]) -> None:
    """미리보기에서 입력한 진로는 보이게 한다(대표 결정 2 A안). 공개 범위를 정한 적 없는(설정 행이 없는)
    학교·학과만 '전체 공개' 행을 만든다 — 우동직에서 이미 정한 공개 범위(비공개 포함)는 그대로 둔다."""
    from .models import AdmissionDeptSetting, AdmissionSetting
    if school_row and db.get(AdmissionSetting, s.id) is None:
        db.add(AdmissionSetting(school_id=s.id, visibility="PUBLIC", school_type="", small_count_threshold=0))
    for d in depts:
        if db.get(AdmissionDeptSetting, (s.id, d)) is None:
            db.add(AdmissionDeptSetting(school_id=s.id, department=d, visibility="PUBLIC", major_employers=""))


@router.put("/preview/admin/career/{year}")
def admin_save_career(year: int, payload: CareerSaveIn, db: Session = Depends(get_db),
                      st: Staff = Depends(_st_career)):
    """각 줄은 칸 합 = 총원일 때만 저장(몇 명 빠졌는지 알려 준다). 학과 합 ≠ 학교 총원은 경고만."""
    if not 2000 <= year <= 2100:
        raise HTTPException(status_code=400, detail="졸업 연도를 확인해 주세요.")
    s = st.school
    errors = []
    if payload.school is not None:
        if not st.is_admin:
            raise HTTPException(status_code=403, detail="학교 전체 숫자는 총괄 선생님만 고칠 수 있어요.")
        g = _row_gap(payload.school)
        if g:
            errors.append(f"학교 전체: {'%d명이 빠졌어요' % g if g > 0 else '%d명이 넘쳐요' % -g}")
    for name, r in payload.depts.items():
        if name not in school_depts(s):
            raise HTTPException(status_code=400, detail=f"이 학교에 없는 학과예요: {name}")
        if not st.can_dept(name):
            raise HTTPException(status_code=403, detail=f"{name}은(는) 담당 학과가 아니에요.")
        g = _row_gap(r)
        if g:
            errors.append(f"{name}: {'%d명이 빠졌어요' % g if g > 0 else '%d명이 넘쳐요' % -g}")
    if errors:
        raise HTTPException(status_code=400, detail="합계가 총원과 달라 저장하지 않았어요. " + " / ".join(errors))
    if payload.school is not None:
        row = db.query(AdmissionStat).filter(AdmissionStat.school_id == s.id, AdmissionStat.year == year).first()
        if payload.school.total == 0 and row:
            db.delete(row)
        elif payload.school.total > 0:
            if not row:
                row = AdmissionStat(school_id=s.id, year=year)
                db.add(row)
            _apply_row(row, payload.school)
    for name, r in payload.depts.items():
        row = db.query(AdmissionDeptStat).filter(AdmissionDeptStat.school_id == s.id,
                                                 AdmissionDeptStat.department == name,
                                                 AdmissionDeptStat.year == year).first()
        if r.total == 0:
            if row:
                db.delete(row)
            continue
        if not row:
            row = AdmissionDeptStat(school_id=s.id, department=name, year=year)
            db.add(row)
        _apply_row(row, r)
    _publish_if_unset(db, s, payload.school is not None and payload.school.total > 0,
                      [n for n, r in payload.depts.items() if r.total > 0])
    db.commit()
    warn = ""
    sch = db.query(AdmissionStat).filter(AdmissionStat.school_id == s.id, AdmissionStat.year == year).first()
    dsum = db.query(func.coalesce(func.sum(AdmissionDeptStat.total_graduates), 0)).filter(
        AdmissionDeptStat.school_id == s.id, AdmissionDeptStat.year == year).scalar() or 0
    if sch and dsum and dsum != sch.total_graduates:
        warn = f"학과 총원 합({dsum}명)이 학교 전체 총원({sch.total_graduates}명)과 달라요. 전과·전학이면 그대로 두어도 돼요."
    return {"ok": True, "warning": warn, **admin_career(year, db, st)}


# ══════════════════════════════════════════════════════════════
#  선생님 — 선배 이야기 관리 + 공용 아이디
# ══════════════════════════════════════════════════════════════
def _story_staff(s: PreviewStory) -> dict:
    return {**_story_mine(s), "fact_checked": bool(s.fact_checked), "report_count": s.report_count or 0}


@router.get("/preview/admin/stories")
def admin_stories(db: Session = Depends(get_db), st: Staff = Depends(_st_story)):
    acc = db.get(PreviewSeniorAccount, st.school.id)
    rows = db.query(PreviewStory).filter(PreviewStory.school_id == st.school.id).order_by(
        PreviewStory.created_at.desc()).all()
    return {"account": ({**_senior_info(db, acc)} if acc else None),
            "items": [_story_staff(r) for r in rows]}


class AccountIn(BaseModel):
    is_open: bool
    start: Optional[date] = None
    end: Optional[date] = None


def _new_pw() -> str:
    alpha = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alpha) for _ in range(4)) + "-" + "".join(secrets.choice(alpha) for _ in range(4))


@router.post("/preview/admin/senior-account/password")
def admin_senior_pw(db: Session = Depends(get_db), st: Staff = Depends(_st_story)):
    """공용 아이디 비밀번호를 새로 만든다(처음이면 아이디도). 옛 비밀번호로 로그인한 화면은 바로 끊긴다."""
    acc = db.get(PreviewSeniorAccount, st.school.id)
    pw = _new_pw()
    if not acc:
        acc = PreviewSeniorAccount(school_id=st.school.id, login_id=f"udj{st.school.id}-story",
                                   password_hash=hash_password(pw), is_open=False, pw_version=1)
        db.add(acc)
    else:
        acc.password_hash = hash_password(pw)
        acc.pw_version = (acc.pw_version or 1) + 1
    db.commit()
    return {"login_id": acc.login_id, "password": pw, "account": _senior_info(db, acc)}


@router.put("/preview/admin/senior-account")
def admin_senior_account(payload: AccountIn, db: Session = Depends(get_db), st: Staff = Depends(_st_story)):
    acc = db.get(PreviewSeniorAccount, st.school.id)
    if not acc:
        raise HTTPException(status_code=400, detail="먼저 비밀번호를 만들어 공용 아이디를 여세요.")
    if payload.is_open and not (payload.start and payload.end):
        raise HTTPException(status_code=400, detail="쓰기 시작일과 마감일을 정해 주세요.")
    if payload.start and payload.end and payload.end < payload.start:
        raise HTTPException(status_code=400, detail="마감일이 시작일보다 빨라요.")
    acc.is_open, acc.start_date, acc.end_date = payload.is_open, payload.start, payload.end
    db.commit()
    return _senior_info(db, acc)


class StoryStaffIn(BaseModel):
    action: str = Field(pattern="^(save|publish|revise|hide)$")
    fact_checked: bool = False
    note: Optional[str] = Field(None, max_length=1000)   # 보내지 않으면(None) 예전 의견을 그대로 둔다
    before: Optional[str] = Field(None, max_length=200)
    after: Optional[str] = Field(None, max_length=200)
    title: Optional[str] = Field(None, max_length=200)
    body: Optional[str] = Field(None, max_length=5000)


def _story_or_404(db: Session, st: Staff, story_id: int) -> PreviewStory:
    x = db.get(PreviewStory, story_id)
    if not x or x.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    return x


@router.put("/preview/admin/stories/{story_id}")
def admin_story(story_id: int, payload: StoryStaffIn, db: Session = Depends(get_db),
                st: Staff = Depends(_st_story)):
    x = _story_or_404(db, st, story_id)
    for k, attr in (("before", "before_text"), ("after", "after_text"), ("title", "title"), ("body", "body")):
        v = getattr(payload, k)
        if v is not None and v.strip():
            setattr(x, attr, v.strip())
    if payload.note is not None:
        x.teacher_note = payload.note.strip()
    if payload.action == "publish":
        if not payload.fact_checked:
            raise HTTPException(status_code=400, detail="공개하려면 내용이 사실인지 확인하고 「사실 확인함」에 체크해 주세요.")
        x.status, x.fact_checked = "pub", True
        x.published_at = x.published_at or datetime.utcnow()
        x.report_count = 0
    elif payload.action == "revise":
        if not x.teacher_note:
            raise HTTPException(status_code=400, detail="무엇을 고치면 좋을지 학생에게 남길 말을 적어 주세요.")
        x.status = "revise"
    elif payload.action == "hide":
        x.status = "hidden"
    db.commit()
    return _story_staff(x)


@router.post("/preview/admin/stories/{story_id}/reset-password")
def admin_story_pw(story_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_story)):
    x = _story_or_404(db, st, story_id)
    pw = "".join(secrets.choice("0123456789") for _ in range(4))
    x.pw_hash = hash_password(pw)
    db.commit()
    return {"password": pw, "name": x.author_name}


@router.delete("/preview/admin/stories/{story_id}")
def admin_story_delete(story_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_story)):
    x = _story_or_404(db, st, story_id)
    db.delete(x)
    db.commit()
    return {"ok": True}


# ══════════════════════════════════════════════════════════════
#  선생님 — 설명회 관리(= 우동직 학교일정등록의 학교 설명회)
# ══════════════════════════════════════════════════════════════
class SessionIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    date: date
    start: str = Field("", max_length=5)
    end: str = Field("", max_length=5)
    close: Optional[date] = None
    mode: str = Field("offline", pattern="^(offline|online)$")
    target: str = Field("", max_length=60)
    capacity: Optional[int] = Field(None, ge=1, le=5000)
    place: str = Field("", max_length=200)
    link: str = Field("", max_length=500)
    button_label: str = Field("", max_length=30)
    image: str = Field("", max_length=300)
    image_consent: bool = False
    description: str = Field("", max_length=3000)
    program: List[str] = []
    exp_depts: List[str] = []


def _apply_session(e: AdmissionEvent, p: SessionIn, s: School) -> None:
    if p.link and not re.match(r"^https?://", p.link):
        raise HTTPException(status_code=400, detail="링크는 http:// 또는 https:// 로 시작해야 해요.")
    if p.image and not p.image_consent:
        raise HTTPException(status_code=400, detail="이미지를 올리면 촬영·게시 동의를 확인해 체크해야 저장돼요.")
    if p.close and p.close > p.date:
        raise HTTPException(status_code=400, detail="신청 마감일은 설명회 날보다 늦을 수 없어요.")
    for t in (p.start, p.end):
        if t and not re.fullmatch(r"\d{2}:\d{2}", t):
            raise HTTPException(status_code=400, detail="시간은 14:00 처럼 적어 주세요.")
    depts = school_depts(s)
    e.kind, e.title = "briefing", p.title.strip()
    e.start_date, e.end_date = p.date, None
    e.start_time, e.end_time = p.start or None, p.end or None
    e.close_date, e.mode, e.target, e.capacity = p.close, p.mode, p.target.strip(), p.capacity
    e.location, e.registration_url, e.button_label = p.place.strip(), p.link.strip(), p.button_label.strip()
    e.image_url, e.image_consent = p.image, bool(p.image and p.image_consent)
    e.description = p.description.strip()
    e.program = _join(p.program)
    e.exp_depts = _join(d for d in p.exp_depts if d in depts)


def _session_staff(db: Session, e: AdmissionEvent) -> dict:
    out = _session_public(db, e)
    out.update({"applicants": db.query(func.count(PreviewSessionApp.id)).filter(
        PreviewSessionApp.event_id == e.id, PreviewSessionApp.cancelled_at.is_(None)).scalar(),
        "people": applied_people(db, e.id), "is_closed": bool(e.is_closed),
        "image_consent": bool(e.image_consent)})
    return out


def _app_emails(db: Session, event_id: int) -> List[str]:
    out = []
    for a in db.query(PreviewSessionApp).filter(PreviewSessionApp.event_id == event_id,
                                                PreviewSessionApp.cancelled_at.is_(None)).all():
        if a.user_id:
            u = db.get(User, a.user_id)
            if u:
                out.append(u.email)
        elif a.email:
            out.append(a.email)
    return out


@router.get("/preview/admin/sessions")
def admin_sessions(db: Session = Depends(get_db), st: Staff = Depends(_st_session)):
    evs = db.query(AdmissionEvent).filter(AdmissionEvent.school_id == st.school.id,
                                          AdmissionEvent.kind == "briefing").order_by(
        AdmissionEvent.start_date.desc()).all()
    return [_session_staff(db, e) for e in evs]


@router.post("/preview/admin/sessions")
def admin_add_session(payload: SessionIn, db: Session = Depends(get_db), st: Staff = Depends(_st_session)):
    e = AdmissionEvent(school_id=st.school.id, title=payload.title, start_date=payload.date)
    _apply_session(e, payload, st.school)
    db.add(e)
    db.commit()
    return _session_staff(db, e)


@router.put("/preview/admin/sessions/{event_id}")
def admin_edit_session(event_id: int, payload: SessionIn, background: BackgroundTasks,
                       db: Session = Depends(get_db), st: Staff = Depends(_st_session)):
    e = _event_or_404(db, event_id)
    if e.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="설명회를 찾을 수 없습니다.")
    before = (e.start_date, e.start_time, e.end_time, e.location, e.registration_url, e.mode)
    _apply_session(e, payload, st.school)
    db.commit()
    after = (e.start_date, e.start_time, e.end_time, e.location, e.registration_url, e.mode)
    if before != after:
        tos = _app_emails(db, e.id)
        if tos:
            background.add_task(_send_many, tos, f"[{st.school.name}] 설명회 안내가 바뀌었어요",
                                "신청하신 설명회의 일시·장소가 바뀌었습니다.\n\n" + _session_mail_text(e, st.school)
                                + f"\n자세히 보기: {_site()}/schools/{st.school.id}?tab=session")
    return _session_staff(db, e)


class CloseIn(BaseModel):
    closed: bool


@router.put("/preview/admin/sessions/{event_id}/closed")
def admin_close_session(event_id: int, payload: CloseIn, db: Session = Depends(get_db),
                        st: Staff = Depends(_st_session)):
    e = _event_or_404(db, event_id)
    if e.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="설명회를 찾을 수 없습니다.")
    e.is_closed = payload.closed
    db.commit()
    return _session_staff(db, e)


@router.delete("/preview/admin/sessions/{event_id}")
def admin_delete_session(event_id: int, background: BackgroundTasks, db: Session = Depends(get_db),
                         st: Staff = Depends(_st_session)):
    e = _event_or_404(db, event_id)
    if e.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="설명회를 찾을 수 없습니다.")
    tos = _app_emails(db, e.id)
    text = _session_mail_text(e, st.school)
    if tos and e.start_date >= date.today():
        background.add_task(_send_many, tos, f"[{st.school.name}] 설명회가 취소되었어요",
                            "신청하신 설명회가 학교 사정으로 취소되었습니다. 죄송합니다.\n\n" + text)
    db.query(PreviewSessionApp).filter(PreviewSessionApp.event_id == e.id).delete()
    db.delete(e)
    db.commit()
    return {"ok": True, "notified": len(tos)}


@router.get("/preview/admin/sessions/{event_id}/apps")
def admin_session_apps(event_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_session)):
    e = _event_or_404(db, event_id)
    if e.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="설명회를 찾을 수 없습니다.")
    rows = db.query(PreviewSessionApp).filter(PreviewSessionApp.event_id == e.id).order_by(
        PreviewSessionApp.created_at).all()
    return [_app_out(a, db, staff=True) for a in rows]


@router.get("/preview/admin/sessions/{event_id}/apps.csv")
def admin_session_csv(event_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_session)):
    rows = admin_session_apps(event_id, db, st)
    e = db.get(AdmissionEvent, event_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["번호", "이름", "구분", "학년", "인원", "관심 학과", "이메일", "연락처", "궁금한 점", "신청일", "상태", "신청 방법"])
    for n, a in enumerate(rows, 1):
        w.writerow([n, a["name"], a["who"], a["grade"], a["people"], a["interest_dept"], a["email"], a["phone"],
                    a["question"], a["date"], "취소" if a["cancelled"] else "신청", ("비회원" + ("(보호자 인증)" if a.get("guardian_verified") else "")) if a["guest"] else "계정"])
    data = "﻿" + buf.getvalue()     # 엑셀이 한글을 바로 읽게 BOM
    from urllib.parse import quote
    fname = quote(f"{e.title}_신청자.csv")
    return Response(content=data.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fname}"})


@router.post("/preview/admin/sessions/image")
def admin_session_image(consent: bool = Form(False), file: UploadFile = File(...),
                        st: Staff = Depends(_st_session)):
    """설명회 이미지(QR·포스터, 5MB). 학생 얼굴이 나오면 촬영·게시 동의 체크가 있어야 저장한다."""
    if not consent:
        raise HTTPException(status_code=400, detail="촬영·게시 동의를 확인하고 체크해 주세요.")
    ext = IMAGE_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=400, detail="PNG·JPG·WEBP·GIF 이미지만 올릴 수 있어요.")
    rel, _n, _s = _save_upload(file, UPLOAD_DIR, os.path.join("preview", str(st.school.id)), IMAGE_MAX)
    return {"url": f"/api/uploads/{rel}"}


# ══════════════════════════════════════════════════════════════
#  선생님 — 자료실·영상
# ══════════════════════════════════════════════════════════════
@router.get("/preview/admin/library")
def admin_library(db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    rows = db.query(PreviewLibrary).filter(PreviewLibrary.school_id == st.school.id).order_by(
        PreviewLibrary.created_at.desc()).all()
    subs = db.query(func.count(SchoolMaterialSubscription.id)).filter(
        SchoolMaterialSubscription.school_id == st.school.id).scalar()
    return {"items": [_lib_out(x) for x in rows], "categories": LIB_CATEGORIES, "subscribers": subs}


def _notify_new_lib(lib_id: int) -> None:
    db = SessionLocal()
    try:
        lib = db.get(PreviewLibrary, lib_id)
        if not lib:
            return
        s = db.get(School, lib.school_id)
        from .school_materials import unsubscribe_url
        for sub in db.query(SchoolMaterialSubscription).filter(SchoolMaterialSubscription.school_id == s.id).all():
            u = db.get(User, sub.user_id)
            if not u or not u.is_active:
                continue
            _send(u.email, f"[{s.name}] 자료실에 새 자료가 올라왔어요",
                  f"{s.name} 자료실에 「{lib.title}」({lib.category})이(가) 올라왔습니다.\n\n"
                  f"받으러 가기: {_site()}/schools/{s.id}?tab=lib\n\n"
                  f"이 알림을 그만 받으려면: {unsubscribe_url(u.id, s.id)}")
    finally:
        db.close()


@router.post("/preview/admin/library")
def admin_add_lib(background: BackgroundTasks, title: str = Form(...), category: str = Form(...),
                  description: str = Form(""), file: UploadFile = File(...),
                  db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    if category not in LIB_CATEGORIES:
        raise HTTPException(status_code=400, detail="분류를 골라 주세요.")
    if len(title.strip()) < 2:
        raise HTTPException(status_code=400, detail="자료 이름을 적어 주세요.")
    rel, name, size = _save_upload(file, UPLOAD_DIR, os.path.join("preview", str(st.school.id)), LIB_MAX, LIB_EXT)
    lib = PreviewLibrary(school_id=st.school.id, title=title.strip()[:120], category=category,
                         description=description.strip()[:300], file_path=rel, file_name=name, size=size)
    db.add(lib)
    db.commit()
    background.add_task(_notify_new_lib, lib.id)
    return _lib_out(lib)


@router.put("/preview/admin/library/{lib_id}")
def admin_edit_lib(lib_id: int, title: str = Form(...), category: str = Form(...), description: str = Form(""),
                   file: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                   st: Staff = Depends(_st_content)):
    lib = db.get(PreviewLibrary, lib_id)
    if not lib or lib.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="자료를 찾을 수 없습니다.")
    if category not in LIB_CATEGORIES:
        raise HTTPException(status_code=400, detail="분류를 골라 주세요.")
    lib.title, lib.category, lib.description = title.strip()[:120], category, description.strip()[:300]
    if file is not None and file.filename:
        rel, name, size = _save_upload(file, UPLOAD_DIR, os.path.join("preview", str(st.school.id)), LIB_MAX, LIB_EXT)
        try:
            os.remove(os.path.join(UPLOAD_DIR, lib.file_path))
        except OSError:
            pass
        lib.file_path, lib.file_name, lib.size = rel, name, size
    db.commit()
    return _lib_out(lib)


@router.delete("/preview/admin/library/{lib_id}")
def admin_delete_lib(lib_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    lib = db.get(PreviewLibrary, lib_id)
    if not lib or lib.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="자료를 찾을 수 없습니다.")
    try:
        os.remove(os.path.join(UPLOAD_DIR, lib.file_path))
    except OSError:
        pass
    db.query(PreviewInquiryFile).filter(PreviewInquiryFile.library_id == lib.id).update(
        {PreviewInquiryFile.library_id: None}, synchronize_session=False)
    db.delete(lib)
    db.commit()
    return {"ok": True}


class NoticeIn(BaseModel):
    title: str
    body: str = ""
    pinned: bool = False


def _notice_clean(data: NoticeIn) -> tuple:
    title, body = (data.title or "").strip(), (data.body or "").strip()
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="공지 제목을 적어 주세요.")
    if len(title) > NOTICE_TITLE_MAX:
        raise HTTPException(status_code=400, detail=f"제목은 {NOTICE_TITLE_MAX}자까지 적을 수 있어요.")
    if not body:
        raise HTTPException(status_code=400, detail="공지 내용을 적어 주세요.")
    if len(body) > NOTICE_BODY_MAX:
        raise HTTPException(status_code=400, detail=f"내용은 {NOTICE_BODY_MAX}자까지 적을 수 있어요.")
    return title, body, bool(data.pinned)


def _my_notice(db: Session, st: Staff, notice_id: int) -> PreviewNotice:
    x = db.get(PreviewNotice, notice_id)
    if not x or x.school_id != st.school.id:
        raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
    return x


@router.get("/preview/admin/notices")
def admin_notices(db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    return {"items": [_notice_out(x) for x in _notice_q(db, st.school.id).all()],
            "title_max": NOTICE_TITLE_MAX, "body_max": NOTICE_BODY_MAX}


@router.post("/preview/admin/notices")
def admin_add_notice(data: NoticeIn, db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    title, body, pinned = _notice_clean(data)
    x = PreviewNotice(school_id=st.school.id, title=title, body=body, is_pinned=pinned, author_id=st.user.id)
    db.add(x)
    db.commit()
    return _notice_out(x)


@router.put("/preview/admin/notices/{notice_id}")
def admin_edit_notice(notice_id: int, data: NoticeIn, db: Session = Depends(get_db),
                      st: Staff = Depends(_st_content)):
    x = _my_notice(db, st, notice_id)
    x.title, x.body, x.is_pinned = _notice_clean(data)
    db.commit()
    return _notice_out(x)


@router.delete("/preview/admin/notices/{notice_id}")
def admin_delete_notice(notice_id: int, db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    db.delete(_my_notice(db, st, notice_id))
    db.commit()
    return {"ok": True}


@router.get("/preview/admin/videos")
def admin_videos(db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    rows = db.query(PreviewVideo).filter(PreviewVideo.school_id == st.school.id).all()
    keys = [""] + school_depts(st.school)
    return {"slots": [{"department": k, "can_edit": (st.role != "dept") if k == "" else st.can_dept(k),
                       "items": [{"slot": v.slot, "title": v.title, "url": v.url, "consent": bool(v.consent),
                                  "video_id": _youtube_id(v.url)}
                                 for v in sorted(rows, key=lambda r: r.slot) if v.department == k]}
                      for k in keys]}


class VideoIn(BaseModel):
    department: str = ""
    slot: int = Field(ge=1, le=3)
    title: str = Field(min_length=2, max_length=120)
    url: str = Field(max_length=300)
    consent: bool = False


def _video_guard(st: Staff, dept: str) -> None:
    if dept and dept not in school_depts(st.school):
        raise HTTPException(status_code=400, detail="이 학교에 없는 학과예요.")
    ok = st.can_dept(dept) if dept else st.role != "dept"
    if not ok:
        raise HTTPException(status_code=403, detail="담당 칸만 고칠 수 있어요.")


@router.put("/preview/admin/videos")
def admin_save_video(payload: VideoIn, db: Session = Depends(get_db), st: Staff = Depends(_st_content)):
    _video_guard(st, payload.department)
    if not _youtube_id(payload.url):
        raise HTTPException(status_code=400, detail="유튜브 영상 주소를 넣어 주세요(youtu.be/… 또는 youtube.com/watch?v=…).")
    if not payload.consent:
        raise HTTPException(status_code=400, detail="영상에 나오는 학생의 촬영 동의를 확인하고 체크해 주세요.")
    v = db.query(PreviewVideo).filter(PreviewVideo.school_id == st.school.id,
                                      PreviewVideo.department == payload.department,
                                      PreviewVideo.slot == payload.slot).first()
    if not v:
        v = PreviewVideo(school_id=st.school.id, department=payload.department, slot=payload.slot)
        db.add(v)
    v.title, v.url, v.consent = payload.title.strip(), payload.url.strip(), True
    db.commit()
    return admin_videos(db, st)


@router.delete("/preview/admin/videos")
def admin_delete_video(department: str = "", slot: int = Query(..., ge=1, le=3), db: Session = Depends(get_db),
                       st: Staff = Depends(_st_content)):
    _video_guard(st, department)
    db.query(PreviewVideo).filter(PreviewVideo.school_id == st.school.id, PreviewVideo.department == department,
                                  PreviewVideo.slot == slot).delete()
    db.commit()
    return admin_videos(db, st)


# ══════════════════════════════════════════════════════════════
#  총괄 — 선생님 계정(초대 메일)
# ══════════════════════════════════════════════════════════════
def _acct_out(db: Session, u: User) -> dict:
    invited = db.query(PreviewInvite.id).filter(PreviewInvite.user_id == u.id, PreviewInvite.kind == "invite",
                                                PreviewInvite.used_at.is_(None)).first() is not None
    role = "admission" if (u.staff_role or "") == "admission" else "dept"
    return {"id": u.id, "name": u.name, "email": u.email, "role": role, "department": u.department or "",
            "label": role_label(role, u.department or ""),
            "status": "off" if not u.is_active else ("invited" if invited else "active"),
            "date": u.created_at.date().isoformat() if u.created_at else None}


@router.get("/preview/admin/accounts")
def admin_accounts(db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    rows = db.query(User).filter(User.school_id == st.school.id, User.role == Role.teacher).order_by(User.id).all()
    me = st.user
    return {"me": {"name": me.name, "email": me.email, "label": "총괄 선생님(학교 계정)"},
            "items": [_acct_out(db, u) for u in rows], "depts": school_depts(st.school)}


class AcctIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(max_length=120)
    role: str = Field(pattern="^(admission|dept)$")
    department: str = ""


def _check_role(st: Staff, role: str, dept: str) -> str:
    dept = (dept or "").strip()
    if role == "dept" and dept not in school_depts(st.school):
        raise HTTPException(status_code=400, detail="담당 학과를 골라 주세요.")
    return dept if role == "dept" else ""


def _mail_invite(to: str, name: str, school: str, link: str, kind: str) -> None:
    if kind == "invite":
        _send(to, f"[학교 미리보기] {school} 선생님 계정 초대",
              f"{name} 선생님, {school} 학교 미리보기 관리 계정에 초대되었습니다.\n\n"
              f"아래 링크에서 비밀번호를 직접 정해 주세요({INVITE_DAYS}일 안에, 한 번만 쓸 수 있어요).\n{link}\n\n"
              "비밀번호는 선생님만 알고, 총괄 선생님도 볼 수 없습니다.\n"
              "로그인은 우리동네 직업계고(우동직) 로그인 화면에서 이 이메일로 하시면 됩니다.")
    else:
        _send(to, f"[학교 미리보기] {school} 비밀번호 다시 정하기",
              f"{name} 선생님, 비밀번호를 다시 정하는 링크입니다({INVITE_DAYS}일 안에, 한 번만).\n{link}\n\n"
              "요청하지 않았다면 이 메일은 무시하셔도 됩니다.")


@router.post("/preview/admin/accounts")
def admin_invite(payload: AcctIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 st: Staff = Depends(admin_ctx)):
    email = payload.email.strip().lower()
    if not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=400, detail="학교 이메일을 정확히 적어 주세요.")
    dept = _check_role(st, payload.role, payload.department)
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=400, detail="이미 가입된 이메일이에요. 아래 '이미 가입한 선생님에게 권한 주기'에서 그 계정에 권한을 주세요.")
    check_account_limit(db, st.school)
    u = User(email=email, name=payload.name.strip(), role=Role.teacher, school_id=st.school.id,
             staff_role="admission" if payload.role == "admission" else "", department=dept,
             password_hash=hash_password(secrets.token_urlsafe(24)), is_active=True,
             must_change_password=False)
    db.add(u)
    db.commit()
    link = _make_invite(db, u, "invite")
    background.add_task(_mail_invite, u.email, u.name, st.school.name, link, "invite")
    out = {"ok": True, "item": _acct_out(db, u), "mail_ready": mailer.system_config().is_ready(),
           "message": f"{u.email}로 초대 메일을 보냈어요. 선생님이 링크에서 비밀번호를 정하면 쓸 수 있어요."}
    if _is_dev():
        out["dev_link"] = link    # 개발 서버에서만(메일 서버가 없을 때 확인용)
    return out


class AcctGrantIn(BaseModel):
    email: str = Field(max_length=120)
    role: str = Field(pattern="^(admission|dept)$")
    department: str = ""


@router.post("/preview/admin/accounts/grant")
def admin_grant_existing(payload: AcctGrantIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    """이미 가입한 계정에 이 학교 선생님 권한을 준다(2026-12-01, 학교 관리 '선생님 계정' 탭).
    예전엔 취업/진학 정보(프리미엄) 안에서만 할 수 있어 베이직 학교는 길이 없었다. 비밀번호는 그대로 쓴다.
    막는 것은 취업/진학 정보 쪽과 같다: 관리용·다른 학교 계정, 재학생 인증을 받은 학생, 플랜 계정 수."""
    from .models import SchoolVerification
    email = payload.email.strip().lower()
    if not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=400, detail="이메일을 정확히 적어 주세요.")
    dept = _check_role(st, payload.role, payload.department)
    u = db.query(User).filter(func.lower(User.email) == email).first()
    if not u:
        raise HTTPException(status_code=404, detail="가입하지 않은 이메일이에요. 위 '새 선생님 계정 만들기'로 초대하거나, 선생님께 먼저 회원가입을 부탁해 주세요.")
    if u.role == Role.teacher and u.school_id == st.school.id:
        raise HTTPException(status_code=409, detail="이미 우리 학교 선생님 계정이에요. 아래 목록에서 담당을 바꿔 주세요.")
    if u.role != Role.student or u.school_id not in (None, st.school.id):
        raise HTTPException(status_code=400, detail="다른 학교·관리용 계정으로 쓰이는 이메일이라 권한을 줄 수 없어요.")
    if db.query(SchoolVerification.id).filter(SchoolVerification.user_id == u.id,
                                              SchoolVerification.status == "approved").first():
        raise HTTPException(status_code=400, detail="재학생 인증을 받은 학생 계정이라 선생님 권한을 줄 수 없어요.")
    check_account_limit(db, st.school)
    u.role = Role.teacher
    u.school_id = st.school.id
    u.staff_role = "admission" if payload.role == "admission" else ""
    u.department = dept
    u.must_change_password = False
    db.commit()
    return {"ok": True, "item": _acct_out(db, u),
            "message": f"{u.name} 선생님 계정에 {role_label(payload.role, dept)} 권한을 주었어요. 쓰던 비밀번호로 로그인하면 돼요."}


class AcctEditIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    role: str = Field(pattern="^(admission|dept)$")
    department: str = ""


def _teacher_or_404(db: Session, st: Staff, uid: int) -> User:
    u = db.get(User, uid)
    if not u or u.school_id != st.school.id or u.role != Role.teacher:
        raise HTTPException(status_code=404, detail="선생님 계정을 찾을 수 없습니다.")
    return u


@router.put("/preview/admin/accounts/{uid}")
def admin_edit_acct(uid: int, payload: AcctEditIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    u = _teacher_or_404(db, st, uid)
    dept = _check_role(st, payload.role, payload.department)
    u.staff_role = "admission" if payload.role == "admission" else ""
    u.department = dept
    if payload.name and payload.name.strip():
        u.name = payload.name.strip()
    db.commit()
    return _acct_out(db, u)


@router.post("/preview/admin/accounts/{uid}/reset")
def admin_reset_acct(uid: int, background: BackgroundTasks, db: Session = Depends(get_db),
                     st: Staff = Depends(admin_ctx)):
    u = _teacher_or_404(db, st, uid)
    invited = _acct_out(db, u)["status"] == "invited"
    link = _make_invite(db, u, "invite" if invited else "reset")
    background.add_task(_mail_invite, u.email, u.name, st.school.name, link, "invite" if invited else "reset")
    out = {"ok": True, "message": f"{u.email}로 {'초대' if invited else '비밀번호 재설정'} 메일을 다시 보냈어요."}
    if _is_dev():
        out["dev_link"] = link
    return out


class ActiveIn(BaseModel):
    on: bool


@router.put("/preview/admin/accounts/{uid}/active")
def admin_active_acct(uid: int, payload: ActiveIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    u = _teacher_or_404(db, st, uid)
    if payload.on and not u.is_active:
        check_account_limit(db, st.school)
    u.is_active = payload.on
    db.commit()
    return _acct_out(db, u)


# ══════════════════════════════════════════════════════════════
#  운영자 — 학교 약칭(언론 보도 찾기). 기능은 학교 플랜이 정한다(12/1, 켜기·단독 판매 없앰).
# ══════════════════════════════════════════════════════════════
class OpIn(BaseModel):
    short_name: str = Field("", max_length=40)
    slug: Optional[str] = Field(None, max_length=40)


@router.get("/admin/schools/{school_id}/preview")
def op_get(school_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = _school_or_404(db, school_id)
    from .main import PLAN_META
    return {"short_name": s.short_name or "", "plan": PLAN_META[_plan_of(s)]["label"],
            "features": features(db, s), "slug": s.preview_slug or "", "short_base": short_base()}


@router.put("/admin/schools/{school_id}/preview")
def op_set(school_id: int, payload: OpIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = _school_or_404(db, school_id)
    s.short_name = payload.short_name.strip()
    if payload.slug is not None:
        slug = payload.slug.strip().lower()
        if slug:
            if not SLUG_RE.fullmatch(slug) or slug in SLUG_RESERVED:
                raise HTTPException(status_code=400, detail="전용 주소는 영문 소문자·숫자·하이픈 2~40자로 정해 주세요(하이픈으로 시작·끝 X).")
            dup = db.query(School.id).filter(func.lower(School.preview_slug) == slug, School.id != s.id).first()
            if dup:
                raise HTTPException(status_code=400, detail="다른 학교가 이미 쓰는 주소예요.")
        s.preview_slug = slug
    db.commit()
    return op_get(school_id, db, user)


# ══════════════════════════════════════════════════════════════
#  우리 학교 관심 현황 · 연말 성과 리포트 (명세서 1-2장, 2026-12-01 최종판)
#  숫자는 지어내지 않는다 — 우동직이 센 값만. 다른 학교와 비교하는 숫자는 없다. 개인 정보는 합계만.
# ══════════════════════════════════════════════════════════════
SAMPLE_MIN = 30          # 관심 행동 비율은 방문 30명부터
SEASON = (9, 10, 11)     # 원서 시즌
MONTHLY_MAIL_START = date(2027, 1, 1)
# 학교 미리보기를 2026-12-01 에 열었으니 첫 연말 리포트는 2027-12-01(하루치 숫자로 2026 리포트를 굳히지 않게).
REPORT_FIRST_YEAR = 2027   # 첫 메일은 2027-01-01(12월 한 달 치). 오픈 날 지난달 메일이 갑자기 가지 않게.


def _kst_range(d0: date, d1: date):
    """KST 날짜 [d0, d1] → UTC 로 저장된 시각 비교용 [t0, t1)."""
    return (datetime.combine(d0, datetime.min.time()) - timedelta(hours=9),
            datetime.combine(d1 + timedelta(days=1), datetime.min.time()) - timedelta(hours=9))


def _did(db: Session, s: School, d0: date, d1: date, f: Dict[str, bool]) -> dict:
    """① 학교가 한 일(플랜에 없는 항목은 빼고)."""
    t0, t1 = _kst_range(d0, d1)
    answered = db.query(Inquiry).filter(Inquiry.school_id == s.id, Inquiry.answered_at >= t0,
                                        Inquiry.answered_at < t1).all()
    avg = (round(sum(max(0.0, (i.answered_at - i.created_at).total_seconds() / 86400) for i in answered)
                 / len(answered), 1) if answered else None)
    out = {"answered": len(answered), "avg_first_answer_days": avg,
           "articles": db.query(func.count(Article.id)).filter(
               Article.school_id == s.id, Article.published_at >= d0, Article.published_at <= d1).scalar() or 0}
    if f.get("session"):
        out["sessions"] = db.query(func.count(AdmissionEvent.id)).filter(
            AdmissionEvent.school_id == s.id, AdmissionEvent.kind == "briefing",
            AdmissionEvent.start_date >= d0, AdmissionEvent.start_date <= d1).scalar() or 0
        out["session_apps"] = db.query(func.count(PreviewSessionApp.id)).filter(
            PreviewSessionApp.school_id == s.id, PreviewSessionApp.cancelled_at.is_(None),
            PreviewSessionApp.created_at >= t0, PreviewSessionApp.created_at < t1).scalar() or 0
    if f.get("content"):
        out["library"] = db.query(func.count(PreviewLibrary.id)).filter(PreviewLibrary.school_id == s.id).scalar() or 0
        out["downloads"] = int(db.query(func.coalesce(func.sum(PreviewLibrary.download_count), 0)).filter(
            PreviewLibrary.school_id == s.id).scalar() or 0)
        out["videos"] = db.query(func.count(PreviewVideo.id)).filter(PreviewVideo.school_id == s.id).scalar() or 0
    if f.get("story"):
        out["stories"] = db.query(func.count(PreviewStory.id)).filter(
            PreviewStory.school_id == s.id, PreviewStory.status == "pub",
            PreviewStory.published_at >= t0, PreviewStory.published_at < t1).scalar() or 0
    return out


def _readiness(db: Session, s: School, f: Dict[str, bool]) -> dict:
    """② 우리 학교 페이지 준비도(플랜에 있는 항목만)."""
    depts = school_depts(s)
    rows = _dept_rows(db, s)
    filled = [d for d in depts if rows.get(d) and (rows[d].one_line or "").strip()]
    vids = {(v.department or "") for v in db.query(PreviewVideo).filter(PreviewVideo.school_id == s.id).all()}
    items = [("photo", "학교 사진·기본 정보", bool(s.hero_image and s.phone and s.website)),
             ("dept", "학과 소개", bool(depts) and len(filled) == len(depts))]
    if f.get("career"):
        items.append(("career", "졸업 후 진로", career_public(db, s) is not None))
    if f.get("session"):
        items.append(("session", "설명회 일정", db.query(AdmissionEvent.id).filter(
            AdmissionEvent.school_id == s.id, AdmissionEvent.kind == "briefing",
            AdmissionEvent.start_date >= _kst_today()).first() is not None))
    if f.get("content"):
        items.append(("lib", "자료 1개 이상", db.query(PreviewLibrary.id).filter(
            PreviewLibrary.school_id == s.id).first() is not None))
        items.append(("video", "영상 모두(학교·학과마다 1편)", "" in vids and all(d in vids for d in depts)))
    if f.get("story"):
        items.append(("story", "선배 이야기 3편 이상", (db.query(func.count(PreviewStory.id)).filter(
            PreviewStory.school_id == s.id, PreviewStory.status == "pub").scalar() or 0) >= 3))
    done = sum(1 for *_, ok in items if ok)
    return {"pct": round(done * 100 / len(items)) if items else 0,
            "items": [{"key": k, "label": label, "done": ok} for k, label, ok in items]}


def _months(db: Session, s: School, year: int) -> List[Optional[int]]:
    """③ 월별 방문(12칸). 오픈 전 달·아직 안 온 달은 None(화면이 흐리게)."""
    first = db.query(func.min(PreviewEvent.day)).filter(PreviewEvent.school_id == s.id,
                                                       PreviewEvent.kind == "visit").scalar()
    today = _kst_today()
    rows = db.query(PreviewEvent.day).filter(PreviewEvent.school_id == s.id, PreviewEvent.kind == "visit",
                                             PreviewEvent.day >= date(year, 1, 1),
                                             PreviewEvent.day <= date(year, 12, 31)).all()
    cnt = [0] * 12
    for (d,) in rows:
        cnt[d.month - 1] += 1
    out: List[Optional[int]] = []
    for m in range(1, 13):
        start = date(year, m, 1)
        if start > today or first is None or (first.year, first.month) > (year, m):
            out.append(None)
        else:
            out.append(cnt[m - 1])
    return out


def _rank(db: Session, s: School) -> int:
    from .main import search_rank_hint
    return search_rank_hint(db, s)


def interest_stats(db: Session, s: School, year: int, f: Optional[Dict[str, bool]] = None) -> dict:
    """우리 학교 관심 현황(명세서 1-2장 ①~⑤). 해당 연도 1/1~12/31 누적."""
    f = f or features(db, s)
    d0, d1 = date(year, 1, 1), date(year, 12, 31)
    t0, t1 = _kst_range(d0, d1)
    ev = db.query(PreviewEvent.day, PreviewEvent.visitor, PreviewEvent.kind, PreviewEvent.source).filter(
        PreviewEvent.school_id == s.id, PreviewEvent.day >= d0, PreviewEvent.day <= d1).all()
    visits = {(d, v) for d, v, k, _ in ev if k == "visit"}
    out = {
        "year": year,
        "did": _did(db, s, d0, d1, f),
        "readiness": _readiness(db, s, f),
        "numbers": {
            "exposure": int(db.query(func.coalesce(func.sum(SchoolExposure.search_count), 0)).filter(
                SchoolExposure.school_id == s.id, SchoolExposure.shown_on >= d0,
                SchoolExposure.shown_on <= d1).scalar() or 0),
            "visits": len(visits),
            "link_visits": sum(1 for d, v, k, src in ev if k == "visit" and src == "link"),
            "favorites": db.query(func.count(Favorite.id)).filter(
                Favorite.school_id == s.id, Favorite.created_at >= t0, Favorite.created_at < t1).scalar() or 0,
            # 옛 「통계」 탭에 있던 두 숫자(대표 점검 3-2 — 통계는 운영 현황 하나로)
            "favorites_total": db.query(func.count(Favorite.id)).filter(Favorite.school_id == s.id).scalar() or 0,
            "rank": _rank(db, s),
            "inquiries": db.query(func.count(Inquiry.id)).filter(
                Inquiry.school_id == s.id, Inquiry.created_at >= t0, Inquiry.created_at < t1).scalar() or 0,
        },
        "months": _months(db, s, year),
        "season": list(SEASON),
    }
    if f.get("interest"):
        acted = {(d, v) for d, v, k, _ in ev if k in ("act", "test_done")} & visits
        n, m = len(visits), len(acted)
        out["interest"] = {"visitors": n, "acted": m, "min": SAMPLE_MIN,
                           "pct": round(m * 100 / n) if n >= SAMPLE_MIN else None}
    if f.get("report"):
        vw = db.query(PreviewView.ref, func.count(PreviewView.id)).filter(
            PreviewView.school_id == s.id, PreviewView.day >= d0, PreviewView.day <= d1).group_by(
            PreviewView.ref).all()
        depts = {r[5:]: n for r, n in vw if r.startswith("dept:")}
        out["depts"] = [{"name": d, "people": depts.get(d, 0)} for d in school_depts(s)]
        out["depts"].sort(key=lambda x: -x["people"])
        out["top"] = _top_content(db, s, [(r, n) for r, n in vw if not r.startswith("dept:")])
    return out


def _top_content(db: Session, s: School, rows) -> List[dict]:
    """많이 본 콘텐츠 5개(선배 이야기·영상·자료). 지워진 것은 뺀다."""
    out = []
    for ref, n in sorted(rows, key=lambda x: -x[1]):
        kind, _, key = ref.partition(":")
        title = None
        if kind == "story" and key.isdigit():
            x = db.get(PreviewStory, int(key))
            title = x.title if x and x.school_id == s.id and x.status == "pub" else None
            label = "선배 이야기"
        elif kind == "video" and key.isdigit():
            x = db.get(PreviewVideo, int(key))
            title = x.title if x and x.school_id == s.id else None
            label = "영상"
        elif kind == "lib" and key.isdigit():
            x = db.get(PreviewLibrary, int(key))
            title = x.title if x and x.school_id == s.id else None
            label = "자료"
        if title:
            out.append({"kind": label, "title": title, "people": n})
        if len(out) >= 5:
            break
    return out


def _report_year(today: date) -> int:
    """지금 볼 수 있는 가장 최근 연말 리포트의 해(12월 1일에 그해 리포트가 생긴다)."""
    return today.year if today >= date(today.year, 12, 1) else today.year - 1


def build_year_report(db: Session, s: School, year: int) -> dict:
    """연말 입학 홍보 성과 리포트(명세서 1-2장 ⑥). 사람 손 없이 사이트가 만든다."""
    f = features(db, s)
    st = interest_stats(db, s, year, {**f, "report": True, "interest": True})
    months = st["months"]
    in_s = [v for i, v in enumerate(months) if v is not None and (i + 1) in SEASON]
    out_s = [v for i, v in enumerate(months) if v is not None and (i + 1) not in SEASON]
    ratio = None
    if in_s and out_s and sum(out_s) > 0:
        ratio = round((sum(in_s) / len(in_s)) / (sum(out_s) / len(out_s)), 1)
    prev = db.query(PreviewReport).filter(PreviewReport.school_id == s.id, PreviewReport.kind == "year",
                                          PreviewReport.period == str(year - 1)).first()
    suggest = []
    tips = {"photo": "학교 사진·전화·홈페이지를 채우면 첫 화면이 완성돼요.",
            "dept": "학과마다 한 줄 소개를 넣으면 학과 상세를 더 많이 열어 봐요.",
            "career": "졸업 후 진로를 입력하면 중학생이 가장 궁금해하는 칸이 채워져요.",
            "session": "다가오는 설명회를 올려 두면 원서 시즌에 바로 신청을 받을 수 있어요.",
            "lib": "입학 안내 자료를 자료실에 올려 두세요.",
            "video": "학교·학과 영상 칸을 채우면 중학생이 학교 분위기를 미리 볼 수 있어요.",
            "story": "선배 이야기를 3편 이상 모아 보세요."}
    for it in st["readiness"]["items"]:
        if not it["done"] and it["key"] in tips:
            suggest.append(tips[it["key"]])
        if len(suggest) >= 3:
            break
    return {
        "school": s.name, "year": year, "generated_at": datetime.utcnow().isoformat(timespec="minutes"),
        "did": st["did"], "numbers": st["numbers"], "months": months, "season": list(SEASON),
        "season_ratio": ratio if ratio is not None and ratio >= 1.5 else None,
        "interest": st.get("interest"), "depts": (st.get("depts") or [])[:3], "top": st.get("top") or [],
        "readiness": st["readiness"]["pct"], "suggest": suggest,
        "prev": json.loads(prev.data) if prev and prev.data else None,
    }


def _save_report(db: Session, s: School, year: int) -> Optional[dict]:
    data = build_year_report(db, s, year)
    try:
        db.add(PreviewReport(school_id=s.id, kind="year", period=str(year),
                             data=json.dumps(data, ensure_ascii=False)))
        db.commit()
    except IntegrityError:
        db.rollback()
        row = db.query(PreviewReport).filter(PreviewReport.school_id == s.id, PreviewReport.kind == "year",
                                             PreviewReport.period == str(year)).first()
        return json.loads(row.data) if row and row.data else None
    return data


def _year_reports(db: Session, today: date) -> int:
    """매년 12월 1일부터 연말 리포트가 켜진 학교마다 그해 리포트를 한 번 만든다."""
    if today < date(today.year, 12, 1) or today.year < REPORT_FIRST_YEAR:
        return 0
    from .main import plans_with_perk
    plans = plans_with_perk(db, FEATURES["report"])
    have = {sid for (sid,) in db.query(PreviewReport.school_id).filter(
        PreviewReport.kind == "year", PreviewReport.period == str(today.year)).all()}
    n = 0
    for s in db.query(School).filter(*_plan_conds(plans)).all():
        if s.id not in have and _save_report(db, s, today.year):
            n += 1
    return n


def _month_numbers(db: Session, s: School, d0: date, d1: date) -> dict:
    f = features(db, s)
    t0, t1 = _kst_range(d0, d1)
    did = _did(db, s, d0, d1, f)
    new = {
        "visits": db.query(func.count(PreviewEvent.id)).filter(
            PreviewEvent.school_id == s.id, PreviewEvent.kind == "visit",
            PreviewEvent.day >= d0, PreviewEvent.day <= d1).scalar() or 0,
        "favorites": db.query(func.count(Favorite.id)).filter(
            Favorite.school_id == s.id, Favorite.created_at >= t0, Favorite.created_at < t1).scalar() or 0,
        "inquiries": db.query(func.count(Inquiry.id)).filter(
            Inquiry.school_id == s.id, Inquiry.created_at >= t0, Inquiry.created_at < t1).scalar() or 0,
    }
    # 지난달 '한 일'은 그달에 생긴 것만(누적 값인 자료·영상 수는 뺀다)
    did_month = {k: did.get(k) for k in ("answered", "articles", "sessions", "session_apps", "stories") if k in did}
    return {"did": did_month, "new": new, "avg": did.get("avg_first_answer_days")}


FEATURE_MAIL_NAME = {"career": "졸업 후 진로", "session": "학교설명회 신청", "content": "자료실·학교 영상·학과 찾기 테스트",
                     "faq": "자주 묻는 문의·3일 미답 재알림", "story": "선배 이야기", "interest": "관심 행동 통계",
                     "report": "학과별 관심도·연말 성과 리포트", "link": "학교 전용 주소·QR"}
EXPIRY_NOTICE_DAYS = (30, 7)


def _expiry_mails(db: Session, today: date) -> int:
    """플랜(베타 체험 포함) 만료 30일 전·7일 전 안내 메일 → 총괄 선생님(대표 점검 4-7, 2026-12-02).
    만료일이 바뀌면(연장) 새로 센다. 보낸 기록은 preview_reports(kind=exp30/exp7, period=만료일) — 일꾼 여럿이어도 한 번."""
    from .main import FREE_ALL_UNTIL, PLAN_META, plans_with_perk
    far, near = EXPIRY_NOTICE_DAYS
    # 모두 무료 기간(2027-12-31까지) 안에 끝나는 만료는 알릴 까닭이 없다 — 그 뒤에 끝나는 것만 안내한다.
    rows = db.query(School).filter(School.plan != Plan.free, School.plan_expires_at.isnot(None),
                                   School.plan_expires_at > FREE_ALL_UNTIL,
                                   School.plan_paused.isnot(True),
                                   School.plan_expires_at >= today,
                                   School.plan_expires_at <= today + timedelta(days=far)).all()
    n = 0
    for s in rows:
        left = (s.plan_expires_at - today).days
        step = near if left <= near else far
        tos = [u.email for u in db.query(User).filter(User.school_id == s.id, User.role == Role.school,
                                                      User.is_active.is_(True)).all() if u.email]
        if not tos and s.inquiry_notify_email:
            tos = [s.inquiry_notify_email]
        if not tos:
            continue
        try:   # 먼저 기록한 일꾼만 보낸다
            db.add(PreviewReport(school_id=s.id, kind=f"exp{step}", period=s.plan_expires_at.isoformat(),
                                 data=json.dumps({"left": left, "plan": s.plan.value}, ensure_ascii=False)))
            db.commit()
        except IntegrityError:
            db.rollback()
            continue
        f = features(db, s)
        hide = [FEATURE_MAIL_NAME[k] for k, on in f.items()
                if on and Plan.free not in (plans_with_perk(db, FEATURES[k]) or [])]
        label = PLAN_META[s.plan]["label"]
        what = f"{label} 플랜 베타 체험" if s.plan_is_free_trial else f"{label} 플랜"
        end = s.plan_expires_at
        body = (f"{s.name} 선생님, 안녕하세요.\n\n"
                f"우리동네 직업계고 {what} 기간이 {end.year}년 {end.month}월 {end.day}일에 끝나요"
                f"(오늘 기준 {left}일 남음).\n기간이 끝나면 다음 날부터 무료 플랜으로 바뀌어요.\n\n"
                "[무료 플랜이 되면]\n"
                "- 학교 정보와 학교·학과 문의하기는 그대로 보여요.\n"
                + (f"- 중학생 화면에서 숨겨지는 것: {', '.join(hide)}\n" if hide else "")
                + "- 지금까지 입력한 내용은 지우지 않아요. 다시 플랜을 이용하면 그대로 돌아와요.\n\n"
                "계속 이용하시려면 학교 관리 > 노출 플랜에서 신청해 주세요.\n"
                f"{_site()}/my-school?tab=plan\n")
        _send_many(tos, f"[우리동네 직업계고] {s.name} {what} 기간이 {left}일 남았어요", body)
        n += 1
    return n


def _monthly_mails(db: Session, today: date) -> int:
    """「이번 달 우리 학교」 메일: 매달 1일 총괄 선생님에게. 한 일도 새 관심도 0이면 보내지 않는다."""
    if today.day != 1 or today < MONTHLY_MAIL_START:
        return 0
    last = today - timedelta(days=1)
    d0 = last.replace(day=1)
    period = f"{d0.year}-{d0.month:02d}"
    sent_ids = {sid for (sid,) in db.query(PreviewReport.school_id).filter(
        PreviewReport.kind == "month", PreviewReport.period == period).all()}
    schools = db.query(School).join(User, User.school_id == School.id).filter(
        User.role == Role.school, User.is_active.is_(True), School.preview_report_mail.isnot(False)).distinct().all()
    n = 0
    for s in schools:
        if s.id in sent_ids:
            continue
        nums = _month_numbers(db, s, d0, last)
        if not any(v for v in nums["did"].values()) and not any(nums["new"].values()):
            continue
        try:   # 먼저 기록한 일꾼만 보낸다
            db.add(PreviewReport(school_id=s.id, kind="month", period=period,
                                 data=json.dumps(nums, ensure_ascii=False)))
            db.commit()
        except IntegrityError:
            db.rollback()
            continue
        tos = [u.email for u in db.query(User).filter(User.school_id == s.id, User.role == Role.school,
                                                      User.is_active.is_(True)).all() if u.email]
        names = {"answered": "답변한 문의", "articles": "실린 기사", "sessions": "연 설명회",
                 "session_apps": "설명회 신청", "stories": "공개한 선배 이야기"}
        did = [f"- {names[k]} {v}건" for k, v in nums["did"].items() if v]
        new = [f"- 우리 학교 방문 {nums['new']['visits']}명", f"- 즐겨찾기 {nums['new']['favorites']}명",
               f"- 받은 문의 {nums['new']['inquiries']}건"]
        body = (f"{s.name} 선생님, 안녕하세요.\n{d0.month}월 우리 학교 학교 미리보기 소식이에요.\n\n"
                f"[{d0.month}월에 한 일]\n" + ("\n".join(did) if did else "- 없음") + "\n\n"
                f"[{d0.month}월에 새로 생긴 관심]\n" + "\n".join(new) + "\n\n"
                f"자세한 숫자는 학교 관리 > 학교 미리보기 > 운영 현황에서 볼 수 있어요.\n"
                f"{_site()}/my-school?tab=preview\n\n"
                f"이 메일을 그만 받으려면 운영 현황 아래 「이번 달 우리 학교 메일 받기」를 꺼 주세요.")
        _send_many(tos, f"[우리동네 직업계고] {s.name} {d0.month}월 우리 학교 소식", body)
        n += 1
    return n


@router.get("/preview/admin/interest")
def admin_interest(year: Optional[int] = None, db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    """우리 학교 관심 현황(무료부터, 플랜에 없는 항목은 빠짐)."""
    y = year or _kst_today().year
    if y < 2026 or y > _kst_today().year:
        raise HTTPException(status_code=400, detail="볼 수 없는 연도예요.")
    return interest_stats(db, st.school, y)


@router.get("/preview/admin/report")
def admin_report(year: Optional[int] = None, db: Session = Depends(get_db), st: Staff = Depends(staff_ctx)):
    """연말 성과 리포트(프리미엄). 12월 1일에 만든 스냅숏을 그대로 돌려준다(없으면 지금 만든다)."""
    need(db, st.school, "report")
    today = _kst_today()
    latest = _report_year(today)
    if latest < REPORT_FIRST_YEAR:
        raise HTTPException(status_code=404, detail=f"첫 리포트는 {REPORT_FIRST_YEAR}년 12월 1일에 만들어져요. 그때까지는 운영 현황의 관심 현황을 봐 주세요.")
    y = year or latest
    if y > latest or y < REPORT_FIRST_YEAR:
        raise HTTPException(status_code=404, detail="아직 그해 리포트가 없어요. 리포트는 매년 12월 1일에 만들어져요.")
    row = db.query(PreviewReport).filter(PreviewReport.school_id == st.school.id, PreviewReport.kind == "year",
                                         PreviewReport.period == str(y)).first()
    data = json.loads(row.data) if row and row.data else _save_report(db, st.school, y)
    years = sorted({int(p) for (p,) in db.query(PreviewReport.period).filter(
        PreviewReport.school_id == st.school.id, PreviewReport.kind == "year").all()} | {y}, reverse=True)
    return {"report": data, "years": years}


class MailIn(BaseModel):
    on: bool


@router.put("/preview/admin/report-mail")
def admin_report_mail(payload: MailIn, db: Session = Depends(get_db), st: Staff = Depends(admin_ctx)):
    st.school.preview_report_mail = payload.on
    db.commit()
    return {"report_mail": payload.on}


# ══════════════════════════════════════════════════════════════
#  학교 전용 주소 · QR (명세서 1-3장, 프리미엄). /s/{슬러그} → 우리 학교만 보이는 화면.
#  짧은 도메인(udj.kr 등)이 생기면 PREVIEW_SHORT_BASE 에 넣고 그 도메인에서 /s/ 로 넘기면 된다.
# ══════════════════════════════════════════════════════════════
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])$")
SLUG_RESERVED = {"admin", "api", "s", "schools", "login", "signup", "search", "www", "help", "privacy", "terms"}


def short_base() -> str:
    return (os.getenv("PREVIEW_SHORT_BASE", "").strip().rstrip("/")) or f"{_site()}/s"


def _link_info(db: Session, s: School) -> dict:
    slug = s.preview_slug or ""
    y0 = date(_kst_today().year, 1, 1)
    visits = db.query(func.count(PreviewEvent.id)).filter(
        PreviewEvent.school_id == s.id, PreviewEvent.kind == "visit", PreviewEvent.source == "link",
        PreviewEvent.day >= y0).scalar() or 0
    return {"slug": slug, "url": f"{short_base()}/{slug}" if slug else "", "visits_year": visits}


@router.get("/preview/s/{slug}")
def resolve_slug(slug: str, db: Session = Depends(get_db)):
    """전용 주소 → 학교. 프리미엄(전용 주소 혜택)이 아니면 active=false → 화면이 일반 상세 주소로 옮긴다."""
    s = db.query(School).filter(func.lower(School.preview_slug) == slug.strip().lower(),
                                School.preview_slug != "").first()
    if not s:
        raise HTTPException(status_code=404, detail="없는 주소예요.")
    return {"school_id": s.id, "name": s.name, "active": features(db, s)["link"]}


# ══════════════════════════════════════════════════════════════
#  자동 작업(W10·W12): 3일 미답 재알림, 설명회 하루 전 안내, 30일 개인정보 삭제
#  gunicorn 일꾼이 여럿이어도 한 번만 보내도록 '보낸 시각' 칸을 먼저 채운 쪽만 보낸다.
# ══════════════════════════════════════════════════════════════
def _log(db: Session, job: str, detail: str) -> None:
    db.add(PreviewJobLog(job=job, detail=detail[:300]))
    db.commit()


VIEW_LOG_KEEP_DAYS = 730      # 민감 문의 열람 기록 2년(안전성 확보조치 기준 제8조: 민감정보 처리 시스템 2년 이상)
EVENT_KEEP_DAYS = 396         # 방문 통계 13개월


JOBS_LAST_RUN_KEY = "preview_jobs_last_run"


def run_jobs(now: Optional[datetime] = None) -> dict:
    now = now or datetime.utcnow()
    today = (now + timedelta(hours=9)).date()
    db = SessionLocal()
    done = {"overdue": 0, "reminders": 0, "apps_purged": 0, "files_purged": 0,
            "views_purged": 0, "visits_purged": 0, "reports": 0, "monthly_mails": 0, "expiry_mails": 0}
    try:
        # 1) 3일 넘게 답이 없는 문의 → 담당 선생님에게 다시(자주 묻는 문의와 함께 베이직부터, 명세서 1-1장).
        #    3~7일 된 것만 본다 — 플랜이 바뀌거나 처음 켤 때 오래된 미답 문의가 한꺼번에 가지 않게.
        from .main import plans_with_perk
        faq_plans = plans_with_perk(db, FEATURES["faq"])
        for i in db.query(Inquiry).join(School, Inquiry.school_id == School.id).filter(
                *_plan_conds(faq_plans),
                Inquiry.status == InquiryStatus.pending, Inquiry.reminded_at.is_(None),
                Inquiry.created_at <= now - timedelta(days=OVERDUE_DAYS),
                Inquiry.created_at > now - timedelta(days=OVERDUE_DAYS + 4)).all():
            claimed = db.query(Inquiry).filter(Inquiry.id == i.id, Inquiry.reminded_at.is_(None)).update(
                {Inquiry.reminded_at: now}, synchronize_session=False)
            db.commit()
            if not claimed:
                continue
            s = i.school
            _send_many(_staff_emails(db, s, i.department or ""), f"[학교 미리보기] {s.name} {OVERDUE_DAYS}일 넘게 답이 없는 문의",
                       f"{i.created_at.date()}에 들어온 {'%s ' % i.department if i.department else '학교 '}문의에 아직 답이 없습니다.\n\n"
                       f"답변하기: {_site()}/my-school?tab=preview&sub=inbox")
            done["overdue"] += 1
        # 2) 설명회 하루 전 안내(온라인이면 접속 링크 포함)
        tomorrow = today + timedelta(days=1)
        for e in db.query(AdmissionEvent).filter(AdmissionEvent.kind == "briefing", AdmissionEvent.start_date == tomorrow,
                                                 AdmissionEvent.reminded_at.is_(None),
                                                 AdmissionEvent.capacity.isnot(None)).all():
            claimed = db.query(AdmissionEvent).filter(AdmissionEvent.id == e.id, AdmissionEvent.reminded_at.is_(None)).update(
                {AdmissionEvent.reminded_at: now}, synchronize_session=False)
            db.commit()
            if not claimed:
                continue
            s = db.get(School, e.school_id)
            tos = _app_emails(db, e.id)
            if tos:
                _send_many(tos, f"[{s.name}] 내일 설명회가 있어요", "신청하신 설명회가 내일 열립니다.\n\n"
                           + _session_mail_text(e, s) + (f"\n접속 링크: {e.registration_url}\n" if e.mode == "online" and e.registration_url else ""))
            done["reminders"] += 1
        # 3) 설명회 신청자 이름·연락처: 설명회 날 + 30일 지나면 지운다(화면에 약속한 문구)
        cutoff = today - timedelta(days=APP_KEEP_DAYS)
        for a in db.query(PreviewSessionApp).join(AdmissionEvent, PreviewSessionApp.event_id == AdmissionEvent.id).filter(
                PreviewSessionApp.purged_at.is_(None),
                func.coalesce(AdmissionEvent.end_date, AdmissionEvent.start_date) < cutoff).all():
            a.guest_name = a.guardian_phone = a.email = a.question = ""
            a.guardian_verified_at = None
            a.user_id = None
            a.cancel_token = None
            a.purged_at = now
            done["apps_purged"] += 1
        db.commit()
        # 4) 자료 요청 파일: 30일 뒤 삭제
        for f in db.query(PreviewInquiryFile).filter(PreviewInquiryFile.kind == "file",
                                                     PreviewInquiryFile.deleted_at.is_(None),
                                                     PreviewInquiryFile.expires_at < now).all():
            try:
                os.remove(os.path.join(PRIVATE_DIR, f.file_path))
            except OSError:
                pass
            f.deleted_at = now
            f.file_path = ""
            done["files_purged"] += 1
        db.commit()
        # 5) 민감 문의 열람 기록 2년, 방문 통계 13개월 뒤 삭제(법률 검토 9 · 처리방침 4장)
        done["views_purged"] = db.query(PreviewInquiryView).filter(
            PreviewInquiryView.viewed_at < now - timedelta(days=VIEW_LOG_KEEP_DAYS)).delete(synchronize_session=False)
        done["visits_purged"] = db.query(PreviewEvent).filter(
            PreviewEvent.day < today - timedelta(days=EVENT_KEEP_DAYS)).delete(synchronize_session=False)
        done["visits_purged"] += db.query(PreviewView).filter(
            PreviewView.day < today - timedelta(days=EVENT_KEEP_DAYS)).delete(synchronize_session=False)
        db.commit()
        # 6) 연말 성과 리포트(12월 1일부터, 프리미엄) · 「이번 달 우리 학교」 메일(매달 1일)
        done["reports"] = _year_reports(db, today)
        done["monthly_mails"] = _monthly_mails(db, today)
        # 7) 플랜 만료 30일·7일 전 안내 메일
        done["expiry_mails"] = _expiry_mails(db, today)
        if any(done.values()):
            _log(db, "daily", ", ".join(f"{k}={v}" for k, v in done.items() if v))
        # 마지막으로 돈 시각(지운 게 없어도 도는지 운영자 화면에서 보이게)
        row = db.get(Setting, JOBS_LAST_RUN_KEY)
        if row is None:
            db.add(Setting(key=JOBS_LAST_RUN_KEY, value=now.isoformat()))
        else:
            row.value = now.isoformat()
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        return done
    finally:
        db.close()


_jobs_started = False


def start_jobs() -> None:
    """한 시간마다 자동 작업. 끄려면 PREVIEW_JOB_MINUTES=0 (시험 스크립트가 끈다)."""
    global _jobs_started
    minutes = float(os.getenv("PREVIEW_JOB_MINUTES", "60"))
    if _jobs_started or minutes <= 0:
        return
    _jobs_started = True

    def loop():
        time.sleep(120)
        while True:
            try:
                run_jobs()
            except Exception as e:   # 어떤 경우에도 루프가 죽지 않게
                print(f"[학교 미리보기 자동 작업] 오류: {e}", flush=True)
            time.sleep(minutes * 60)

    threading.Thread(target=loop, daemon=True).start()


JOB_ITEM_NAME = {"overdue": "3일 미답 재알림", "reminders": "설명회 하루 전 안내", "apps_purged": "설명회 신청자 정보 삭제(30일)",
                 "files_purged": "자료 요청 파일 삭제(30일)", "views_purged": "민감 문의 열람 기록 삭제(2년)",
                 "visits_purged": "방문 통계 삭제(13개월)", "reports": "연말 성과 리포트", "monthly_mails": "이번 달 우리 학교 메일",
                 "expiry_mails": "플랜 만료 안내 메일"}


@router.get("/admin/preview/job-logs")
def job_logs(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
             user: User = Depends(require_admin)):
    """학교 미리보기 자동 작업 기록(대표 점검 4-4). 한 일이 있을 때만 한 줄 남고, 마지막으로 돈 시각은 따로."""
    rows = db.query(PreviewJobLog).order_by(PreviewJobLog.created_at.desc()).limit(limit).all()
    items = []
    for r in rows:
        parts = []
        for kv in (r.detail or "").split(","):
            k, _, v = kv.strip().partition("=")
            if k and v and v != "0":
                parts.append({"key": k, "name": JOB_ITEM_NAME.get(k, k), "count": int(v) if v.isdigit() else v})
        items.append({"job": r.job, "detail": r.detail, "items": parts, "at": r.created_at.isoformat()})
    last = db.get(Setting, JOBS_LAST_RUN_KEY)
    return {"last_run": last.value if last else None, "every_minutes": float(os.getenv("PREVIEW_JOB_MINUTES", "60")),
            "keep": {"apps_days": APP_KEEP_DAYS, "views_days": VIEW_LOG_KEEP_DAYS, "visits_days": EVENT_KEEP_DAYS},
            "items": items}
