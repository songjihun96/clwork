"""시간은 한국 시간(시간대 정보 없이)으로 저장한다. 서버 시계가 UTC 여도 날짜가 하루 밀리지 않게."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

_KST = ZoneInfo("Asia/Seoul")

REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남",
           "전북", "전남", "경북", "경남", "제주"]
TRACKS = {"mid": "중학교", "voc": "직업계고"}
LEVELS = {"mid": ["중학교"], "voc": ["특성화고", "마이스터고", "일반고(직업계열)"]}
PARTS = ["오전", "오후", "종일"]
POS_TAGS = ['학생 눈높이에 잘 맞춰요', '설명이 쉽고 명확해요', '참여를 잘 이끌어내요', '수업 분위기가 활기차요', '현장 경험이 풍부해요',
            '준비물·자료가 꼼꼼해요', '시간 약속을 잘 지켜요', '사전 소통이 친절해요', '진로·취업 연계가 좋아요', '다음에도 섭외하고 싶어요']
NEG_TAGS = ['그저 그래요', '조금 부족했어요', '학생들에게 조금 어려웠어요', '시간 배분이 아쉬웠어요', '사전 소통이 부족했어요',
            '자료 준비가 아쉬웠어요', '학생 집중을 잘 못 이끌었어요']
ART_ACT = ['강의', '실습', '조별 활동', '발표', '모의면접', '체험', '작품 만들기', '퀴즈·게임']
ART_REACT = [
    ['적극 참여', '학생들은 활동 내내 적극적으로 참여했다.'],
    ['질문이 많았어요', '강의 중 학생들의 질문이 이어졌다.'],
    ['처음엔 어색 → 점점 적극적', '처음에는 쑥스러워하던 학생들도 시간이 지나며 적극적으로 나섰다.'],
    ['서로 피드백', '학생들은 서로의 활동에 피드백을 주고받았다.'],
    ['집중도 높았어요', '학생들은 끝까지 높은 집중력을 보였다.'],
    ['웃음이 많았어요', '교실에는 웃음이 끊이지 않았다.'],
]
PROG_STATUS = ["접수", "검토중", "확정", "완료"]
SETTLE_ST = ["학교 입금 대기", "입금 완료", "강사 지급 완료"]
ASK_TYPES = ["개선사항", "건의사항", "문의사항", "오류 신고"]
CERT_STATUSES = ["screening", "returned", "reviewing", "ready", "certified", "held"]
YT_RE = re.compile(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/\S+$", re.I)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"\d{2,4}-?\d{3,4}-?\d{4}")


def now() -> datetime:
    return datetime.now(_KST).replace(tzinfo=None, microsecond=0)


def today() -> date:
    return now().date()


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)


def bad(msg: str, code: int = 400):
    raise HTTPException(code, msg)


def clean(s, n: int = 0) -> str:
    s = str(s or "").strip()
    return s[:n] if n else s


def parse_date(s, name: str = "날짜", required: bool = True) -> date | None:
    if not s:
        if required:
            bad(f"{name}를 골라주세요")
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        bad(f"{name} 형식이 올바르지 않아요")


def ds(d) -> str:
    return d.isoformat() if d else ""


def dts(d) -> str:
    return d.strftime("%Y-%m-%d") if d else ""


def email_norm(e: str) -> str:
    return (e or "").strip().lower()


def yt_ok(u: str) -> bool:
    return bool(YT_RE.match((u or "").strip()))


def career_years(y) -> int | None:
    try:
        y = int(y)
    except (TypeError, ValueError):
        return None
    if y < 1950 or y > today().year:
        return None
    return today().year - y
