"""대학 정보 · 대학 공시 지표 · 대학 순위 · 학교 진학 실적 검토 (2026-10).

진학정보(admission.py)에 '대학 마스터'를 붙인다. 학교가 입력한 대학별 진학 행
(admission_records)은 university_id 로 대학 마스터와 이어지고, 학생은 대학 카드에서
그 대학의 기본정보·공시 지표·출처가 확인된 순위를 함께 본다.

**세 가지 데이터를 섞지 않는다**
  · 대학 기본정보     — 공공데이터(대학알리미) API·관리자 입력·허용된 CSV
  · 대학 공시 지표    — 출처·기준 연도·단위·수집일을 늘 함께, 검증된 것만 공개
  · 대학 순위         — 이용 권한(라이선스·상업적 이용·재배포)이 확인된 출처만 공개
  학교의 진학 인원은 학교 자체 집계라 순위·지표와 다른 칸에 둔다. 진학 인원으로
  대학 순위를 만들지 않는다.

**순위 백분위** — 출처가 정한 평가 대상 수(total_ranked)가 있을 때만 계산한다.
  상위 % = 순위 ÷ 평가 대상 수 × 100. 구간 순위(1001-1200)는 구간 그대로 두고 백분위도
  구간(앞~뒤)으로 낸다. 평가 대상 수를 모르면 계산하지 않는다(None). 국내·세계를 섞지 않는다.

**로고** — 이용 권한이 확인된(verified) 로고만 공개 응답에 싣는다. 그 밖에는 빈 값을
  주고 화면이 대학명 글자로 된 대체 이미지를 그린다.

**외부 API** — 대학알리미 대학 기본 정보(공공데이터포털 15158963). 요청 주소·필드
  이름은 공공데이터포털 활용신청 화면의 명세를 보고 환경변수로 넣는다(추측해서 코드에
  박지 않는다). 키·주소·필드 대응표가 없으면 동기화는 '설정 필요'로 남고 정상 동기화로
  표시하지 않는다. API 가 멈춰도 학생·학교 화면은 DB 에 있는 대학으로 그대로 동작한다.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

import requests
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from . import admission as adm
from .university_regions import CAMPUS_TYPES, comparison_block, sido_of
from .auth import get_current_user_optional, require_admin, require_school, require_school_staff
from .database import get_db
from .models import (
    AdmissionRecord,
    AdmissionSetting,
    AdmissionStat,
    DataChangeLog,
    RankingSource,
    Role,
    School,
    University,
    UniversityExternalId,
    UniversityMetric,
    UniversityRanking,
    UniversityRequest,
    UniversitySyncLog,
    User,
)

router = APIRouter(prefix="/api", tags=["universities"])

LICENSE = {"unverified": "확인 전", "verified": "확인됨", "rejected": "사용 불가"}
YES_NO = {"unknown": "확인 전", "allowed": "허용", "denied": "불가"}
SCOPES = {"domestic": "국내", "world": "세계", "intl_region": "국제 권역"}
FIELDS = {"overall": "종합", "subject": "계열·분야별"}
DELIVERY = {"api": "공식 API", "contract": "정식 계약 제공", "csv": "CSV(권한 확인)",
            "manual": "관리자 입력"}
VERIFY = {"unverified": "검증 전", "verified": "검증됨", "rejected": "오류"}
SOURCES = {"manual": "관리자 입력", "csv": "CSV 가져오기", "academyinfo": "대학알리미 API"}
REQUEST_STATUS = {"pending": "검토 중", "approved": "등록됨", "rejected": "반려"}

PAGE_MAX = 100
SYNC_LOCK_MINUTES = 15
SYNC_MAX_PAGES = 200

RANKING_NOTICE = ("순위는 각 출처가 정한 평가 기준과 대상 대학 안에서의 상대 순위입니다. "
                  "대학의 교육 품질 전체를 나타내지 않으며, 출처·기준 연도마다 결과가 다릅니다.")


# ══════════════════════════════════════════════════════════════
#  작은 도구
# ══════════════════════════════════════════════════════════════
def name_key(name: str) -> str:
    """중복 확인용 이름. 공백·괄호 모양·대소문자 차이를 없앤다(본교·캠퍼스 표기는 남긴다)."""
    s = str(name or "").strip()
    s = s.replace("（", "(").replace("）", ")").replace("[", "(").replace("]", ")")
    s = re.sub(r"\s+", "", s)
    return s.lower()[:80]


def clean_name(name) -> str:
    return " ".join(str(name or "").split())[:80]


_REGION_PREFIX = [
    ("서울", "SEOUL"), ("경기", "CAPITAL_AREA"), ("인천", "CAPITAL_AREA"),
    ("대전", "CHUNGCHEONG"), ("세종", "CHUNGCHEONG"), ("충북", "CHUNGCHEONG"),
    ("충남", "CHUNGCHEONG"), ("충청", "CHUNGCHEONG"),
    ("부산", "YEONGNAM"), ("대구", "YEONGNAM"), ("울산", "YEONGNAM"), ("경북", "YEONGNAM"),
    ("경남", "YEONGNAM"), ("경상", "YEONGNAM"),
    ("광주", "HONAM"), ("전북", "HONAM"), ("전남", "HONAM"), ("전라", "HONAM"),
    ("강원", "GANGWON"), ("제주", "JEJU"),
]


def region_code(value: str = "", address: str = "") -> Optional[str]:
    """지역 코드·이름(예: SEOUL, 서울, 경기·인천)이나 주소 앞머리로 지역 코드를 정한다."""
    v = str(value or "").strip()
    if v:
        code = adm._REGION_ALIAS.get(adm._squash(v))
        if code:
            return code
        for p, c in _REGION_PREFIX:
            if v.startswith(p):
                return c
    a = str(address or "").strip()
    for p, c in _REGION_PREFIX:
        if a.startswith(p):
            return c
    return None


def type_code(value: str) -> Optional[str]:
    v = str(value or "").strip()
    if not v:
        return None
    code = adm._UNIV_ALIAS.get(adm._squash(v))
    if code:
        return code
    if "전문대" in v:
        return "JUNIOR_COLLEGE"
    if any(w in v for w in ("대학교", "일반대", "산업대", "교육대")):
        return "4_YEAR"
    if any(w in v for w in ("사이버", "원격", "기능대", "대학원")):
        return "OTHER"
    return None


# 세부 학교 유형 기본 목록. 원본 학교 종류에 다른 값이 있으면 그대로 받는다(관리자가 넓힐 수 있다).
INSTITUTION_TYPES = ["일반대학", "전문대학", "교육대학", "산업대학", "사이버대학", "기타"]


def institution_type_of(raw, utype: str = "") -> str:
    """원본 학교 종류 표기 → 세부 유형. 모르는 표기는 그대로 둔다(임의로 묶지 않는다)."""
    v = " ".join(str(raw or "").split())
    if v:
        if v in INSTITUTION_TYPES:
            return v
        for key, t in (("전문", "전문대학"), ("교육대", "교육대학"), ("산업대", "산업대학"),
                       ("사이버", "사이버대학"), ("원격", "사이버대학")):
            if key in v:
                return t
        if v in ("대학교", "대학", "일반대", "일반대학교", "4년제") or v.endswith("대학교"):
            return "일반대학"
        return v[:30]
    return {"4_YEAR": "일반대학", "JUNIOR_COLLEGE": "전문대학"}.get(utype, "기타")


def safe_url(u) -> str:
    """http(s) 주소만 받는다(javascript: 같은 것을 막는다)."""
    s = str(u or "").strip()[:300]
    if not s:
        return ""
    if not re.match(r"^https?://", s, re.I):
        raise HTTPException(status_code=422, detail=f"주소는 http:// 또는 https:// 로 시작해야 합니다: {s[:60]}")
    return s


def _r1(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def percentile(rank_min: int, rank_max: int, total: Optional[int]) -> Tuple[Optional[float], Optional[float]]:
    """상위 백분위(앞, 뒤). 평가 대상 수를 모르거나 순위가 범위를 벗어나면 계산하지 않는다."""
    if not total or total <= 0 or rank_min < 1 or rank_max < rank_min or rank_max > total:
        return None, None
    return _r1(rank_min * 100.0 / total), _r1(rank_max * 100.0 / total)


_RANGE = re.compile(r"^(\d+)\s*[-–—~]\s*(\d+)$")
_OPEN = re.compile(r"^(\d+)\s*\+$")
_TIED = re.compile(r"^(?:=|T|공동\s*)(\d+)$|^(\d+)\s*=$", re.I)


def parse_rank(text, total: Optional[int] = None) -> Tuple[Optional[dict], Optional[str]]:
    """출처의 순위 표기를 숫자 칸으로. 표기 자체는 rank_text 로 그대로 남긴다.

      15            → 15~15
      =15, T15, 공동 15 → 15~15 (공동 순위)
      1001-1200     → 1001~1200 (구간)
      601+          → 평가 대상 수가 있을 때만 601~평가 대상 수, 없으면 받지 않는다
    """
    t = " ".join(str(text or "").replace("위", "").split())
    if not t:
        return None, "순위가 비었습니다"
    m = _RANGE.match(t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a < 1 or b < a:
            return None, f"순위 구간이 올바르지 않습니다: {text}"
        return {"rank_min": a, "rank_max": b, "is_tied": False}, None
    m = _TIED.match(t)
    if m:
        n = int(m.group(1) or m.group(2))
        if n < 1:
            return None, f"순위가 올바르지 않습니다: {text}"
        return {"rank_min": n, "rank_max": n, "is_tied": True}, None
    m = _OPEN.match(t)
    if m:
        n = int(m.group(1))
        if not total or total < n:
            return None, f"'{text}' 같은 열린 구간은 평가 대상 대학 수가 있어야 저장할 수 있습니다"
        return {"rank_min": n, "rank_max": total, "is_tied": False}, None
    if t.isdigit() and int(t) >= 1:
        n = int(t)
        return {"rank_min": n, "rank_max": n, "is_tied": False}, None
    return None, f"순위 표기를 알 수 없습니다: {text} (예: 15, =15, 1001-1200)"


def log_change(db: Session, user: Optional[User], entity: str, entity_id, action: str,
               before=None, after=None, reason: str = "", school_id: Optional[int] = None) -> None:
    """집계 데이터 변경 이력. 커밋은 부르는 쪽이 한다(본 변경과 한 트랜잭션)."""
    dump = lambda v: "" if v is None else json.dumps(v, ensure_ascii=False, default=str)[:4000]  # noqa: E731
    db.add(DataChangeLog(
        actor_id=user.id if user else None,
        actor_role=(user.role.value if user and user.role else "")[:20],
        school_id=school_id, entity=entity[:40], entity_id=str(entity_id or "")[:40],
        action=action[:20], before=dump(before), after=dump(after), reason=str(reason or "")[:300],
    ))


def _audit(db: Session, request: Optional[Request], user: User, action: str,
           target_type: str, target_id, detail: str = "") -> None:
    from .main import write_audit   # main 이 이 모듈을 불러오므로 안에서 부른다
    write_audit(db, request, user, action=action, target_type=target_type,
                target_id=target_id, detail=detail)


# ══════════════════════════════════════════════════════════════
#  출력
# ══════════════════════════════════════════════════════════════
def univ_public(u: University) -> dict:
    """학생·학교에게 보이는 대학 정보. 권한이 확인되지 않은 로고는 싣지 않는다."""
    logo = u.logo_url if (u.logo_url and u.logo_license == "verified") else ""
    return {
        "id": u.id, "name": u.name,
        "university_type": u.university_type,
        "university_type_label": adm.UNIVERSITY_TYPES.get(u.university_type, ""),
        "institution_type": u.institution_type or institution_type_of("", u.university_type),
        "founding_type": u.founding_type or "",
        "region": u.region, "region_label": adm.REGIONS.get(u.region, ""),
        "sido": u.sido or "", "campus_type": u.campus_type or "main",
        "campus_label": {"main": "본교", "branch": "분교", "campus": "캠퍼스"}.get(u.campus_type or "main", ""),
        "parent_id": u.parent_id,
        "address": u.address or "", "homepage": u.homepage or "",
        "logo_url": logo,
        "logo_initial": (u.name or "?")[:1],
    }


def univ_admin(u: University) -> dict:
    return {
        **univ_public(u),
        "external_id": u.external_id or "", "status": u.status or "", "aliases": u.aliases or "",
        "checked_at": u.checked_at,
        "logo_url": u.logo_url or "", "logo_source_url": u.logo_source_url or "",
        "logo_license": u.logo_license, "logo_license_label": LICENSE.get(u.logo_license, ""),
        "logo_note": u.logo_note or "", "logo_updated_at": u.logo_updated_at,
        "logo_public": bool(u.logo_url and u.logo_license == "verified"),
        "is_active": bool(u.is_active), "source": u.source, "source_label": SOURCES.get(u.source, u.source),
        "synced_at": u.synced_at, "created_at": u.created_at, "updated_at": u.updated_at,
    }


def source_out(s: RankingSource) -> dict:
    return {
        "id": s.id, "provider": s.provider, "system_name": s.system_name,
        "scope": s.scope, "scope_label": SCOPES.get(s.scope, s.scope),
        "scope_region": s.scope_region or "", "target_desc": s.target_desc or "",
        "method_desc": s.method_desc or "",
        "homepage": s.homepage or "", "delivery": s.delivery,
        "delivery_label": DELIVERY.get(s.delivery, s.delivery),
        "license_status": s.license_status, "license_label": LICENSE.get(s.license_status, ""),
        "commercial_use": s.commercial_use, "commercial_label": YES_NO.get(s.commercial_use, ""),
        "redistribution": s.redistribution, "redistribution_label": YES_NO.get(s.redistribution, ""),
        "attribution": s.attribution or "", "license_evidence": s.license_evidence or "",
        "valid_until": s.valid_until or "", "memo": s.memo or "",
        "publishable": source_publishable(s),
        "updated_at": s.updated_at,
    }


def source_publishable(s: Optional[RankingSource]) -> bool:
    """이 출처의 순위를 화면에 내도 되는가 — 라이선스 확인 + 상업적 이용·재배포 허용."""
    return bool(s and s.license_status == "verified" and s.commercial_use == "allowed"
                and s.redistribution == "allowed")


def ranking_publishable(r: UniversityRanking, s: Optional[RankingSource]) -> bool:
    return bool(r.is_public and r.verify_status == "verified" and source_publishable(s))


def pct_label(pmin: Optional[float], pmax: Optional[float]) -> str:
    if pmin is None:
        return ""
    f = lambda x: (f"{x:.1f}".rstrip("0").rstrip("."))  # noqa: E731
    return f"상위 {f(pmin)}%" if pmin == pmax else f"상위 {f(pmin)}~{f(pmax)}%"


def ranking_out(r: UniversityRanking, s: Optional[RankingSource], admin: bool = False) -> dict:
    out = {
        "id": r.id, "scope": r.scope, "scope_label": SCOPES.get(r.scope, r.scope),
        "field": r.field, "field_name": r.field_name, "base_year": r.base_year,
        "rank_text": r.rank_text, "rank_min": r.rank_min, "rank_max": r.rank_max,
        "is_range": r.rank_min != r.rank_max, "is_tied": bool(r.is_tied),
        "total_ranked": r.total_ranked,
        "percentile_min": r.percentile_min, "percentile_max": r.percentile_max,
        "percentile_label": pct_label(r.percentile_min, r.percentile_max),
        "source_url": r.source_url or (s.homepage if s else ""),
        "source": {"id": s.id, "provider": s.provider, "system_name": s.system_name,
                   "attribution": s.attribution or f"{s.provider} {s.system_name}"} if s else None,
    }
    if admin:
        out.update({
            "university_id": r.university_id,
            "verify_status": r.verify_status, "verify_label": VERIFY.get(r.verify_status, ""),
            "is_public": bool(r.is_public), "source_publishable": source_publishable(s),
            "publishable": ranking_publishable(r, s), "updated_at": r.updated_at,
        })
    return out


def metric_out(m: UniversityMetric, admin: bool = False) -> dict:
    out = {"id": m.id, "code": m.code, "name": m.name, "value": m.value, "unit": m.unit or "",
           "base_year": m.base_year, "disclosure_year": m.disclosure_year,
           "source": m.source, "source_url": m.source_url or "",
           "collected_at": m.collected_at}
    if admin:
        out.update({"university_id": m.university_id, "verify_status": m.verify_status,
                    "verify_label": VERIFY.get(m.verify_status, "")})
    return out


def public_rankings(db: Session, university_ids: List[int]) -> Dict[int, List[dict]]:
    """공개 가능한 순위만. 출처·기준 연도가 다르면 따로 싣는다(합치지 않는다)."""
    if not university_ids:
        return {}
    rows = (db.query(UniversityRanking, RankingSource)
            .join(RankingSource, RankingSource.id == UniversityRanking.source_id)
            .filter(UniversityRanking.university_id.in_(university_ids),
                    UniversityRanking.is_public.is_(True),
                    UniversityRanking.verify_status == "verified",
                    RankingSource.license_status == "verified",
                    RankingSource.commercial_use == "allowed",
                    RankingSource.redistribution == "allowed")
            .order_by(UniversityRanking.scope, UniversityRanking.base_year.desc(),
                      UniversityRanking.field, UniversityRanking.rank_min).all())
    out: Dict[int, List[dict]] = {}
    for r, s in rows:
        out.setdefault(r.university_id, []).append(ranking_out(r, s))
    return out


# ══════════════════════════════════════════════════════════════
#  공개 — 대학 목록·상세 (학생·방문자)
# ══════════════════════════════════════════════════════════════
def _search(q, text: str, utype: str, region: str):
    text = clean_name(text)
    if text:
        q = q.filter(or_(University.name.contains(text), University.name_key.contains(name_key(text)),
                         University.aliases.contains(text)))
    if utype in adm.UNIVERSITY_TYPES:
        q = q.filter(University.university_type == utype)
    if region in adm.REGIONS:
        q = q.filter(University.region == region)
    return q


def _page(q, page: int, size: int):
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    return total, rows


@router.get("/universities")
def list_universities(
    q: str = Query("", max_length=60),
    university_type: str = Query("", max_length=20),
    region: str = Query("", max_length=20),
    page: int = Query(1, ge=1, le=1000),
    size: int = Query(20, ge=1, le=PAGE_MAX),
    db: Session = Depends(get_db),
):
    """대학 목록(활성 대학만). 순위는 공개 가능한 것만 붙인다."""
    query = _search(db.query(University).filter(University.is_active.is_(True)), q, university_type, region)
    total, rows = _page(query.order_by(University.name), page, size)
    ranks = public_rankings(db, [u.id for u in rows])
    evals = _eval_summary(db, [u.id for u in rows])
    return {"total": total, "page": page, "size": size,
            "items": [{**univ_public(u), "rankings": ranks.get(u.id, []), "evaluation": evals.get(u.id)}
                      for u in rows],
            "labels": {"university_types": adm.labels_payload()["university_types"],
                       "regions": adm.labels_payload()["regions"]},
            "ranking_notice": RANKING_NOTICE}


def _viewer_school(db: Session, user: Optional[User], school_id: Optional[int]) -> Optional[School]:
    """대학 상세에서 '우리 학교 진학 실적'을 보여 줄 학교. 지정하지 않으면 로그인한 사람의 학교."""
    sid = school_id
    if sid is None and user is not None:
        sid = user.school_id
        if sid is None and user.role == Role.student:
            from .models import SchoolVerification
            v = db.query(SchoolVerification.school_id).filter(
                SchoolVerification.user_id == user.id,
                SchoolVerification.status == "approved").first()
            sid = v[0] if v else None
    return db.get(School, sid) if sid else None


def school_university_block(db: Session, school: School, university_id: int,
                            user: Optional[User]) -> Optional[dict]:
    """이 학교가 공개한 이 대학 진학 실적(연도·학과별). 볼 수 없거나 없으면 None —
    화면은 '학교별 실적 정보 없음'으로 보이고, 0명이라고 단정하지 않는다."""
    if not school or not school.is_visible:
        return None
    setting = adm.get_setting(db, school.id)
    if not adm.can_view(db, school, setting, user):
        return None
    years = adm.published_years(db, school.id)
    if not years:
        return None
    rows = (db.query(AdmissionRecord.year, AdmissionRecord.department_name,
                     func.sum(AdmissionRecord.student_count))
            .filter(AdmissionRecord.school_id == school.id,
                    AdmissionRecord.university_id == university_id,
                    AdmissionRecord.is_published.is_(True),
                    AdmissionRecord.year.in_(years))
            .group_by(AdmissionRecord.year, AdmissionRecord.department_name).all())
    if not rows:
        return None
    th = setting.small_count_threshold or 0
    by_year: Dict[int, dict] = {}
    for y, dept, n in rows:
        b = by_year.setdefault(y, {"year": y, "count": 0, "departments": []})
        b["count"] += int(n or 0)
        b["departments"].append({"name": dept, **adm._mask(int(n or 0), th)})
    out = []
    for y in sorted(by_year, reverse=True):
        b = by_year[y]
        b["departments"].sort(key=lambda d: (-(d.get("count") or 0), d["name"]))
        out.append({**b, **adm._mask(b["count"], th)})
    return {"school": {"id": school.id, "name": school.name}, "years": out,
            "small_count_threshold": th}


@router.get("/universities/{university_id}")
def university_detail(
    university_id: int,
    school_id: Optional[int] = Query(None, description="이 학교의 진학 실적을 함께 본다"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    u = db.get(University, university_id)
    if not u or (not u.is_active and not (user and user.role == Role.admin)):
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    metrics = (db.query(UniversityMetric)
               .filter(UniversityMetric.university_id == u.id,
                       UniversityMetric.verify_status == "verified")
               .order_by(UniversityMetric.base_year.desc(), UniversityMetric.name).all())
    school = _viewer_school(db, user, school_id)
    return {
        "university": univ_public(u),
        "data_source": SOURCES.get(u.source, u.source),
        "synced_at": u.synced_at,
        "metrics": [metric_out(m) for m in metrics],
        "rankings": public_rankings(db, [u.id]).get(u.id, []),
        "ranking_notice": RANKING_NOTICE,
        "comparison": comparison_block(db, u),
        # UDJ 자체 비교 평가(공식 순위 아님) — 공개된 모델마다 최근 공개 회차 결과
        "evaluations": _evals(db, u),
        "school_admission": school_university_block(db, school, u.id, user) if school else None,
    }


def _evals(db: Session, u: University) -> list:
    from .university_eval import university_evaluations
    return university_evaluations(db, u)


def _eval_summary(db: Session, ids: List[int]) -> dict:
    from .university_eval import eval_summary
    return eval_summary(db, ids)


def school_university_cards(db: Session, school: School, years: List[int],
                            threshold: int) -> List[dict]:
    """진학정보 화면의 '진학 대학' 카드 — 연결된 대학은 대학 정보·순위를, 연결 안 된 행은
    입력한 이름만. 인원은 학교 공개 데이터의 합계이고 학생 개인은 드러나지 않는다."""
    if not years:
        return []
    rows = (db.query(AdmissionRecord.university_id, AdmissionRecord.university_name,
                     func.max(AdmissionRecord.university_type), func.max(AdmissionRecord.region),
                     AdmissionRecord.department_name, func.sum(AdmissionRecord.student_count))
            .filter(AdmissionRecord.school_id == school.id,
                    AdmissionRecord.is_published.is_(True),
                    AdmissionRecord.year.in_(years))
            .group_by(AdmissionRecord.university_id, AdmissionRecord.university_name,
                      AdmissionRecord.department_name).all())
    cards: Dict[str, dict] = {}
    for uid, uname, utype, region, dept, n in rows:
        key = f"u{uid}" if uid else f"n{name_key(uname)}"
        c = cards.setdefault(key, {"university_id": uid, "name": uname, "university_type": utype,
                                   "region": region, "count": 0, "departments": []})
        c["count"] += int(n or 0)
        c["departments"].append({"name": dept, **adm._mask(int(n or 0), threshold)})
    unis = {u.id: u for u in db.query(University).filter(
        University.id.in_([c["university_id"] for c in cards.values() if c["university_id"]] or [-1]))}
    ranks = public_rankings(db, list(unis))
    evals = _eval_summary(db, list(unis))
    out = []
    for c in cards.values():
        u = unis.get(c["university_id"])
        info = univ_public(u) if u and u.is_active else {
            "id": None, "name": c["name"], "university_type": c["university_type"],
            "university_type_label": adm.UNIVERSITY_TYPES.get(c["university_type"], ""),
            "region": c["region"], "region_label": adm.REGIONS.get(c["region"], ""),
            "founding_type": "", "address": "", "homepage": "", "logo_url": "",
            "logo_initial": (c["name"] or "?")[:1]}
        c["departments"].sort(key=lambda d: (-(d.get("count") or 0), d["name"]))
        out.append({"university": info, "linked": bool(u and u.is_active),
                    "rankings": ranks.get(u.id, []) if u else [],
                    "evaluation": evals.get(u.id) if u else None,
                    "admission": {**adm._mask(c["count"], threshold),
                                  "departments": c["departments"]},
                    "_n": c["count"]})
    out.sort(key=lambda x: (-x["_n"], x["university"]["name"]))
    for x in out:
        x.pop("_n")
    return out


@router.get("/schools/{school_id}/admission/universities")
def school_admission_universities(
    school_id: int,
    year: str = Query("", max_length=10),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """학교 진학정보의 '진학 대학' 카드 목록. 진학정보와 같은 공개 범위 규칙을 따른다."""
    school = db.get(School, school_id)
    if not school or (not school.is_visible and not (user and user.role == Role.admin)):
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    setting = adm.get_setting(db, school.id)
    adm.check_view(db, school, setting, user)
    years = adm.published_years(db, school.id)
    if year == "recent3":
        sel = years[:3]
    else:
        y = adm._to_int(year)
        sel = [y] if y in years else years[:1]
    return {"years": years, "selected_years": sorted(sel),
            "cards": school_university_cards(db, school, sel, setting.small_count_threshold or 0),
            "ranking_notice": RANKING_NOTICE}


@router.get("/student/admission-link")
def student_admission_link(db: Session = Depends(get_db),
                           user: Optional[User] = Depends(get_current_user_optional)):
    """학생 상단 메뉴 '우리 학교 진학'을 띄울지. 볼 수 있는 진학정보가 있을 때만 학교 id 를 준다."""
    if user is None or user.role != Role.student:
        return {"available": False, "school_id": None}
    school = _viewer_school(db, user, None)
    if not school or not school.is_visible or not adm.has_viewable_info(db, school, user):
        return {"available": False, "school_id": None}
    return {"available": True, "school_id": school.id, "school_name": school.name}


# ══════════════════════════════════════════════════════════════
#  학교 계정 — 대학 검색·등록 요청
# ══════════════════════════════════════════════════════════════
@router.get("/school-admin/universities")
def school_search_universities(
    q: str = Query("", max_length=60),
    university_type: str = Query("", max_length=20),
    region: str = Query("", max_length=20),
    db: Session = Depends(get_db),
    user: User = Depends(require_school_staff),
):
    """진학 행에 붙일 대학 찾기. 비슷한 이름이 여럿이면 주소·유형으로 가를 수 있게 함께 준다."""
    adm.manage_school(db, user)
    query = _search(db.query(University).filter(University.is_active.is_(True)), q, university_type, region)
    rows = query.order_by(func.length(University.name), University.name).limit(30).all()
    return [univ_public(u) for u in rows]


class UnivRequestIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    university_type: str = Field("", max_length=16)
    region: str = Field("", max_length=16)
    homepage: str = Field("", max_length=300)
    note: str = Field("", max_length=300)


def request_out(r: UniversityRequest, school_name: str = "") -> dict:
    return {"id": r.id, "school_id": r.school_id, "school_name": school_name,
            "name": r.name, "university_type": r.university_type,
            "university_type_label": adm.UNIVERSITY_TYPES.get(r.university_type, ""),
            "region": r.region, "region_label": adm.REGIONS.get(r.region, ""),
            "homepage": r.homepage or "", "note": r.note or "",
            "status": r.status, "status_label": REQUEST_STATUS.get(r.status, ""),
            "university_id": r.university_id, "handled_note": r.handled_note or "",
            "created_at": r.created_at, "handled_at": r.handled_at}


@router.post("/school-admin/university-requests")
def school_request_university(payload: UnivRequestIn, db: Session = Depends(get_db),
                              user: User = Depends(require_school_staff)):
    school = adm.manage_school(db, user)
    name = clean_name(payload.name)
    exist = db.query(University).filter(University.name_key == name_key(name),
                                        University.is_active.is_(True)).first()
    if exist:
        raise HTTPException(status_code=409, detail=f"이미 목록에 있는 대학입니다: {exist.name}. 검색해서 골라 주세요.")
    dup = db.query(UniversityRequest).filter(UniversityRequest.school_id == school.id,
                                             UniversityRequest.status == "pending").all()
    if any(name_key(d.name) == name_key(name) for d in dup):
        raise HTTPException(status_code=409, detail="같은 대학의 등록 요청이 이미 검토 중입니다.")
    r = UniversityRequest(
        school_id=school.id, requested_by=user.id, name=name,
        university_type=payload.university_type if payload.university_type in adm.UNIVERSITY_TYPES else "",
        region=payload.region if payload.region in adm.REGIONS else "",
        homepage=safe_url(payload.homepage), note=payload.note.strip())
    db.add(r)
    db.commit()
    return request_out(r, school.name)


@router.get("/school-admin/university-requests")
def school_my_requests(db: Session = Depends(get_db), user: User = Depends(require_school_staff)):
    school = adm.manage_school(db, user)
    rows = (db.query(UniversityRequest).filter(UniversityRequest.school_id == school.id)
            .order_by(UniversityRequest.created_at.desc()).limit(50).all())
    return [request_out(r, school.name) for r in rows]


def link_record_university(db: Session, row: dict, raw: dict) -> dict:
    """진학 행 하나를 대학 마스터에 잇는다.

    university_id 를 고른 경우 → 그 대학의 이름·유형·지역으로 맞춘다(같은 대학을 다른
    이름으로 적어 둘로 나뉘는 것을 막는다). 고르지 않았으면 이름이 정확히 같은 대학이
    하나 있을 때만 잇는다(비슷한 이름은 추측해서 잇지 않는다)."""
    uid = adm._to_int(raw.get("university_id")) if raw.get("university_id") not in (None, "") else None
    if uid:
        u = db.get(University, uid)
        if not u or not u.is_active:
            raise HTTPException(status_code=422, detail="고른 대학을 찾을 수 없습니다. 다시 검색해 주세요.")
        return {**row, "university_id": u.id, "university_name": u.name,
                "university_type": u.university_type, "region": u.region}
    u = db.query(University).filter(University.name_key == name_key(row["university_name"]),
                                    University.is_active.is_(True)).first()
    return {**row, "university_id": u.id if u else None}


# ══════════════════════════════════════════════════════════════
#  관리자 — 대학 마스터
# ══════════════════════════════════════════════════════════════
class UnivIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    external_id: str = Field("", max_length=40)
    university_type: str = Field("4_YEAR", max_length=16)
    founding_type: str = Field("", max_length=20)
    region: str = Field("", max_length=16)
    address: str = Field("", max_length=200)
    homepage: str = Field("", max_length=300)
    status: str = Field("", max_length=30)
    sido: str = Field("", max_length=12)
    institution_type: str = Field("", max_length=30)
    aliases: str = Field("", max_length=300)
    mark_checked: bool = False          # '데이터 확인함' — 최종 확인일을 오늘로
    campus_type: str = Field("main", max_length=10)
    parent_id: Optional[int] = None
    is_active: bool = True
    logo_source_url: str = Field("", max_length=300)
    logo_license: str = Field("unverified", max_length=12)
    logo_note: str = Field("", max_length=300)
    reason: str = Field("", max_length=300)


def _dup_check(db: Session, name: str, external_id: str, exclude_id: int = 0) -> None:
    q = db.query(University).filter(University.name_key == name_key(name))
    if exclude_id:
        q = q.filter(University.id != exclude_id)
    hit = q.first()
    if hit:
        raise HTTPException(status_code=409, detail=f"같은 이름의 대학이 이미 있습니다: {hit.name} (#{hit.id})")
    if external_id:
        q = db.query(University).filter(University.external_id == external_id)
        if exclude_id:
            q = q.filter(University.id != exclude_id)
        hit = q.first()
        if hit:
            raise HTTPException(status_code=409, detail=f"같은 외부 ID의 대학이 이미 있습니다: {hit.name} (#{hit.id})")
        m = db.query(UniversityExternalId).filter(UniversityExternalId.external_id == external_id).first()
        if m and m.university_id != exclude_id:
            raise HTTPException(status_code=409, detail=f"이 외부 ID는 이미 다른 대학(#{m.university_id})에 매핑돼 있습니다.")


def _campus(db: Session, u: University, campus_type: str, parent_id: Optional[int]) -> None:
    """본교·분교 묶음. 분교·캠퍼스는 본교를 반드시 가리킨다(권역 비교에서 한 번만 세려고)."""
    if campus_type not in CAMPUS_TYPES:
        raise HTTPException(status_code=422, detail="캠퍼스 구분은 본교·분교·캠퍼스 중 하나입니다.")
    if campus_type == "main":
        if parent_id:
            raise HTTPException(status_code=422, detail="본교는 다른 대학을 본교로 가리킬 수 없습니다.")
        u.campus_type, u.parent_id = "main", None
        return
    if not parent_id:
        raise HTTPException(status_code=422, detail="분교·캠퍼스는 본교를 골라 주세요.")
    parent = db.get(University, parent_id)
    if not parent or parent.id == u.id or parent.campus_type != "main" or parent.parent_id:
        raise HTTPException(status_code=422, detail="본교로는 '본교'로 등록된 다른 대학만 고를 수 있습니다.")
    if u.id and db.query(University.id).filter(University.parent_id == u.id).first():
        raise HTTPException(status_code=422, detail="이 대학을 본교로 가리키는 분교가 있어 분교로 바꿀 수 없습니다.")
    u.campus_type, u.parent_id = campus_type, parent.id


def _apply_univ(u: University, p: UnivIn, db: Optional[Session] = None) -> None:
    if p.university_type not in adm.UNIVERSITY_TYPES:
        raise HTTPException(status_code=422, detail="대학 유형을 골라 주세요(4년제·전문대·기타).")
    sido = sido_of(p.sido) or sido_of(p.address)
    if p.sido.strip() and not sido_of(p.sido):
        raise HTTPException(status_code=422, detail=f"시·도를 알 수 없습니다: {p.sido}")
    region = region_code(p.region, p.address) or (region_code(sido) if sido else None)
    if not region:
        raise HTTPException(status_code=422, detail="소재지(지역)를 고르거나 주소를 시·도부터 적어 주세요.")
    if p.logo_license not in LICENSE:
        raise HTTPException(status_code=422, detail="로고 사용 권한 상태가 올바르지 않습니다.")
    logo_changed = (u.logo_license != p.logo_license or (u.logo_source_url or "") != p.logo_source_url.strip())
    u.name = clean_name(p.name)
    u.name_key = name_key(p.name)
    u.external_id = p.external_id.strip() or None
    u.university_type = p.university_type
    u.founding_type = p.founding_type.strip()
    u.region = region
    u.sido = sido
    if db is not None:
        _campus(db, u, p.campus_type, p.parent_id)
    u.address = p.address.strip()
    u.homepage = safe_url(p.homepage)
    u.status = p.status.strip()
    u.institution_type = institution_type_of(p.institution_type, p.university_type)
    u.aliases = ", ".join(x.strip() for x in p.aliases.split(",") if x.strip())[:300]
    if p.mark_checked:
        u.checked_at = datetime.utcnow()
    u.is_active = p.is_active
    u.logo_source_url = safe_url(p.logo_source_url)
    u.logo_license = p.logo_license
    u.logo_note = p.logo_note.strip()
    if logo_changed:
        u.logo_updated_at = datetime.utcnow()


@router.get("/admin/universities")
def admin_list_universities(
    q: str = Query("", max_length=60),
    university_type: str = Query("", max_length=20),
    region: str = Query("", max_length=20),
    active: str = Query("", pattern="^(|1|0)$"),
    logo: str = Query("", pattern="^(|none|unverified|verified|rejected)$"),
    location: str = Query("", pattern="^(|unknown|branch)$"),
    page: int = Query(1, ge=1, le=10000),
    size: int = Query(30, ge=1, le=PAGE_MAX),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    query = _search(db.query(University), q, university_type, region)
    if active:
        query = query.filter(University.is_active.is_(active == "1"))
    if logo == "none":
        query = query.filter(or_(University.logo_url.is_(None), University.logo_url == ""))
    elif logo:
        query = query.filter(University.logo_url != "", University.logo_license == logo)
    if location == "unknown":
        query = query.filter(or_(University.sido.is_(None), University.sido == ""))
    elif location == "branch":
        query = query.filter(University.campus_type != "main")
    total, rows = _page(query.order_by(University.name), page, size)
    ids = [u.id for u in rows] or [-1]
    linked = dict(db.query(AdmissionRecord.university_id, func.count(AdmissionRecord.id))
                  .filter(AdmissionRecord.university_id.in_(ids))
                  .group_by(AdmissionRecord.university_id).all())
    ranks = dict(db.query(UniversityRanking.university_id, func.count(UniversityRanking.id))
                 .filter(UniversityRanking.university_id.in_(ids))
                 .group_by(UniversityRanking.university_id).all())
    return {"total": total, "page": page, "size": size,
            "items": [{**univ_admin(u), "record_rows": linked.get(u.id, 0),
                       "ranking_rows": ranks.get(u.id, 0)} for u in rows],
            "labels": {"university_types": adm.labels_payload()["university_types"],
                       "regions": adm.labels_payload()["regions"], "license": LICENSE}}


@router.get("/admin/universities/similar")
def admin_similar(name: str = Query(..., min_length=1, max_length=80),
                  external_id: str = Query("", max_length=40),
                  db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """새로 만들기 전에 같은·비슷한 이름과 외부 ID 를 보여 준다(중복 등록 방지)."""
    key = name_key(name)
    stem = re.sub(r"(대학교|대학|\(.*\))$", "", key) or key
    rows = (db.query(University).filter(or_(University.name_key == key,
                                            University.name_key.contains(stem),
                                            University.external_id == (external_id or "-")))
            .order_by(University.name).limit(20).all())
    return [{**univ_admin(u), "exact": u.name_key == key or (external_id and u.external_id == external_id)}
            for u in rows]


@router.post("/admin/universities")
def admin_create_university(payload: UnivIn, request: Request, db: Session = Depends(get_db),
                            user: User = Depends(require_admin)):
    _dup_check(db, payload.name, payload.external_id.strip())
    u = University(source="manual", logo_license="unverified")
    _apply_univ(u, payload, db)
    db.add(u)
    db.flush()
    log_change(db, user, "university", u.id, "create", None, univ_admin(u), payload.reason)
    db.commit()
    _audit(db, request, user, "university.create", "university", u.id, u.name)
    return univ_admin(u)


@router.get("/admin/universities/{university_id}")
def admin_get_university(university_id: int, db: Session = Depends(get_db),
                         user: User = Depends(require_admin)):
    u = db.get(University, university_id)
    if not u:
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    metrics = db.query(UniversityMetric).filter(UniversityMetric.university_id == u.id) \
        .order_by(UniversityMetric.base_year.desc()).all()
    ranks = (db.query(UniversityRanking, RankingSource)
             .join(RankingSource, RankingSource.id == UniversityRanking.source_id)
             .filter(UniversityRanking.university_id == u.id)
             .order_by(UniversityRanking.base_year.desc()).all())
    logs = (db.query(DataChangeLog).filter(DataChangeLog.entity == "university",
                                           DataChangeLog.entity_id == str(u.id))
            .order_by(DataChangeLog.created_at.desc()).limit(20).all())
    return {"university": univ_admin(u),
            "metrics": [metric_out(m, True) for m in metrics],
            "rankings": [ranking_out(r, s, True) for r, s in ranks],
            "changes": [change_out(c) for c in logs]}


@router.put("/admin/universities/{university_id}")
def admin_update_university(university_id: int, payload: UnivIn, request: Request,
                            db: Session = Depends(get_db), user: User = Depends(require_admin)):
    u = db.get(University, university_id)
    if not u:
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    _dup_check(db, payload.name, payload.external_id.strip(), exclude_id=u.id)
    before = univ_admin(u)
    _apply_univ(u, payload, db)
    u.updated_at = datetime.utcnow()
    # 이름을 바꾸면 이어진 진학 행의 표시 이름도 맞춘다(집계가 둘로 갈리지 않게).
    db.query(AdmissionRecord).filter(AdmissionRecord.university_id == u.id).update(
        {AdmissionRecord.university_name: u.name, AdmissionRecord.university_type: u.university_type,
         AdmissionRecord.region: u.region}, synchronize_session=False)
    log_change(db, user, "university", u.id, "update", before, univ_admin(u), payload.reason)
    db.commit()
    _audit(db, request, user, "university.update", "university", u.id, u.name)
    return univ_admin(u)


@router.post("/admin/universities/{university_id}/logo")
def admin_upload_logo(
    university_id: int, request: Request,
    file: UploadFile = File(...),
    source_url: str = Form(""),
    license: str = Form("unverified"),
    note: str = Form(""),
    db: Session = Depends(get_db), user: User = Depends(require_admin),
):
    """로고 파일 올리기. 권한 상태를 '확인됨'으로 둬야 학생 화면에 나간다."""
    from .main import _save_uploaded_image
    u = db.get(University, university_id)
    if not u:
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    if license not in LICENSE:
        raise HTTPException(status_code=422, detail="로고 사용 권한 상태가 올바르지 않습니다.")
    before = {k: getattr(u, k) for k in ("logo_url", "logo_source_url", "logo_license", "logo_note")}
    u.logo_url = _save_uploaded_image(file, prefix=f"univlogo_{u.id}")
    u.logo_source_url = safe_url(source_url)
    u.logo_license = license
    u.logo_note = note.strip()[:300]
    u.logo_updated_at = datetime.utcnow()
    log_change(db, user, "university_logo", u.id, "update", before,
               {k: getattr(u, k) for k in before})
    db.commit()
    _audit(db, request, user, "university.logo", "university", u.id, f"{u.name} {license}")
    return univ_admin(u)


@router.delete("/admin/universities/{university_id}/logo")
def admin_remove_logo(university_id: int, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_admin)):
    u = db.get(University, university_id)
    if not u:
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    before = {"logo_url": u.logo_url, "logo_license": u.logo_license}
    u.logo_url, u.logo_license, u.logo_updated_at = "", "unverified", datetime.utcnow()
    log_change(db, user, "university_logo", u.id, "delete", before, None)
    db.commit()
    _audit(db, request, user, "university.logo_remove", "university", u.id, u.name)
    return univ_admin(u)


class ExternalIdIn(BaseModel):
    provider: str = Field("academyinfo", min_length=1, max_length=30)
    external_id: str = Field(min_length=1, max_length=40)
    note: str = Field("", max_length=200)


@router.get("/admin/universities/{university_id}/external-ids")
def admin_external_ids(university_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(UniversityExternalId).filter(UniversityExternalId.university_id == university_id).all()
    return [{"id": r.id, "provider": r.provider, "external_id": r.external_id, "note": r.note or "",
             "created_at": r.created_at} for r in rows]


@router.post("/admin/universities/{university_id}/external-ids")
def admin_add_external_id(university_id: int, payload: ExternalIdIn, request: Request,
                          db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """옛 코드·다른 출처 코드를 같은 대학에 잇는다(명칭 변경·통폐합·외부 ID 변경)."""
    u = db.get(University, university_id)
    if not u:
        raise HTTPException(status_code=404, detail="대학을 찾을 수 없습니다.")
    ext = payload.external_id.strip()
    other = db.query(University).filter(University.external_id == ext, University.id != u.id).first()
    dup = db.query(UniversityExternalId).filter(UniversityExternalId.provider == payload.provider,
                                                UniversityExternalId.external_id == ext).first()
    if other or dup:
        raise HTTPException(status_code=409, detail="이 외부 ID는 이미 다른 대학(또는 같은 매핑)에 쓰이고 있습니다.")
    row = UniversityExternalId(university_id=u.id, provider=payload.provider.strip(), external_id=ext,
                               note=payload.note.strip())
    db.add(row)
    db.flush()
    log_change(db, user, "university_external_id", u.id, "create", None,
               {"provider": row.provider, "external_id": ext, "note": row.note})
    db.commit()
    _audit(db, request, user, "university.external_id", "university", u.id, ext)
    return {"id": row.id, "provider": row.provider, "external_id": ext, "note": row.note}


@router.delete("/admin/university-external-ids/{row_id}")
def admin_delete_external_id(row_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = db.get(UniversityExternalId, row_id)
    if not row:
        raise HTTPException(status_code=404, detail="매핑을 찾을 수 없습니다.")
    log_change(db, user, "university_external_id", row.university_id, "delete",
               {"provider": row.provider, "external_id": row.external_id}, None)
    db.delete(row)
    db.commit()
    return {"ok": True}


# ── CSV/엑셀 가져오기 공통 ─────────────────────────────────────
def _read_table(file: UploadFile, data: bytes) -> List[List[str]]:
    name = (file.filename or "").lower()
    try:
        if name.endswith(".csv"):
            return adm.read_csv(data)
        if name.endswith(".xlsx"):
            return adm.read_xlsx(data)
    except (ValueError, ET.ParseError) as exc:
        raise HTTPException(status_code=422, detail=str(exc) or "파일을 읽을 수 없습니다.")
    raise HTTPException(status_code=422, detail="CSV(.csv) 또는 엑셀(.xlsx) 파일만 올릴 수 있습니다.")


def _rows(table: List[List[str]], columns: Dict[str, Tuple[str, ...]], required: Tuple[str, ...]):
    """첫 줄(머리글)로 열을 찾는다. 빠진 필수 열이 있으면 바로 알려 준다."""
    if not table:
        raise HTTPException(status_code=422, detail="빈 파일입니다.")
    header = [adm._squash(h) for h in table[0]]
    idx = {}
    for key, names in columns.items():
        for n in names:
            if adm._squash(n) in header:
                idx[key] = header.index(adm._squash(n))
                break
    missing = [columns[k][0] for k in required if k not in idx]
    if missing:
        raise HTTPException(status_code=422, detail=f"필수 열이 없습니다: {', '.join(missing)}")
    out = []
    for i, r in enumerate(table[1:], start=2):
        if not any(str(c).strip() for c in r):
            continue
        out.append((i, {k: (r[j].strip() if j < len(r) else "") for k, j in idx.items()}))
    if len(out) > adm.IMPORT_MAX_ROWS:
        raise HTTPException(status_code=422, detail=f"한 번에 {adm.IMPORT_MAX_ROWS:,}행까지 올릴 수 있습니다.")
    return out


async def _file_bytes(file: UploadFile) -> bytes:
    data = await file.read(adm.IMPORT_MAX_BYTES + 1)
    if len(data) > adm.IMPORT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="파일은 2MB 까지 올릴 수 있습니다.")
    return data


UNIV_COLUMNS = {
    "name": ("대학명", "name", "학교명"),
    "external_id": ("외부ID", "external_id", "학교코드", "대학코드"),
    "university_type": ("대학유형", "university_type", "학교유형", "학교종류"),
    "founding_type": ("설립유형", "founding_type", "설립구분"),
    "region": ("지역", "region", "시도"),
    "address": ("주소", "address", "소재지"),
    "homepage": ("홈페이지", "homepage", "url"),
    "status": ("상태", "status", "학교상태"),
    "sido": ("시도", "sido", "소재시도"),
    "campus_type": ("캠퍼스구분", "campus_type", "본분교"),
    "parent": ("본교", "parent", "본교ID", "본교외부ID"),
    "institution_type": ("세부유형", "institution_type", "학교구분"),
    "aliases": ("별칭", "aliases", "옛이름"),
}
CAMPUS_ALIAS = {"본교": "main", "main": "main", "": "main", "분교": "branch", "branch": "branch",
                "캠퍼스": "campus", "제2캠퍼스": "campus", "campus": "campus"}


@router.post("/admin/universities/import")
async def admin_import_universities(
    request: Request,
    file: UploadFile = File(...),
    commit: bool = Query(False),
    source_note: str = Query("", max_length=200, description="파일 출처(예: 대학알리미 공개자료 2026-10 내려받기)"),
    db: Session = Depends(get_db), user: User = Depends(require_admin),
):
    """대학 목록 CSV. 먼저 검사(commit=false), 확인 후 같은 파일로 반영(commit=true).
    외부 ID → 같은 이름 순서로 기존 대학을 찾아 갱신하고, 없으면 새로 만든다.
    로고·활성 여부는 건드리지 않는다. 한 줄이라도 틀리면 아무것도 반영하지 않는다."""
    table = _read_table(file, await _file_bytes(file))
    rows = _rows(table, UNIV_COLUMNS, ("name", "university_type"))
    errors, plan, seen = [], [], {}
    for n, r in rows:
        errs = []
        name = clean_name(r.get("name"))
        if len(name) < 2:
            errs.append("대학명 누락")
        utype = type_code(r.get("university_type"))
        if not utype:
            errs.append(f"대학 유형을 알 수 없음: {r.get('university_type')}")
        sido = sido_of(r.get("sido")) or sido_of(r.get("address"))
        region = region_code(r.get("region"), r.get("address")) or (region_code(sido) if sido else None)
        if not region:
            errs.append("지역을 알 수 없음(지역·시도 열 또는 시·도로 시작하는 주소)")
        ctype = CAMPUS_ALIAS.get(str(r.get("campus_type") or "").strip().lower())
        if ctype is None:
            errs.append(f"캠퍼스 구분을 알 수 없음: {r.get('campus_type')} (본교/분교/캠퍼스)")
        parent = None
        if ctype in ("branch", "campus"):
            parent = find_university(db, r.get("parent"))
            if not parent or parent.campus_type != "main":
                errs.append(f"본교를 찾을 수 없음: {r.get('parent') or '(비어 있음)'} — 본교를 먼저 등록하세요")
        try:
            home = safe_url(r.get("homepage"))
        except HTTPException as e:
            errs.append(e.detail)
            home = ""
        ext = (r.get("external_id") or "").strip()[:40]
        k = ext or name_key(name)
        if k in seen:
            errs.append(f"파일 안에서 {seen[k]}행과 겹칩니다")
        seen[k] = n
        if errs:
            errors.append({"row": n, "messages": errs})
            continue
        u = (db.query(University).filter(University.external_id == ext).first() if ext else None) \
            or db.query(University).filter(University.name_key == name_key(name)).first()
        if u and ext and u.external_id and u.external_id != ext:
            errors.append({"row": n, "messages": [f"같은 이름의 대학({u.name})이 다른 외부 ID({u.external_id})로 있습니다"]})
            continue
        plan.append((u, {"name": name, "name_key": name_key(name), "external_id": ext or (u.external_id if u else None),
                         "university_type": utype, "founding_type": (r.get("founding_type") or "")[:20],
                         "region": region, "sido": sido, "address": (r.get("address") or "")[:200],
                         "homepage": home, "status": (r.get("status") or "")[:30],
                         "campus_type": ctype or "main", "parent_id": parent.id if parent else None,
                         "institution_type": institution_type_of(r.get("institution_type") or r.get("university_type"), utype),
                         "aliases": (r.get("aliases") or "")[:300]}))
    report = {"total": len(rows), "valid": len(plan), "error_count": len(errors), "errors": errors[:200],
              "to_create": sum(1 for u, _ in plan if u is None),
              "to_update": sum(1 for u, _ in plan if u is not None),
              "preview": [v for _, v in plan[:20]], "committed": False}
    if not commit:
        return report
    if errors:
        raise HTTPException(status_code=422, detail=f"오류가 있는 행이 {len(errors)}개 있습니다. 고친 뒤 다시 올려 주세요.")
    try:
        for u, v in plan:
            if u is None:
                u = University(source="csv", logo_license="unverified", is_active=True, **v)
                db.add(u)
                db.flush()
                log_change(db, user, "university", u.id, "import", None, v, source_note)
            else:
                before = univ_admin(u)
                for k, val in v.items():
                    setattr(u, k, val)
                u.updated_at = datetime.utcnow()
                log_change(db, user, "university", u.id, "import", before, v, source_note)
        db.commit()
    except Exception:
        db.rollback()
        raise
    _audit(db, request, user, "university.import", "university", "",
           f"{report['to_create']}건 추가 {report['to_update']}건 갱신 {source_note}")
    report["committed"] = True
    return report


# ══════════════════════════════════════════════════════════════
#  관리자 — 공시 지표
# ══════════════════════════════════════════════════════════════
METRIC_COLUMNS = {
    "university": ("대학", "university", "대학명", "대학ID", "외부ID"),
    "code": ("지표코드", "code"),
    "name": ("지표명", "name"),
    "value": ("값", "value", "지표값"),
    "unit": ("단위", "unit"),
    "base_year": ("기준연도", "base_year", "연도"),
    "disclosure_year": ("공시연도", "disclosure_year"),
    "source": ("출처", "source"),
    "source_url": ("출처URL", "source_url"),
}


def find_university(db: Session, ref: str) -> Optional[University]:
    """CSV 의 대학 칸 — #id, 외부 ID, 대학명(정확히 같은 이름) 순서로 찾는다."""
    ref = (ref or "").strip()
    if not ref:
        return None
    if ref.startswith("#") and ref[1:].isdigit():
        return db.get(University, int(ref[1:]))
    u = db.query(University).filter(University.external_id == ref).first()
    if u is None:
        m = db.query(UniversityExternalId).filter(UniversityExternalId.external_id == ref).first()
        u = db.get(University, m.university_id) if m else None
    return u or db.query(University).filter(University.name_key == name_key(ref)).first()


