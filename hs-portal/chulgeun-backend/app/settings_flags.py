"""출근해 2·3차 기능 스위치와 설정 값(2026-12-06, T-20261206-75e91c).

값을 정하는 순서(앞이 이김):
  1. 환경변수(서버에서 강제로 켜고 끔)          예: FEATURE_LABOR=1
  2. DB settings 표의 줄(운영자가 바꾸는 값)     key='features' {"labor": true, ...}
  3. 이 파일의 기본값

기본값: 인생플랜(life_plan)만 켬(근거는 DEFAULT_FEATURES 위 주석),나머지 새 기능은 꺼져 있고(메뉴 숨김), 알림은 메일+문자,
인증마크는 board.py 의 30/60/100·같은 학생 3회와 같다. 부정 방지 기준은 0/False 라 판정에 쓰이지 않는다.

settings 표 구조는 바꾸지 않는다(common.get_setting/set_setting 으로 읽고 쓴다).
"""

import os
from typing import Optional

from sqlalchemy.orm import Session

from .common import get_setting

# ── 기능 스위치 ─────────────────────────────────────────────
# settings 'features' JSON 안의 키(db_agreement) → 환경변수 이름
FEATURE_ENV = {
    "life_plan": "FEATURE_LIFEPLAN",          # 인생플랜·학교 일정(학생 달력)
    "labor": "FEATURE_LABOR",                 # 노동법 궁금해요(노무사 검수 전 끔)
    "videos": "FEATURE_VIDEO",                # 출근해 영상(시청해 주소 정해질 때까지 끔)
    "quote_admin": "FEATURE_QUOTE_ADMIN",     # 출근길 한마디 선생님 관리
    "cover_letter": "FEATURE_COVER_LETTER",   # 이직용 자기소개서
    "teacher_stats": "FEATURE_TEACHER_STATS", # 선생님 노동법·영상 통계
    "notify_push": "PUSH_ENABLED",            # 웹 푸시(VAPID 키도 있어야 실제로 나감)
    "notify_kakao": "KAKAO_ENABLED",          # 카카오 알림(창구 코드만)
}

# 결정 근거(2026-12-06): contract data_types·db_agreement 의 '기본 모두 false' 와 달리 인생플랜만 기본 켬.
#  - 작업 패킷 s1 deliverable 이 'FEATURE_LIFEPLAN=켬' 으로 정함(나머지는 끔).
#  - 회의 결정에서 끄고 숨기라고 한 것은 노동법(노무사 검수 전)·영상(시청해 주소 미정)·이직용 자소서뿐이고,
#    인생플랜은 외부 검수·대표 확인이 필요한 항목이 아님(학교 일정 입력 주체만 '가정').
#  - s2 시험(tests/test_phase2_me_push.py: features.plan is True)도 이 기본값에 맞춰져 있음.
# 운영 배포 전에 계약대로 끄고 싶으면 코드 수정 없이 FEATURE_LIFEPLAN=0 또는 settings 'features' {"life_plan": false}.
# 계약 문서와 어긋남은 통합 담당에게 질문으로 올림(계약을 '인생플랜만 기본 true' 로 고칠지 확인).
DEFAULT_FEATURES = {k: False for k in FEATURE_ENV}
DEFAULT_FEATURES["life_plan"] = True

# 화면·API(/api/me features)에 내리는 이름 → settings 키 (contract feature_key)
API_FEATURES = {
    "plan": "life_plan",
    "labor": "labor",
    "videos": "videos",
    "quote_manage": "quote_admin",
    "resume": "cover_letter",
}

_TRUE = {"1", "true", "on", "yes", "y"}
_FALSE = {"0", "false", "off", "no", "n"}


def _env_bool(name: str) -> Optional[bool]:
    """환경변수가 있으면 True/False, 없거나 빈 글·알 수 없는 값이면 None(다음 순서로 넘어감)."""
    v = (os.getenv(name) or "").strip().lower()
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    return None


def features(db: Optional[Session] = None) -> dict:
    """모든 스위치 {settings 키: bool}. db 를 안 주면 환경변수·기본값만 본다."""
    out = dict(DEFAULT_FEATURES)
    if db is not None:
        saved = get_setting(db, "features", {}) or {}
        if isinstance(saved, dict):
            for k in out:
                if k in saved:
                    out[k] = bool(saved[k])
    for k, env in FEATURE_ENV.items():
        e = _env_bool(env)
        if e is not None:
            out[k] = e
    return out


