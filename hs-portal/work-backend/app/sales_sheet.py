"""학교 계약 매출 — Google 시트 '특성화고신문, 우리동네소프트 매출표'에서 읽는다 (2026-11-26).

**왜 시트인가.** 학교 계약은 특성화고신문이 영업해서 맺고, 무통장·계좌이체로 들어온다.
계약 금액·할인·무상 여부를 두 회사가 이 시트에 같이 적고 있어서, 정산도 이 시트를
기준으로 한다(사용자 결정). 사이트 DB 의 학교 결제 기록(UDJ 학교 플랜, 기록해 학교 좌석,
준비해 이용권 신청)은 같은 돈을 두 번 세지 않도록 정산에서 뺀다. 개인 카드결제처럼
시트에 없는 것은 예전처럼 DB 에서 읽는다(settlement.SOURCES).

**읽는 법.** 시트는 '링크가 있는 사람 보기'로 열려 있어 CSV 내보내기 주소를 인증 없이
읽는다. 칸 위치는 머리글 이름으로 찾는다(칸이 끼어들어도 안 깨지게):
  - '학교명' 이 있는 줄이 머리글, 그 아래 줄이 '우동직·준비해·기록해' 작은 머리글
  - 학교명 / 입금일 / 무료/유료 / 계약금액 / 우동직·준비해·기록해(서비스별 금액, 선택)

**몇 월 매출인가.** '입금일' 그 날(한국 날짜)의 달이다. 입금일이 비어 있으면 아직 안 들어온
돈이라 매출에 넣지 않고 알림만 띄운다. 무료 줄·계약금액 0원 줄은 건너뛴다.

**사이트.** 우동직·준비해·기록해 칸에 서비스별 금액을 적고 그 합이 계약금액과 같으면 사이트별로
나눠 적는다. 안 적었거나 합이 다르면 '학교 계약' 한 줄로 둔다.
"""

from __future__ import annotations

import csv
import io
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

DEFAULT_SHEET_ID = "1qJGYWRLuGYT7gI-Mu2qY_VqMC6FVNSUcUp6KFKB04-0"
SHEET_LABEL = "매출표 시트"
CACHE_SECONDS = 120

# 작은 머리글 → 사이트 이름(정산·매출 통계의 사이트 칸)
SERVICE_SITES = {"우동직": "우리동네 직업계고", "우리동네직업계고": "우리동네 직업계고",
                 "준비해": "준비해", "기록해": "기록해"}
UNSPLIT_SITE = "학교 계약"

_cache: dict = {"at": 0.0, "url": "", "text": None}


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name, "") or default).split("#", 1)[0].strip()


def sheet_url() -> str:
    """비우면 기본 시트. 'off' 면 시트를 읽지 않는다(시험용)."""
    sid = _env("SALES_SHEET_ID", DEFAULT_SHEET_ID)
    if sid.lower() == "off":
        return ""
    if sid.startswith("http") or sid.startswith("file:"):
        return sid
    gid = _env("SALES_SHEET_GID", "0")
    return f"https://docs.google.com/spreadsheets/d/{sid}/export?format=csv&gid={gid}"