def _float(v) -> Optional[float]:
    try:
        f = float(str(v).replace(",", "").strip())
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


@router.post("/admin/university-metrics/import")
async def admin_import_metrics(
    request: Request,
    file: UploadFile = File(...),
    commit: bool = Query(False),
    verified: bool = Query(False, description="원본과 대조를 마쳤으면 '검증됨'으로 넣는다"),
    db: Session = Depends(get_db), user: User = Depends(require_admin),
):
    """공시 지표 CSV. 출처·기준 연도·단위를 반드시 함께 받는다. 같은 대학·지표·연도·출처는 갱신."""
    table = _read_table(file, await _file_bytes(file))
    rows = _rows(table, METRIC_COLUMNS, ("university", "code", "name", "value", "base_year", "source"))
    errors, plan, seen = [], [], {}
    for n, r in rows:
        errs = []
        u = find_university(db, r.get("university"))
        if not u:
            errs.append(f"대학을 찾을 수 없음: {r.get('university')}")
        code = (r.get("code") or "").strip()[:40]
        if not code:
            errs.append("지표코드 누락")
        val = _float(r.get("value"))
        if val is None:
            errs.append(f"값이 숫자가 아님: {r.get('value')}")
        year = adm._to_int(r.get("base_year"))
        if not year or year < 2000 or year > datetime.utcnow().year + 1:
            errs.append(f"기준연도 오류: {r.get('base_year')}")
        src = (r.get("source") or "").strip()[:120]
        if not src:
            errs.append("출처 누락")
        try:
            surl = safe_url(r.get("source_url"))
        except HTTPException as e:
            errs.append(e.detail)
            surl = ""
        key = (u.id if u else 0, code, year, src)
        if key in seen:
            errs.append(f"파일 안에서 {seen[key]}행과 겹칩니다")
        seen[key] = n
        if errs:
            errors.append({"row": n, "messages": errs})
            continue
        dyear = adm._to_int(r.get("disclosure_year")) if (r.get("disclosure_year") or "").strip() else None
        plan.append({"university_id": u.id, "university_name": u.name, "code": code,
                     "name": (r.get("name") or code)[:80], "value": val, "unit": (r.get("unit") or "")[:20].strip(),
                     "base_year": year, "disclosure_year": dyear, "source": src, "source_url": surl})
    report = {"total": len(rows), "valid": len(plan), "error_count": len(errors),
              "errors": errors[:200], "preview": plan[:20], "committed": False}
    if not commit:
        return report
    if errors:
        raise HTTPException(status_code=422, detail=f"오류가 있는 행이 {len(errors)}개 있습니다.")
    now = datetime.utcnow()
    try:
        for p in plan:
            p = {k: v for k, v in p.items() if k != "university_name"}
            m = db.query(UniversityMetric).filter(
                UniversityMetric.university_id == p["university_id"], UniversityMetric.code == p["code"],
                UniversityMetric.base_year == p["base_year"], UniversityMetric.source == p["source"]).first()
            before = metric_out(m, True) if m else None
            if m is None:
                m = UniversityMetric(**p)
                db.add(m)
            else:
                for k, v in p.items():
                    setattr(m, k, v)
            m.collected_at = now
            m.verify_status = "verified" if verified else "unverified"
            db.flush()
            log_change(db, user, "university_metric", m.id, "import", before, metric_out(m, True))
        db.commit()
    except Exception:
        db.rollback()
        raise
    _audit(db, request, user, "university.metric_import", "university_metric", "", f"{len(plan)}건")
    report["committed"] = True
    return report