def is_on(db: Optional[Session], key: str) -> bool:
    """key 는 settings 키(life_plan …) 또는 API 이름(plan …) 둘 다 받는다. 모르는 키는 False."""
    key = API_FEATURES.get(key, key)
    return bool(features(db).get(key, False))


def api_features(db: Optional[Session] = None) -> dict:
    """/api/me 응답용 {plan, labor, videos, quote_manage, resume}."""
    f = features(db)
    return {api: bool(f[k]) for api, k in API_FEATURES.items()}


# ── 영상 ──────────────────────────────────────────────────
# url 이 빈 글이면 '아직 준비 중'(버튼 비활성). 시청해 주소가 정해지면 settings 'videos' 로 넣는다.
DEFAULT_VIDEOS = [
    {"key": "newcomer", "title": "사랑받는 신입사원이 되는 방법", "url": ""},
    {"key": "cyber_univ", "title": "사이버대학 활용 방법", "url": ""},
    {"key": "work_then_study", "title": "선취업 후 학습", "url": ""},
]


def videos(db: Optional[Session] = None) -> list:
    if db is not None:
        v = get_setting(db, "videos", None)
        if isinstance(v, list) and v:
            return v
    return [dict(x) for x in DEFAULT_VIDEOS]


# ── 노동법 통계 ───────────────────────────────────────────
# 학교 단위 통계에서 이 수보다 작은 주제는 가린다(가정값, 대표 확정 전).
DEFAULT_LABOR_STATS_MIN = 3


def labor_stats_min(db: Optional[Session] = None) -> int:
    v = get_setting(db, "labor_stats_min", DEFAULT_LABOR_STATS_MIN) if db is not None else DEFAULT_LABOR_STATS_MIN
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return DEFAULT_LABOR_STATS_MIN


# ── 인증마크(강사 배지) 기준과 부정 방지 ─────────────────────
# 기본값은 board.py 의 지금 값과 같다: BADGES 30/60/100, SAME_STUDENT_CAP=3.
# 부정 방지 값은 0/False 면 판정에 쓰지 않는다(지금 결과 그대로).
DEFAULT_BADGE_RULES = {
    "thresholds": [30, 60, 100],   # 반딧불·가로등·등대에 필요한 채택 수
    "same_student_cap": 3,         # 같은 학생에게서 받은 채택은 이 수까지만 센다
    "min_students": 0,             # 서로 다른 학생 수 최소(0=안 씀)
    "min_schools": 0,              # 서로 다른 학교 수 최소(0=안 씀)
    "min_adopt_rate": 0,           # 채택률 최소(0~1, 0=안 씀)
    "revoke_on_report": False,     # 신고가 쌓이면 회수할지
    "revoke_report_count": 0,      # 회수하는 신고 건수(revoke_on_report=True 이고 1 이상일 때만 씀)
}


def badge_rules(db: Optional[Session] = None) -> dict:
    r = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_BADGE_RULES.items()}
    if db is not None:
        saved = get_setting(db, "badge_rules", {}) or {}
        if isinstance(saved, dict):
            r.update({k: v for k, v in saved.items() if k in r})
    return r


# ── 금요일 체크 알림 통로 ──────────────────────────────────
# notify_logs.channel 은 String(6) 이라 새 값은 'push'·'kakao' 만 쓴다('webpush' 금지).
CHANNELS = ("email", "sms", "push", "kakao")
DEFAULT_FRIDAY_CHANNELS = ["email", "sms"]


def friday_channels(db: Optional[Session] = None) -> list:
    """금요일 안내를 보낼 통로. push·kakao 는 스위치(notify_push/notify_kakao)가 꺼져 있으면 빠진다."""
    ch = list(DEFAULT_FRIDAY_CHANNELS)
    if db is not None:
        v = get_setting(db, "friday_channels", None)
        if isinstance(v, list):
            ch = [c for c in v if c in CHANNELS]
    f = features(db)
    if not f["notify_push"]:
        ch = [c for c in ch if c != "push"]
    if not f["notify_kakao"]:
        ch = [c for c in ch if c != "kakao"]
    return ch