def _fetch(url: str) -> str:
    now = time.time()
    if _cache["text"] is not None and _cache["url"] == url and now - _cache["at"] < CACHE_SECONDS:
        return _cache["text"]
    req = urllib.request.Request(url, headers={"User-Agent": "work-backend"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type", "") if hasattr(r, "headers") else ""
    text = raw.decode("utf-8-sig")
    if "text/html" in ctype or text.lstrip().lower().startswith(("<!doctype", "<html")):
        # 공유가 꺼지면 로그인 화면(HTML)이 온다. 빈 매출로 착각하면 안 된다.
        raise PermissionError("시트를 읽을 수 없습니다(공유 설정 확인)")
    _cache.update(at=now, url=url, text=text)
    return text


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _money(s: str) -> int:
    digits = re.sub(r"[^\d\-]", "", s or "")
    try:
        return int(digits) if digits not in ("", "-") else 0
    except ValueError:
        return 0


def parse_day(s: str) -> Optional[date]:
    """'2026-12-05' '2026.12.5' '2026. 12. 5' '2026/12/05' '20261205'. 못 읽으면 ValueError, 비면 None."""
    s = (s or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*[.일]?", s)
    if not m:
        m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if not m:
        raise ValueError(s)
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def parse(text: str) -> Tuple[List[dict], List[str], List[str]]:
    """(계약 줄들, 경고들, 알림들). 경고는 고쳐야 하는 것(마감을 막는다), 알림은 참고."""
    rows = list(csv.reader(io.StringIO(text)))
    head = next((i for i, r in enumerate(rows) if any(_norm(c) == "학교명" for c in r)), None)
    if head is None:
        return [], [f"{SHEET_LABEL}: '학교명' 머리글을 찾지 못했습니다"], []
    h = [_norm(c) for c in rows[head]]
    sub = [_norm(c) for c in rows[head + 1]] if head + 1 < len(rows) else []

    def col(*names) -> Optional[int]:
        for i, c in enumerate(h):
            if any(c.startswith(n) for n in names):
                return i
        return None

    c_school, c_day, c_free, c_amount = col("학교명"), col("입금일"), col("무료/유료", "무료"), col("계약금액")
    missing = [n for n, c in (("입금일", c_day), ("계약금액", c_amount)) if c is None]
    if missing:
        return [], [f"{SHEET_LABEL}: '{'·'.join(missing)}' 칸을 찾지 못했습니다"], []
    services = [(i, SERVICE_SITES[c]) for i, c in enumerate(sub) if c in SERVICE_SITES]

    out, warnings, notes, waiting = [], [], [], []
    for n, r in enumerate(rows[head + 2:], start=head + 3):      # n = 시트의 행 번호
        cell = lambda i: r[i].strip() if i is not None and i < len(r) else ""  # noqa: E731
        school = cell(c_school)
        amount = _money(cell(c_amount))
        if not school or amount <= 0 or _norm(cell(c_free)) == "무료":
            continue
        try:
            day = parse_day(cell(c_day))
        except ValueError:
            warnings.append(f"{SHEET_LABEL} {n}행 {school}: 입금일 '{cell(c_day)}' 을(를) 날짜로 읽지 못했습니다")
            continue
        if day is None:
            waiting.append(school)
            continue
        split = [(site, _money(cell(i))) for i, site in services]
        split = [(site, v) for site, v in split if v > 0]
        if not split or sum(v for _, v in split) != amount:
            if split:
                notes.append(f"{SHEET_LABEL} {n}행 {school}: 서비스별 금액 합이 계약금액과 달라 나누지 않았습니다")
            split = [(UNSPLIT_SITE, amount)]
        for site, v in split:
            out.append({"row": n, "school": school, "day": day, "site": site, "amount": v,
                        "whole": amount, "split": len(split) > 1})
    if waiting:
        notes.append(f"{SHEET_LABEL}: 입금일이 비어 매출에 안 넣은 계약 {len(waiting)}건 ({', '.join(waiting[:5])}"
                     + (" 등" if len(waiting) > 5 else "") + ")")
    return out, warnings, notes


def read_lines(a: datetime, b: datetime) -> Tuple[List[dict], List[str], List[str]]:
    """UTC 구간 [a, b) 에 입금일이 든 계약 → 정산 명세 줄. (줄들, 경고들, 알림들)"""
    url = sheet_url()
    if not url:
        return [], [], []
    try:
        rows, warnings, notes = parse(_fetch(url))
    except Exception as e:
        print(f"[우리업무] 매출표 시트 읽기 실패: {e!r}", file=sys.stderr, flush=True)
        return [], [f"{SHEET_LABEL}을 읽지 못해 학교 계약 매출이 빠졌습니다 ({type(e).__name__})"], []
    kst = timedelta(hours=9)
    lines = []
    for x in rows:
        at = datetime(x["day"].year, x["day"].month, x["day"].day) - kst
        if not (a <= at < b):
            continue
        lines.append({"source": "sheet", "source_key": "sheet", "kind": "sale", "site": x["site"],
                      "payment_type": "school",
                      "label": "학교 계약" + (f" (계약 {x['whole']:,}원 중)" if x["split"] else ""),
                      "amount": x["amount"], "day": x["day"].isoformat(),
                      "ref": f"시트 {x['row']}행 {x['school']}"})
    return lines, warnings, notes


def contract_rows() -> List[dict]:
    """견적서·영수증 채우기용(2026-12-03, billing_docs.py). 무료·0원 줄을 뺀 계약 줄 전부 — 입금일이 아직 없는
    줄(견적 단계)도 넣는다. 정산용 parse() 와 달리 서비스별 금액은 합이 안 맞아도 그대로 돌려준다.
    줄마다 {row, school, day(date|None), amount, split:[(사이트, 금액)]}. 시트를 못 읽으면 빈 목록."""
    url = sheet_url()
    if not url:
        return []
    try:
        rows = list(csv.reader(io.StringIO(_fetch(url))))
    except Exception as e:
        print(f"[우리업무] 매출표 시트 읽기 실패(견적·영수): {e!r}", file=sys.stderr, flush=True)
        return []
    head = next((i for i, r in enumerate(rows) if any(_norm(c) == "학교명" for c in r)), None)
    if head is None:
        return []
    h = [_norm(c) for c in rows[head]]
    sub = [_norm(c) for c in rows[head + 1]] if head + 1 < len(rows) else []

    def col(*names) -> Optional[int]:
        return next((i for i, c in enumerate(h) if any(c.startswith(n) for n in names)), None)

    c_school, c_day, c_free, c_amount = col("학교명"), col("입금일"), col("무료/유료", "무료"), col("계약금액")
    if c_amount is None:
        return []
    services = [(i, SERVICE_SITES[c]) for i, c in enumerate(sub) if c in SERVICE_SITES]
    out = []
    for n, r in enumerate(rows[head + 2:], start=head + 3):
        cell = lambda i: r[i].strip() if i is not None and i < len(r) else ""  # noqa: E731
        school, amount = cell(c_school), _money(cell(c_amount))
        if not school or amount <= 0 or _norm(cell(c_free)) == "무료":
            continue
        try:
            day = parse_day(cell(c_day))
        except ValueError:
            day = None
        split = [(site, _money(cell(i))) for i, site in services]
        out.append({"row": n, "school": school, "day": day, "amount": amount,
                    "split": [(s, v) for s, v in split if v > 0]})
    return out