class VerifyIn(BaseModel):
    verify_status: str


@router.put("/admin/university-metrics/{metric_id}")
def admin_verify_metric(metric_id: int, payload: VerifyIn, db: Session = Depends(get_db),
                        user: User = Depends(require_admin)):
    m = db.get(UniversityMetric, metric_id)
    if not m:
        raise HTTPException(status_code=404, detail="지표를 찾을 수 없습니다.")
    if payload.verify_status not in VERIFY:
        raise HTTPException(status_code=422, detail="검증 상태가 올바르지 않습니다.")
    before = metric_out(m, True)
    m.verify_status = payload.verify_status
    log_change(db, user, "university_metric", m.id, "update", before, metric_out(m, True))
    db.commit()
    return metric_out(m, True)


@router.delete("/admin/university-metrics/{metric_id}")
def admin_delete_metric(metric_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    m = db.get(UniversityMetric, metric_id)
    if not m:
        raise HTTPException(status_code=404, detail="지표를 찾을 수 없습니다.")
    log_change(db, user, "university_metric", m.id, "delete", metric_out(m, True), None)
    db.delete(m)
    db.commit()
    return {"ok": True}


# ══════════════════════════════════════════════════════════════
#  관리자 — 순위 출처
# ══════════════════════════════════════════════════════════════
class SourceIn(BaseModel):
    provider: str = Field(min_length=1, max_length=80)
    system_name: str = Field(min_length=1, max_length=120)
    scope: str = "domestic"
    scope_region: str = Field("", max_length=40)
    target_desc: str = Field("", max_length=300)
    method_desc: str = Field("", max_length=500)
    homepage: str = Field("", max_length=300)
    delivery: str = "csv"
    license_status: str = "unverified"
    commercial_use: str = "unknown"
    redistribution: str = "unknown"
    attribution: str = Field("", max_length=300)
    license_evidence: str = Field("", max_length=300)
    valid_until: str = Field("", max_length=40)
    memo: str = Field("", max_length=2000)


def _apply_source(s: RankingSource, p: SourceIn) -> None:
    if p.scope not in SCOPES or p.delivery not in DELIVERY or p.license_status not in LICENSE \
            or p.commercial_use not in YES_NO or p.redistribution not in YES_NO:
        raise HTTPException(status_code=422, detail="순위 출처 항목 값이 올바르지 않습니다.")
    if p.license_status == "verified" and not p.license_evidence.strip():
        raise HTTPException(status_code=422, detail="라이선스를 '확인됨'으로 두려면 확인 근거(계약·회신 등)를 적어 주세요.")
    if p.scope == "intl_region" and not p.scope_region.strip():
        raise HTTPException(status_code=422, detail="국제 권역 순위는 권역 이름(예: 아시아)을 적어 주세요.")
    for k in ("provider", "system_name", "scope", "scope_region", "target_desc", "method_desc", "delivery",
              "license_status", "commercial_use", "redistribution", "attribution", "license_evidence",
              "valid_until", "memo"):
        setattr(s, k, getattr(p, k).strip() if isinstance(getattr(p, k), str) else getattr(p, k))
    s.homepage = safe_url(p.homepage)


@router.get("/admin/ranking-sources")
def admin_sources(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(RankingSource).order_by(RankingSource.provider, RankingSource.system_name).all()
    counts = dict(db.query(UniversityRanking.source_id, func.count(UniversityRanking.id))
                  .group_by(UniversityRanking.source_id).all())
    return {"items": [{**source_out(s), "ranking_rows": counts.get(s.id, 0)} for s in rows],
            "labels": {"scope": SCOPES, "delivery": DELIVERY, "license": LICENSE, "yes_no": YES_NO}}


@router.post("/admin/ranking-sources")
def admin_create_source(payload: SourceIn, request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_admin)):
    s = RankingSource()
    _apply_source(s, payload)
    db.add(s)
    db.flush()
    log_change(db, user, "ranking_source", s.id, "create", None, source_out(s))
    db.commit()
    _audit(db, request, user, "ranking.source_create", "ranking_source", s.id, s.provider)
    return source_out(s)


@router.put("/admin/ranking-sources/{source_id}")
def admin_update_source(source_id: int, payload: SourceIn, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(RankingSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="순위 출처를 찾을 수 없습니다.")
    before = source_out(s)
    _apply_source(s, payload)
    # 출처 범위(국내·세계)가 바뀌면 그 출처의 순위 행에도 같이 반영한다.
    db.query(UniversityRanking).filter(UniversityRanking.source_id == s.id).update(
        {UniversityRanking.scope: s.scope}, synchronize_session=False)
    log_change(db, user, "ranking_source", s.id, "update", before, source_out(s))
    db.commit()
    _audit(db, request, user, "ranking.source_update", "ranking_source", s.id,
           f"{s.provider} {s.license_status}/{s.commercial_use}/{s.redistribution}")
    return source_out(s)


@router.delete("/admin/ranking-sources/{source_id}")
def admin_delete_source(source_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(RankingSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="순위 출처를 찾을 수 없습니다.")
    if db.query(UniversityRanking.id).filter(UniversityRanking.source_id == s.id).first():
        raise HTTPException(status_code=409, detail="이 출처의 순위가 있어 지울 수 없습니다. 순위를 먼저 지우거나 '사용 불가'로 두세요.")
    log_change(db, user, "ranking_source", s.id, "delete", source_out(s), None)
    db.delete(s)
    db.commit()
    return {"ok": True}


# ══════════════════════════════════════════════════════════════
#  관리자 — 순위 데이터
# ══════════════════════════════════════════════════════════════
class RankingIn(BaseModel):
    university_id: int
    source_id: int
    field: str = "overall"
    field_name: str = Field("종합", max_length=80)
    base_year: int = Field(ge=2000, le=2100)
    rank_text: str = Field(min_length=1, max_length=40)
    total_ranked: Optional[int] = Field(None, ge=1, le=100000)
    source_url: str = Field("", max_length=300)
    verify_status: str = "unverified"
    is_public: bool = False
    reason: str = Field("", max_length=300)


def build_ranking_values(src: RankingSource, field: str, field_name: str, base_year: int,
                         rank_text: str, total: Optional[int]) -> Tuple[Optional[dict], List[str]]:
    errs = []
    parsed, err = parse_rank(rank_text, total)
    if err:
        errs.append(err)
    if field not in FIELDS:
        errs.append("순위 분야(종합·계열별)가 올바르지 않습니다")
    if total is not None and parsed and parsed["rank_max"] > total:
        errs.append(f"순위({rank_text})가 평가 대상 수({total})보다 큽니다")
    if errs:
        return None, errs
    pmin, pmax = percentile(parsed["rank_min"], parsed["rank_max"], total)
    return {"scope": src.scope, "field": field,
            "field_name": (field_name or FIELDS[field]).strip()[:80] or "종합",
            "base_year": base_year, "rank_text": " ".join(str(rank_text).split())[:40],
            "total_ranked": total, "percentile_min": pmin, "percentile_max": pmax, **parsed}, []


def _check_publish(r: UniversityRanking, src: RankingSource) -> None:
    if r.is_public and not source_publishable(src):
        raise HTTPException(status_code=422, detail="이 출처는 라이선스·상업적 이용·재배포가 모두 확인되지 않아 공개할 수 없습니다.")
    if r.is_public and r.verify_status != "verified":
        raise HTTPException(status_code=422, detail="검증된 순위만 공개할 수 있습니다. 원본과 대조한 뒤 '검증됨'으로 바꿔 주세요.")


@router.get("/admin/rankings")
def admin_rankings(
    source_id: Optional[int] = Query(None), base_year: Optional[int] = Query(None),
    q: str = Query("", max_length=60), status: str = Query("", pattern="^(|public|hidden|unverified)$"),
    page: int = Query(1, ge=1, le=10000), size: int = Query(50, ge=1, le=PAGE_MAX),
    db: Session = Depends(get_db), user: User = Depends(require_admin),
):
    query = (db.query(UniversityRanking, RankingSource, University)
             .join(RankingSource, RankingSource.id == UniversityRanking.source_id)
             .join(University, University.id == UniversityRanking.university_id))
    if source_id:
        query = query.filter(UniversityRanking.source_id == source_id)
    if base_year:
        query = query.filter(UniversityRanking.base_year == base_year)
    if q.strip():
        query = query.filter(University.name.contains(clean_name(q)))
    if status == "public":
        query = query.filter(UniversityRanking.is_public.is_(True))
    elif status == "hidden":
        query = query.filter(UniversityRanking.is_public.is_(False))
    elif status == "unverified":
        query = query.filter(UniversityRanking.verify_status != "verified")
    total = query.count()
    rows = (query.order_by(UniversityRanking.base_year.desc(), RankingSource.provider,
                           UniversityRanking.rank_min)
            .offset((page - 1) * size).limit(size).all())
    return {"total": total, "page": page, "size": size,
            "items": [{**ranking_out(r, s, True), "university_name": u.name} for r, s, u in rows]}


@router.post("/admin/rankings")
def admin_create_ranking(payload: RankingIn, request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_admin)):
    src = db.get(RankingSource, payload.source_id)
    u = db.get(University, payload.university_id)
    if not src or not u:
        raise HTTPException(status_code=404, detail="대학 또는 순위 출처를 찾을 수 없습니다.")
    if src.license_status == "rejected":
        raise HTTPException(status_code=422, detail="'사용 불가' 출처에는 순위를 넣을 수 없습니다.")
    vals, errs = build_ranking_values(src, payload.field, payload.field_name, payload.base_year,
                                      payload.rank_text, payload.total_ranked)
    if errs:
        raise HTTPException(status_code=422, detail=" / ".join(errs))
    if payload.verify_status not in VERIFY:
        raise HTTPException(status_code=422, detail="검증 상태가 올바르지 않습니다.")
    if db.query(UniversityRanking.id).filter(
            UniversityRanking.university_id == u.id, UniversityRanking.source_id == src.id,
            UniversityRanking.field_name == vals["field_name"],
            UniversityRanking.base_year == vals["base_year"]).first():
        raise HTTPException(status_code=409, detail="같은 대학·출처·분야·연도의 순위가 이미 있습니다. 그 행을 고쳐 주세요.")
    r = UniversityRanking(university_id=u.id, source_id=src.id, source_url=safe_url(payload.source_url),
                          verify_status=payload.verify_status, is_public=payload.is_public, **vals)
    _check_publish(r, src)
    db.add(r)
    db.flush()
    log_change(db, user, "ranking", r.id, "create", None, ranking_out(r, src, True), payload.reason)
    db.commit()
    _audit(db, request, user, "ranking.create", "ranking", r.id, f"{u.name} {r.rank_text}")
    return ranking_out(r, src, True)


@router.put("/admin/rankings/{ranking_id}")
def admin_update_ranking(ranking_id: int, payload: RankingIn, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(UniversityRanking, ranking_id)
    if not r:
        raise HTTPException(status_code=404, detail="순위를 찾을 수 없습니다.")
    src = db.get(RankingSource, payload.source_id)
    if not src or not db.get(University, payload.university_id):
        raise HTTPException(status_code=404, detail="대학 또는 순위 출처를 찾을 수 없습니다.")
    vals, errs = build_ranking_values(src, payload.field, payload.field_name, payload.base_year,
                                      payload.rank_text, payload.total_ranked)
    if errs:
        raise HTTPException(status_code=422, detail=" / ".join(errs))
    if payload.verify_status not in VERIFY:
        raise HTTPException(status_code=422, detail="검증 상태가 올바르지 않습니다.")
    clash = db.query(UniversityRanking.id).filter(
        UniversityRanking.id != r.id, UniversityRanking.university_id == payload.university_id,
        UniversityRanking.source_id == src.id, UniversityRanking.field_name == vals["field_name"],
        UniversityRanking.base_year == vals["base_year"]).first()
    if clash:
        raise HTTPException(status_code=409, detail="같은 대학·출처·분야·연도의 순위가 이미 있습니다.")
    before = ranking_out(r, r.source, True)
    for k, v in vals.items():
        setattr(r, k, v)
    r.university_id, r.source_id = payload.university_id, src.id
    r.source_url = safe_url(payload.source_url)
    r.verify_status, r.is_public = payload.verify_status, payload.is_public
    _check_publish(r, src)
    r.updated_at = datetime.utcnow()
    log_change(db, user, "ranking", r.id, "update", before, ranking_out(r, src, True), payload.reason)
    db.commit()
    _audit(db, request, user, "ranking.update", "ranking", r.id, f"{r.rank_text} public={r.is_public}")
    return ranking_out(r, src, True)


class PublishIn(BaseModel):
    is_public: bool
    verify_status: Optional[str] = None


@router.post("/admin/rankings/{ranking_id}/publish")
def admin_publish_ranking(ranking_id: int, payload: PublishIn, request: Request,
                          db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(UniversityRanking, ranking_id)
    if not r:
        raise HTTPException(status_code=404, detail="순위를 찾을 수 없습니다.")
    before = ranking_out(r, r.source, True)
    if payload.verify_status:
        if payload.verify_status not in VERIFY:
            raise HTTPException(status_code=422, detail="검증 상태가 올바르지 않습니다.")
        r.verify_status = payload.verify_status
    r.is_public = payload.is_public
    _check_publish(r, r.source)
    log_change(db, user, "ranking", r.id, "publish" if r.is_public else "hide", before, ranking_out(r, r.source, True))
    db.commit()
    _audit(db, request, user, "ranking.publish", "ranking", r.id, f"public={r.is_public}")
    return ranking_out(r, r.source, True)


@router.delete("/admin/rankings/{ranking_id}")
def admin_delete_ranking(ranking_id: int, request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_admin)):
    r = db.get(UniversityRanking, ranking_id)
    if not r:
        raise HTTPException(status_code=404, detail="순위를 찾을 수 없습니다.")
    log_change(db, user, "ranking", r.id, "delete", ranking_out(r, r.source, True), None)
    db.delete(r)
    db.commit()
    _audit(db, request, user, "ranking.delete", "ranking", ranking_id, "")
    return {"ok": True}


RANK_COLUMNS = {
    "university": ("대학", "university", "대학명", "대학ID", "외부ID"),
    "rank": ("순위", "rank", "rank_text"),
    "base_year": ("기준연도", "base_year", "연도"),
    "total_ranked": ("평가대상수", "total_ranked", "평가대상대학수"),
    "field": ("분야구분", "field"),
    "field_name": ("분야명", "field_name", "분야"),
    "source_url": ("출처URL", "source_url"),
}


@router.post("/admin/rankings/import")
async def admin_import_rankings(
    request: Request,
    source_id: int = Query(...),
    file: UploadFile = File(...),
    commit: bool = Query(False),
    verified: bool = Query(False, description="원본과 대조를 마쳤으면 '검증됨'"),
    publish: bool = Query(False, description="검증됨 + 공개 가능한 출처일 때만 공개"),
    db: Session = Depends(get_db), user: User = Depends(require_admin),
):
    """순위 CSV — 사용 권한이 확인된 출처로만 가져온다. 전체를 먼저 검사하고, 한 줄이라도
    틀리면 아무것도 반영하지 않는다. 같은 대학·분야·연도가 이미 있으면 바꾸기 전 값을
    변경 이력(data_change_logs)에 남기고 갱신한다."""
    src = db.get(RankingSource, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="순위 출처를 찾을 수 없습니다.")
    if not source_publishable(src):
        raise HTTPException(status_code=422, detail="라이선스·상업적 이용·재배포가 모두 확인된 출처만 CSV로 가져올 수 있습니다. 출처 정보를 먼저 확인해 주세요.")
    if publish and not verified:
        raise HTTPException(status_code=422, detail="공개하려면 '원본 대조 완료(검증됨)'도 함께 선택해 주세요.")
    table = _read_table(file, await _file_bytes(file))
    rows = _rows(table, RANK_COLUMNS, ("university", "rank", "base_year"))
    errors, plan, seen = [], [], {}
    for n, r in rows:
        errs = []
        u = find_university(db, r.get("university"))
        if not u:
            errs.append(f"대학을 찾을 수 없음: {r.get('university')} (대학 목록에 먼저 등록)")
        year = adm._to_int(r.get("base_year"))
        if not year or year < 2000 or year > datetime.utcnow().year + 1:
            errs.append(f"기준연도 오류: {r.get('base_year')}")
        total = adm._to_int(r.get("total_ranked")) if (r.get("total_ranked") or "").strip() else None
        if total is not None and total < 1:
            errs.append("평가 대상 수 오류")
        field = (r.get("field") or "overall").strip().lower()
        field = {"종합": "overall", "계열별": "subject", "분야별": "subject"}.get(field, field)
        vals, verrs = build_ranking_values(src, field, r.get("field_name") or "", year or 0,
                                           r.get("rank"), total) if not errs else (None, [])
        errs += verrs
        try:
            surl = safe_url(r.get("source_url"))
        except HTTPException as e:
            errs.append(e.detail)
            surl = ""
        if not errs:
            key = (u.id, vals["field_name"], year)
            if key in seen:
                errs.append(f"파일 안에서 {seen[key]}행과 겹칩니다(같은 대학·분야·연도)")
            seen[key] = n
        if errs:
            errors.append({"row": n, "messages": errs})
            continue
        exist = db.query(UniversityRanking).filter(
            UniversityRanking.university_id == u.id, UniversityRanking.source_id == src.id,
            UniversityRanking.field_name == vals["field_name"], UniversityRanking.base_year == year).first()
        plan.append((exist, u, {**vals, "source_url": surl}))
    report = {"total": len(rows), "valid": len(plan), "error_count": len(errors), "errors": errors[:200],
              "to_create": sum(1 for e, _, _ in plan if e is None),
              "to_update": sum(1 for e, _, _ in plan if e is not None),
              "without_total": sum(1 for _, _, v in plan if v["total_ranked"] is None),
              "preview": [{"university_name": u.name, **{k: v[k] for k in (
                  "field_name", "base_year", "rank_text", "rank_min", "rank_max", "total_ranked",
                  "percentile_min", "percentile_max")},
                  "percentile_label": pct_label(v["percentile_min"], v["percentile_max"]),
                  "update": e is not None} for e, u, v in plan[:30]],
              "source": source_out(src), "committed": False}
    if not commit:
        return report
    if errors:
        raise HTTPException(status_code=422, detail=f"오류가 있는 행이 {len(errors)}개 있습니다. 고친 뒤 다시 올려 주세요.")
    try:
        for exist, u, v in plan:
            r = exist or UniversityRanking(university_id=u.id, source_id=src.id)
            before = ranking_out(exist, src, True) if exist else None
            for k, val in v.items():
                setattr(r, k, val)
            r.verify_status = "verified" if verified else "unverified"
            r.is_public = bool(publish and verified)
            if exist is None:
                db.add(r)
            db.flush()
            log_change(db, user, "ranking", r.id, "import", before, ranking_out(r, src, True),
                       f"CSV {file.filename or ''}")
        db.commit()
    except Exception:
        db.rollback()
        raise
    _audit(db, request, user, "ranking.import", "ranking_source", src.id,
           f"{report['to_create']}건 추가 {report['to_update']}건 갱신")
    report["committed"] = True
    return report


# ══════════════════════════════════════════════════════════════
#  관리자 — 대학 등록 요청
# ══════════════════════════════════════════════════════════════
@router.get("/admin/university-requests")
def admin_requests(status: str = Query("pending", pattern="^(|pending|approved|rejected)$"),
                   db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.query(UniversityRequest, School.name).join(School, School.id == UniversityRequest.school_id)
    if status:
        q = q.filter(UniversityRequest.status == status)
    rows = q.order_by(UniversityRequest.created_at.desc()).limit(200).all()
    return [request_out(r, sname) for r, sname in rows]


class RequestDecisionIn(BaseModel):
    approve: bool
    university_id: Optional[int] = None    # 이미 있는 대학에 잇는다(없으면 요청 내용으로 새로 만든다)
    note: str = Field("", max_length=300)


@router.post("/admin/university-requests/{request_id}")
def admin_decide_request(request_id: int, payload: RequestDecisionIn, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(UniversityRequest, request_id)
    if not r:
        raise HTTPException(status_code=404, detail="요청을 찾을 수 없습니다.")
    if r.status != "pending":
        raise HTTPException(status_code=409, detail="이미 처리한 요청입니다.")
    linked = 0
    if payload.approve:
        if payload.university_id:
            u = db.get(University, payload.university_id)
            if not u:
                raise HTTPException(status_code=404, detail="연결할 대학을 찾을 수 없습니다.")
        else:
            if not r.university_type or not r.region:
                raise HTTPException(status_code=422, detail="요청에 대학 유형·지역이 없습니다. 대학을 먼저 만들고 그 대학으로 연결해 주세요.")
            _dup_check(db, r.name, "")
            u = University(name=r.name, name_key=name_key(r.name), university_type=r.university_type,
                           region=r.region, homepage=r.homepage or "", source="manual")
            db.add(u)
            db.flush()
            log_change(db, user, "university", u.id, "create", None, univ_admin(u), f"학교 요청 #{r.id}")
        # 그 학교가 같은 이름으로 적어 둔, 아직 연결 안 된 진학 행을 잇는다.
        for rec in db.query(AdmissionRecord).filter(AdmissionRecord.school_id == r.school_id,
                                                    AdmissionRecord.university_id.is_(None)).all():
            if name_key(rec.university_name) == name_key(r.name):
                rec.university_id = u.id
                linked += 1
        r.university_id = u.id
    r.status = "approved" if payload.approve else "rejected"
    r.handled_by, r.handled_at, r.handled_note = user.id, datetime.utcnow(), payload.note.strip()
    log_change(db, user, "university_request", r.id, r.status, None,
               {"university_id": r.university_id, "linked_records": linked}, payload.note, r.school_id)
    db.commit()
    _audit(db, request, user, "university.request", "university_request", r.id, r.status)
    return {**request_out(r), "linked_records": linked}


# ══════════════════════════════════════════════════════════════
#  관리자 — 학교 진학 실적 검토
# ══════════════════════════════════════════════════════════════
def change_out(c: DataChangeLog) -> dict:
    return {"id": c.id, "actor_role": c.actor_role, "entity": c.entity, "entity_id": c.entity_id,
            "action": c.action, "before": c.before, "after": c.after, "reason": c.reason,
            "school_id": c.school_id, "created_at": c.created_at}


@router.get("/admin/admission-review")
def admin_admission_review(q: str = Query("", max_length=60), db: Session = Depends(get_db),
                           user: User = Depends(require_admin)):
    """진학 실적을 넣은 학교 목록 — 공개 상태·관리자 보류·대학 미연결 행·경고를 한눈에."""
    sids = {r[0] for r in db.query(AdmissionStat.school_id).distinct()} | \
           {r[0] for r in db.query(AdmissionRecord.school_id).distinct()}
    if not sids:
        return []
    sq = db.query(School).filter(School.id.in_(sids))
    if q.strip():
        sq = sq.filter(School.name.contains(q.strip()))
    rec = {sid: (n, rows, unl) for sid, n, rows, unl in db.query(
        AdmissionRecord.school_id, func.sum(AdmissionRecord.student_count), func.count(AdmissionRecord.id),
        func.sum(case((AdmissionRecord.university_id.is_(None), 1), else_=0)),
    ).filter(AdmissionRecord.school_id.in_(sids)).group_by(AdmissionRecord.school_id).all()}
    out = []
    for s in sq.order_by(School.name).all():
        st = adm.get_setting(db, s.id)
        years = [y for (y,) in db.query(AdmissionStat.year).filter(AdmissionStat.school_id == s.id)
                 .order_by(AdmissionStat.year.desc()).all()]
        n, rows, unl = rec.get(s.id, (0, 0, 0))
        out.append({"school_id": s.id, "school_name": s.name, "region": s.region,
                    "has_perk": adm.has_perk(db, s),
                    "visibility": st.visibility, "visibility_label": adm.VISIBILITY.get(st.visibility, ""),
                    "admin_hold": bool(st.admin_hold), "admin_hold_reason": st.admin_hold_reason or "",
                    "admin_reviewed_at": st.admin_reviewed_at,
                    "years": years, "record_rows": int(rows or 0), "record_total": int(n or 0),
                    "unlinked_rows": int(unl or 0),
                    "public_now": bool(st.visibility != "PRIVATE" and not st.admin_hold
                                       and adm.has_perk(db, s) and years)})
    return out


@router.get("/admin/admission-review/{school_id}")
def admin_admission_review_detail(school_id: int, db: Session = Depends(get_db),
                                  user: User = Depends(require_admin)):
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    st = adm.get_setting(db, s.id)
    stats = db.query(AdmissionStat).filter(AdmissionStat.school_id == s.id).order_by(AdmissionStat.year.desc()).all()
    recs = (db.query(AdmissionRecord).filter(AdmissionRecord.school_id == s.id)
            .order_by(AdmissionRecord.year.desc(), AdmissionRecord.student_count.desc()).limit(1000).all())
    warnings = []
    for x in stats:
        so = adm.stat_out(x)
        for w in stat_warnings(so):
            warnings.append(f"{x.year}년: {w}")
        rsum = sum(r.student_count for r in recs if r.year == x.year)
        if rsum > so["admission_count"]:
            warnings.append(f"{x.year}년: 대학별 입력 합계({rsum}명) > 기본 통계 진학자({so['admission_count']}명)")
    logs = (db.query(DataChangeLog).filter(DataChangeLog.school_id == s.id)
            .order_by(DataChangeLog.created_at.desc()).limit(50).all())
    return {"school": {"id": s.id, "name": s.name},
            "settings": {**adm.settings_out(s, st), "admin_hold": bool(st.admin_hold),
                         "admin_hold_reason": st.admin_hold_reason or "",
                         "admin_reviewed_at": st.admin_reviewed_at},
            "has_perk": adm.has_perk(db, s),
            "stats": [adm.stat_out(x) for x in stats],
            "records": [adm.record_out(r) for r in recs],
            "warnings": warnings,
            "changes": [change_out(c) for c in logs]}


class HoldIn(BaseModel):
    hold: bool
    reason: str = Field("", max_length=300)


@router.post("/admin/admission-review/{school_id}/hold")
def admin_admission_hold(school_id: int, payload: HoldIn, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """관리자 보류(반려). 보류 중에는 공개 범위와 상관없이 학교 밖에 나가지 않는다."""
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    if payload.hold and not payload.reason.strip():
        raise HTTPException(status_code=422, detail="보류 사유를 적어 주세요. 학교 화면에 그대로 보입니다.")
    row = db.get(AdmissionSetting, s.id)
    if row is None:
        row = AdmissionSetting(school_id=s.id, visibility="PRIVATE", school_type="", small_count_threshold=0)
        db.add(row)
    before = {"admin_hold": bool(row.admin_hold), "reason": row.admin_hold_reason or ""}
    row.admin_hold = payload.hold
    row.admin_hold_reason = payload.reason.strip() if payload.hold else ""
    row.admin_reviewed_at = datetime.utcnow()
    log_change(db, user, "admission_setting", s.id, "hold" if payload.hold else "release", before,
               {"admin_hold": payload.hold, "reason": row.admin_hold_reason}, payload.reason, s.id)
    db.commit()
    _audit(db, request, user, "admission.hold" if payload.hold else "admission.release", "school", s.id,
           payload.reason)
    return {"ok": True, "admin_hold": row.admin_hold, "admin_hold_reason": row.admin_hold_reason}


def stat_warnings(so: dict) -> List[str]:
    """저장은 막지 않되 담당자가 다시 볼 만한 것. 진로 구분이 겹칠 수 있어(진학 후 취업 등)
    '취업+진학 ≤ 졸업생'을 강제하지 않고 경고로만 알린다."""
    g = so["total_graduates"]
    out = []
    total = so["admission_count"] + so["employment_count"] + so["other_count"]
    if g and total > g:
        out.append(f"취업·진학·기타 합계({total}명)가 졸업생 수({g}명)보다 많습니다. 한 학생을 두 진로에 "
                   "모두 센 것이 아닌지, 집계 기준이 같은지 확인해 주세요.")
    if g and total < g:
        out.append(f"취업·진학·기타 합계({total}명)가 졸업생 수({g}명)보다 적습니다. 나머지 {g - total}명은 "
                   "'미입력'으로 표시됩니다.")
    return out


# ══════════════════════════════════════════════════════════════
#  외부 API — 대학알리미 대학 기본 정보(공공데이터포털)
# ══════════════════════════════════════════════════════════════
# 대학 정보에 쓸 칸. 환경변수 ACADEMYINFO_FIELD_MAP 으로 'API 응답 태그 이름'에 잇는다.
SYNC_FIELDS = ("external_id", "name", "campus", "institution_type", "university_type", "founding_type",
               "region", "address",
               "homepage", "status")


def sync_config() -> dict:
    """동기화 설정 상태. 키 값 자체는 절대 내보내지 않는다."""
    key = os.getenv("ACADEMYINFO_API_KEY", "").strip()
    url = os.getenv("ACADEMYINFO_API_URL", "").strip()
    raw_map = os.getenv("ACADEMYINFO_FIELD_MAP", "").strip()
    fmap, map_error = {}, ""
    if raw_map:
        parsed = parse_kv(raw_map)
        if parsed is None:
            map_error = "ACADEMYINFO_FIELD_MAP 형식이 올바르지 않습니다(예: external_id=schlId,name=schlKrnNm)."
        else:
            fmap = {k: v for k, v in parsed.items() if k in SYNC_FIELDS and v}
    missing = []
    if not key:
        missing.append("ACADEMYINFO_API_KEY")
    if not url:
        missing.append("ACADEMYINFO_API_URL")
    if not ("external_id" in fmap and "name" in fmap):
        missing.append("ACADEMYINFO_FIELD_MAP(external_id·name 필수)")
    if url and not re.match(r"^https://", url):
        missing.append("ACADEMYINFO_API_URL 은 https:// 주소여야 합니다")
    return {"configured": not missing and not map_error, "missing": missing, "map_error": map_error,
            "has_key": bool(key), "url": url, "field_map": fmap,
            "key_param": os.getenv("ACADEMYINFO_KEY_PARAM", "serviceKey").strip() or "serviceKey",
            "page_param": os.getenv("ACADEMYINFO_PAGE_PARAM", "pageNo").strip() or "pageNo",
            "size_param": os.getenv("ACADEMYINFO_SIZE_PARAM", "numOfRows").strip() or "numOfRows",
            "page_size": max(1, min(1000, adm._to_int(os.getenv("ACADEMYINFO_PAGE_SIZE", "100")) or 100)),
            "extra_params": _extra_params()}


def parse_kv(raw: str) -> Optional[Dict[str, str]]:
    """설정 값 읽기. 'a=b,c=d' 형식(권장 — systemd EnvironmentFile 이 큰따옴표를 바꿔 놓지 않는다)과
    JSON 객체 둘 다 받는다. 바깥 따옴표는 벗긴다. 형식이 틀리면 None."""
    t = (raw or "").strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"":
        t = t[1:-1].strip()
    if not t:
        return {}
    if t.startswith("{"):
        try:
            v = json.loads(t)
            return {str(k): str(x) for k, x in v.items()} if isinstance(v, dict) else None
        except ValueError:
            return None
    out = {}
    for part in t.split(","):
        if not part.strip():
            continue
        if "=" not in part:
            return None
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _extra_params() -> dict:
    return parse_kv(os.getenv("ACADEMYINFO_EXTRA_PARAMS", "")) or {}


class SyncError(Exception):
    pass


def _redact(msg: str) -> str:
    key = os.getenv("ACADEMYINFO_API_KEY", "").strip()
    msg = str(msg)
    if key:
        msg = msg.replace(key, "***")
        msg = msg.replace(requests.utils.quote(key, safe=""), "***")
    return re.sub(r"(serviceKey=)[^&\s]+", r"\1***", msg)[:500]


def parse_api_xml(text: str) -> Tuple[List[dict], Optional[int]]:
    """공공데이터포털 게이트웨이 응답(XML). resultCode 가 정상이 아니면 오류.
    항목은 <item> 마다 {태그: 글자}. totalCount 가 있으면 함께 돌려준다."""
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError:
        raise SyncError("응답이 XML 형식이 아닙니다(서비스 키·주소를 확인해 주세요).")
    code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
    msg = (root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg")
           or root.findtext(".//errMsg") or "").strip()
    if code and code not in ("00", "0", "000", "INFO-000"):
        raise SyncError(f"API 오류 {code}: {msg}")
    if root.find(".//cmmMsgHeader") is not None and not root.findall(".//item"):
        raise SyncError(f"API 오류: {msg or '게이트웨이 거부'}")
    items = []
    for it in root.iter("item"):
        items.append({c.tag: (c.text or "").strip() for c in it})
    total = adm._to_int(root.findtext(".//totalCount"))
    return items, total


def _get(session, url: str, params: dict, tries: int = 3) -> str:
    """타임아웃 + 짧은 재시도(연결 오류·5xx). 호출 제한(429)은 바로 멈춘다."""
    last = ""
    for i in range(tries):
        try:
            res = session.get(url, params=params, timeout=(5, 20))
            if res.status_code == 429:
                raise SyncError("호출 제한에 걸렸습니다(429). 잠시 후 다시 시도해 주세요.")
            if res.status_code >= 500:
                last = f"HTTP {res.status_code}"
            elif res.status_code >= 400:
                raise SyncError(f"HTTP {res.status_code} — 주소·키를 확인해 주세요.")
            else:
                res.encoding = res.encoding or "utf-8"
                return res.text
        except requests.RequestException as exc:
            last = _redact(exc)
        time.sleep(1.5 * (i + 1))
    raise SyncError(f"API 서버가 응답하지 않습니다: {last}")


def _sync_values(v: dict, now: datetime) -> Tuple[Optional[dict], str, str]:
    """API 한 항목 → (대학 칸 값, 본교 이름, 캠퍼스 이름). 필수 값이 없으면 (None, 사유, '').

    대학알리미 응답은 본교와 제2캠퍼스의 대학명(schlKrnNm)이 같다. 그래서 본분교 구분(campus,
    예: 본교·제2캠퍼스·분교)이 본교가 아니면 이름 뒤에 '(제2캠퍼스)'를 붙여 따로 두고, 본교에 잇는다."""
    ext, base = v.get("external_id", "")[:40], clean_name(v.get("name"))
    campus = " ".join((v.get("campus") or "").split())
    inst_raw = v.get("institution_type") or v.get("university_type")
    utype = type_code(v.get("university_type")) or type_code(v.get("institution_type"))
    if not utype:
        d = inst_raw or ""
        utype = "JUNIOR_COLLEGE" if "전문" in d else "4_YEAR" if d in ("대학", "교육대학", "산업대학") else "OTHER"
    region = region_code(v.get("region"), v.get("address"))
    if not ext or len(base) < 2 or not region:
        return None, f"건너뜀(필수 값 부족): {base or ext or '?'}", ""
    is_main = campus in ("", "본교")
    # 분교는 대학명에 이미 캠퍼스가 붙어 온다(예: 건국대학교(글로컬)) — 그때는 그대로 쓰고,
    # 같은 이름으로 오는 제2캠퍼스(예: 국립강릉원주대학교)만 '(제2캠퍼스)'를 붙인다.
    has_suffix = bool(re.search(r"\([^()]*\)$", base))
    name = base if (is_main or has_suffix) else clean_name(f"{base}({campus})")
    # 본교를 찾을 이름 — 끝의 괄호(캠퍼스 표기)를 뗀다
    root = re.sub(r"\s*\([^()]*\)$", "", base).strip() if not is_main else base
    hp = v.get("homepage", "")
    if hp and not hp.startswith("http"):
        hp = "http://" + hp
    vals = {"external_id": ext, "name": name, "name_key": name_key(name),
            "institution_type": institution_type_of(inst_raw, utype),
            "university_type": utype, "region": region,
            "sido": sido_of(v.get("region")) or sido_of(v.get("address")),
            "founding_type": v.get("founding_type", "")[:20], "address": v.get("address", "")[:200],
            "status": v.get("status", "")[:30], "synced_at": now,
            "homepage": hp[:300] if re.match(r"^https?://", hp or "") else "",
            "campus_type": "main" if is_main else ("branch" if "분교" in campus else "campus")}
    return vals, base, root


def _find_for_sync(db: Session, ext: str, name: str) -> Tuple[Optional[University], str]:
    u = db.query(University).filter(University.external_id == ext).first()
    if u is None:
        # 옛 ID·바뀐 코드 매핑으로 찾는다(통폐합·명칭 변경)
        mp = db.query(UniversityExternalId).filter(
            UniversityExternalId.provider == "academyinfo", UniversityExternalId.external_id == ext).first()
        u = db.get(University, mp.university_id) if mp else None
    if u is None:
        u = db.query(University).filter(University.name_key == name_key(name)).first()
        if u is not None and u.external_id and u.external_id != ext:
            return None, f"이름이 같은 다른 외부 ID: {name}"
    return u, ""


def run_sync(db: Session, actor: Optional[User] = None, session=None) -> UniversitySyncLog:
    """대학 기본정보 동기화.

    1) 모든 페이지를 먼저 받는다 — 한 페이지라도 실패하면 아무것도 반영하지 않고 '실패'로 남긴다.
    2) 본교부터 반영하고, 제2캠퍼스·분교는 같은 대학명의 본교에 잇는다(parent_id).
    외부 ID → 매핑된 옛 ID → 같은 이름 순서로 기존 대학을 찾아 갱신하고, 없으면 새로 만든다.
    관리자가 정한 로고·활성 여부·별칭은 건드리지 않는다."""
    cfg = sync_config()
    log = UniversitySyncLog(provider="academyinfo", actor_id=actor.id if actor else None)
    if not cfg["configured"]:
        log.status, log.finished_at = "skipped", datetime.utcnow()
        log.message = "설정 필요: " + ", ".join(cfg["missing"] + ([cfg["map_error"]] if cfg["map_error"] else []))
        db.add(log)
        db.commit()
        return log
    running = db.query(UniversitySyncLog).filter(
        UniversitySyncLog.status == "running",
        UniversitySyncLog.started_at > datetime.utcnow() - timedelta(minutes=SYNC_LOCK_MINUTES)).first()
    if running:
        raise HTTPException(status_code=409, detail="이미 동기화가 진행 중입니다. 끝난 뒤 다시 시도해 주세요.")
    db.add(log)
    db.commit()
    session = session or requests.Session()
    fmap, now = cfg["field_map"], datetime.utcnow()
    problems: List[str] = []
    try:
        items: List[dict] = []
        page = 1
        while page <= SYNC_MAX_PAGES:
            params = {cfg["key_param"]: os.getenv("ACADEMYINFO_API_KEY", "").strip(),
                      cfg["page_param"]: page, cfg["size_param"]: cfg["page_size"], **cfg["extra_params"]}
            got, total = parse_api_xml(_get(session, cfg["url"], params))
            items += got
            if not got or (total is not None and page * cfg["page_size"] >= total):
                break
            page += 1
        log.fetched = len(items)
        rows = []
        for it in items:
            vals, base, root = _sync_values({f: (it.get(tag) or "").strip() for f, tag in fmap.items()}, now)
            if vals is None:
                log.failed += 1
                if len(problems) < 20:
                    problems.append(base)
                continue
            rows.append((vals, base, root))
        rows.sort(key=lambda r: r[0]["campus_type"] != "main")      # 본교 먼저
        seen_ext = set()
        for vals, base, root in rows:
            if vals["external_id"] in seen_ext:
                log.failed += 1
                problems.append(f"같은 외부 ID 중복: {vals['name']}")
                continue
            seen_ext.add(vals["external_id"])
            u, why = _find_for_sync(db, vals["external_id"], vals["name"])
            if why:
                log.failed += 1
                problems.append(why)
                continue
            if vals["campus_type"] != "main":
                # 같은 이름의 본교(제2캠퍼스) → 끝 괄호를 뗀 이름의 본교(분교: 건국대학교(글로컬) → 건국대학교)
                parent = None
                for cand in dict.fromkeys((base, root)):
                    parent = db.query(University).filter(University.name_key == name_key(cand),
                                                         University.campus_type == "main",
                                                         University.external_id != vals["external_id"]).first()
                    if parent:
                        break
                if parent is None and root:
                    # 본교 이름에도 지역 괄호가 붙은 경우(예: 가야대학교(김해) ↔ 가야대학교(고령) 제2캠퍼스).
                    # 괄호를 뗀 이름이 같은 본교가 '딱 하나'일 때만 잇는다 — 여럿이면 추측하지 않는다.
                    cands = [x for x in db.query(University).filter(
                        University.name.like(f"{root}(%"), University.campus_type == "main",
                        University.external_id != vals["external_id"]).all()
                        if re.sub(r"\s*\([^()]*\)$", "", x.name).strip() == root]
                    if len(cands) == 1:
                        parent = cands[0]
                if parent is None:
                    vals["campus_type"] = "main"      # 본교가 목록에 없으면 묶지 않고 따로 둔다
                    if len(problems) < 40:
                        problems.append(f"본교를 찾지 못해 따로 등록: {vals['name']}")
                else:
                    vals["parent_id"] = parent.id
            else:
                vals["parent_id"] = None
            if u is not None and u.external_id and u.external_id != vals["external_id"]:
                vals["external_id"] = u.external_id     # 매핑된 옛 ID 로 찾은 대학은 원래 ID 를 유지
            if u is None:
                db.add(University(source="academyinfo", **vals))
                log.created += 1
            else:
                for k, val in vals.items():
                    setattr(u, k, val)
                log.updated += 1
            db.flush()
        db.commit()
        # 일부 항목을 건너뛰었으면 '일부 성공'으로 남긴다(전부 성공처럼 보이지 않게).
        log.status = "success" if not log.failed else "partial"
        log.message = ("; ".join(problems))[:2000]
    except SyncError as exc:
        db.rollback()
        log.status, log.message = "failed", _redact(exc)
    except Exception as exc:   # 예상 못 한 오류도 서버를 멈추지 않는다
        db.rollback()
        log.status, log.message = "failed", _redact(f"{type(exc).__name__}: {exc}")
    log.finished_at = datetime.utcnow()
    db.add(log)
    db.commit()
    return log


def sync_log_out(x: UniversitySyncLog) -> dict:
    return {"id": x.id, "status": x.status, "started_at": x.started_at, "finished_at": x.finished_at,
            "fetched": x.fetched, "created": x.created, "updated": x.updated, "failed": x.failed,
            "message": x.message or ""}


@router.get("/admin/university-sync")
def admin_sync_status(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    cfg = sync_config()
    logs = db.query(UniversitySyncLog).order_by(UniversitySyncLog.started_at.desc()).limit(20).all()
    last_ok = db.query(UniversitySyncLog).filter(UniversitySyncLog.status.in_(("success", "partial"))) \
        .order_by(UniversitySyncLog.started_at.desc()).first()
    last_fail = db.query(UniversitySyncLog).filter(UniversitySyncLog.status == "failed") \
        .order_by(UniversitySyncLog.started_at.desc()).first()
    return {
        "provider": "대학알리미 대학 기본 정보(공공데이터포털 15158963)",
        "configured": cfg["configured"], "missing": cfg["missing"], "map_error": cfg["map_error"],
        "has_key": cfg["has_key"], "url_set": bool(cfg["url"]), "field_map": cfg["field_map"],
        "status": "ready" if cfg["configured"] else "not_configured",
        "last_success": sync_log_out(last_ok) if last_ok else None,
        "last_failure": sync_log_out(last_fail) if last_fail else None,
        "universities": db.query(func.count(University.id)).scalar() or 0,
        "from_api": db.query(func.count(University.id)).filter(University.source == "academyinfo").scalar() or 0,
        "logs": [sync_log_out(x) for x in logs],
    }


@router.post("/admin/university-sync/run")
def admin_sync_run(request: Request, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    log = run_sync(db, user)
    _audit(db, request, user, "university.sync", "university_sync", log.id, log.status)
    return sync_log_out(log)


@router.get("/admin/data-change-logs")
def admin_change_logs(entity: str = Query("", max_length=40), school_id: Optional[int] = Query(None),
                      limit: int = Query(100, ge=1, le=500),
                      db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.query(DataChangeLog)
    if entity:
        q = q.filter(DataChangeLog.entity == entity)
    if school_id:
        q = q.filter(DataChangeLog.school_id == school_id)
    return [change_out(c) for c in q.order_by(DataChangeLog.created_at.desc()).limit(limit).all()]
