"""공공데이터: 학교 기본정보·학과는 UDJ(나이스 수집분)에서, 학사일정은 나이스에서 받는다.

· 학교 기본정보·학과: UDJ 가 이미 나이스 '학교기본정보'·'학교학과정보'를 모아 두었다.
  준비해는 UDJ partner API 로 받아 온다(같은 학교를 두 번 수집하지 않게).
· 학사일정: 나이스 '학사일정'(SchoolSchedule)을 이 서버가 직접 부른다. 키는 NEIS_API_KEY.
· 학교알리미 공시 정보: 학교알리미 공시 API 키(SCHOOLINFO_API_KEY)를 받기 전까지는 UDJ 에 있는
  학생 수·취업률·기숙사 값을 넣고, 나머지는 학교가 직접 채운다.
인증키는 서버 .env 에만 둔다(화면으로 나가지 않는다).
"""

import os
from datetime import date
from typing import List, Tuple

import requests

from . import udj

NEIS_URL = "https://open.neis.go.kr/hub/SchoolSchedule"
# 학사일정에서 빼는 항목(매주 반복되는 '토요휴업일' 같은 것)
SKIP_EVENTS = ("토요휴업일", "토요 휴업일")


def _env(k: str) -> str:
    return (os.getenv(k, "") or "").split("#", 1)[0].strip()


def school_year_range(today: date = None) -> Tuple[date, date]:
    """입학할 해 3월부터 3년 뒤 2월까지(예비 신입생의 3년)."""
    today = today or date.today()
    start_year = today.year + 1 if today.month >= 3 else today.year
    return date(start_year, 3, 1), date(start_year + 3, 2, 28)


def fetch_schedule(atpt: str, code: str) -> List[Tuple[date, str]]:
    """나이스 학사일정. 다음 학년도 일정이 아직 없으면 이번 학년도 것을 받는다."""
    key = _env("NEIS_API_KEY")
    if not (key and atpt and code):
        return []
    out = []
    today = date.today()
    for start in (date(today.year if today.month >= 3 else today.year - 1, 3, 1),
                  date(today.year + 1 if today.month >= 3 else today.year, 3, 1)):
        end = date(start.year + 1, 2, 28)
        try:
            res = requests.get(NEIS_URL, timeout=15, params={
                "KEY": key, "Type": "json", "pIndex": 1, "pSize": 1000,
                "ATPT_OFCDC_SC_CODE": atpt, "SD_SCHUL_CODE": code,
                "AA_FROM_YMD": start.strftime("%Y%m%d"), "AA_TO_YMD": end.strftime("%Y%m%d"),
            })
            rows = res.json().get("SchoolSchedule", [{}, {}])[1].get("row", [])
        except (requests.RequestException, ValueError, IndexError, AttributeError):
            rows = []
        for r in rows:
            name = (r.get("EVENT_NM") or "").strip()
            ymd = r.get("AA_YMD") or ""
            if not name or name in SKIP_EVENTS or len(ymd) != 8:
                continue
            out.append((date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:])), name[:120]))
    seen, uniq = set(), []
    for d, n in sorted(out):
        if (d, n) not in seen:
            seen.add((d, n))
            uniq.append((d, n))
    return uniq


def fetch_school(udj_school_id: int) -> dict:
    """등록·다시 불러오기 때 쓰는 공공데이터 묶음."""
    s = udj.school_public(udj_school_id)
    basic = {
        "kind": s.get("category") or "", "address": s.get("address") or "", "phone": s.get("phone") or "",
        "homepage": s.get("website") or "", "foundation": s.get("foundation") or "",
        "coed": {"coed": "남녀공학", "boys": "남학교", "girls": "여학교"}.get(s.get("coed") or "", s.get("coed") or ""),
        "region": s.get("region") or "",
    }
    disclosure = {
        "students": s.get("student_count") or "", "teachers": "",
        "job_rate": s.get("employment_rate") if s.get("employment_rate") is not None else "",
        "college_rate": "",
        "dormitory": {True: "있음", False: "없음"}.get(s.get("dormitory"), ""),
    }
    return {
        "name": s.get("name") or "", "basic": basic, "disclosure": disclosure,
        "majors": s.get("departments") or [],
        "codes": {"atpt": s.get("atpt_code") or "", "school": s.get("school_code") or ""},
        "schedule": [(d.isoformat(), n) for d, n in fetch_schedule(s.get("atpt_code"), s.get("school_code"))],
        "neis_ready": bool(_env("NEIS_API_KEY")),
        "schoolinfo_ready": bool(_env("SCHOOLINFO_API_KEY")),
    }
