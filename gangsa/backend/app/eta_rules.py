"""교사에타·강사에타 규칙(2026-12-06 대표 결정: 숫자 기준은 상수로 고정).

- 전화번호·이메일 꼴은 거부한다(연락은 1:1 대화의 '내 정보 공개'로).
- 욕설 목록은 ●로 가려 저장한다.
"""
import re

from fastapi import HTTPException

REPORT_BLIND = 3          # 서로 다른 사람 3명이 신고하면 블라인드
HOT_LIKES = 5             # 공감 5개 이상이면 인기글
REGION_CHANGE_PER_DAY = 1  # 강사 주 활동 지역은 하루에 1번 바꿈
PAGE_SIZE = 20
ADMIN_PAGE_SIZE = 50
DM_PAGE = 100
ADMIN_DM_VIEW = 20        # 관리자는 신고된 대화의 최근 20개만 본다(대표 결정)

# 글자 수 (최소, 최대)
LEN = {
    "title": (2, 60),
    "body": (5, 2000),
    "nick": (2, 12),
    "comment": (2, 500),
    "dm_first": (2, 1000),
    "message": (1, 1000),
    "memo": (0, 300),
}
LEN_NAME = {"title": "제목", "body": "내용", "nick": "닉네임", "comment": "댓글", "dm_first": "메시지",
            "message": "메시지", "memo": "메모"}

BAD_WORDS = ['씨발', '시발', 'ㅅㅂ', 'ㅆㅂ', '병신', 'ㅂㅅ', '개새끼', '개새', '좆', '지랄', '미친놈', '미친년', '꺼져', '닥쳐']

_PHONE = [re.compile(r"01[016789][\s.-]?\d{3,4}[\s.-]?\d{4}"), re.compile(r"0\d{1,2}-\d{3,4}-\d{4}")]
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

# DB board 값(사용자 역할과 같음) ↔ API board 값
BOARD_API = {"teacher": "teach", "instructor": "inst"}
BOARD_NAME = {"teacher": "교사에타", "instructor": "강사에타"}
BOARD_WHO = {"teacher": "선생님", "instructor": "강사"}

CATS = {
    "teacher": [["free", "자유", "💬"], ["work", "진로·취업 업무", "🗂️"], ["hire", "강사 섭외 정보", "🎤"],
                ["qna", "질문", "🙋"]],
    "instructor": [["free", "자유", "💬"], ["tip", "수업노하우", "💡"], ["qna", "질문", "🙋"],
                   ["worry", "고민", "🫂"]],
}

RULES = (f"연락처(전화번호·이메일)와 학생 실명 같은 개인정보는 쓰지 말아주세요. "
         f"욕설·비하 표현은 자동으로 가려지고, 신고가 {REPORT_BLIND}건 쌓이면 블라인드돼요.")

# 신고 사유(화면 문구) → DB reason 코드. 화면 문구는 eta_reports.detail 에 그대로 둔다.
POST_WHY = {"욕설·비하": "abuse", "개인정보 노출": "privacy", "특정인 비방": "abuse", "광고·도배": "spam", "기타": "etc"}
DM_WHY = {"욕설·괴롭힘": "abuse", "부적절한 요구": "sexual", "광고·영업": "ad", "개인정보 요구": "privacy", "기타": "etc"}


def err(status: int, msg: str, code: str):
    raise HTTPException(status, f"{msg}|{code}")


def has_contact(s: str) -> bool:
    return any(p.search(s or "") for p in _PHONE) or bool(_EMAIL.search(s or ""))


def mask(s: str) -> tuple[str, bool]:
    hit = False
    for w in BAD_WORDS:
        if w in s:
            hit = True
            s = s.replace(w, "●" * len(w))
    return s, hit


def text(kind: str, value, check_contact: bool = True) -> tuple[str, bool]:
    """길이·연락처 검사 뒤 욕설을 가린 글과 가렸는지를 돌려준다."""
    s = str(value or "").strip()
    lo, hi = LEN[kind]
    if len(s) < lo or len(s) > hi:
        err(400, f"{LEN_NAME[kind]}은(는) {lo}~{hi}자로 적어주세요", "length")
    if check_contact and has_contact(s):
        err(400, "전화번호·이메일은 쓰지 말아주세요. 연락은 1:1 대화의 「내 정보 공개」를 이용하세요", "contact")
    return mask(s)
