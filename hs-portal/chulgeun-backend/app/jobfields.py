"""학생 업종·직무(2026-12-06, 둘 다 선택).

강사에게 '직업계고 3학년 · 현장실습 3주차 · 제조업'처럼 보여 주려고 학생이 넣는다(회사명은 보이지 않는다).
  업종 — 화면에서는 아래 목록 중 하나를 고른다(대표 결정 2026-12-06). API 약속은 '40자 이하 글'이라
         서버는 목록 밖 값도 받는다(화면 목록이 바뀌어도 저장이 막히지 않게). 칸 DB 이름 members.industry.
  직무 — 40자 이하 짧은 글. API 이름 job_role(예전 이름 job 도 받음), DB 칸 members.job_role.
  둘 다 강사에게 보낼 때는 board.mask_for_counselor 로 이름·학교·회사·연락처를 가린다.
40자 넘으면 기존 need_text 문구로 400.
"""

from .common import need_text

# 대표 결정(2026-12-06): 제조업·건설·IT·서비스·사무·유통·기타
INDUSTRIES = ["제조업", "건설", "IT", "서비스", "사무", "유통", "기타"]
INDUSTRY_MAX = 40
JOB_MAX = 40


def options() -> dict:
    return {"industries": list(INDUSTRIES), "industry_max": INDUSTRY_MAX, "job_max": JOB_MAX}


def _clean(raw, label: str, limit: int) -> str:
    if raw is None:
        return ""
    s = need_text(raw if isinstance(raw, str) else "", label, limit, required=False)
    return " ".join(s.split())


def clean_industry(raw) -> str:
    """'' 은 미입력. 40자 넘으면 400(need_text 문구)."""
    return _clean(raw, "업종", INDUSTRY_MAX)


def clean_job(raw) -> str:
    """'' 은 미입력. 40자 넘으면 400(need_text 문구)."""
    return _clean(raw, "직무", JOB_MAX)
