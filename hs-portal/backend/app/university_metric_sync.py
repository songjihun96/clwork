"""대학알리미 공시 지표 API 연결 (2026-10).

학생 현황(StudentService)·교원·연구 현황(EducationResearchService)·재정 현황(FinancesService)의
'대학비교통계' 오퍼레이션에서 대학별 지표 값을 받아 university_metrics 에 넣는다.

**응답 항목 이름을 추측하지 않는다.** 관리자가 '응답 미리보기'로 서버가 실제로 받은 응답(3건)의
태그와 예시 값을 보고, 지표 값 태그·단위·기준 연도를 골라 저장한다. 설정이 없거나 값 태그가
비어 있으면 동기화하지 않는다.

규칙
  · 학교는 응답의 학교 ID(schlId)로 대학 마스터(external_id·외부 ID 매핑)와 잇는다. 못 찾으면 건너뛴다.
  · 한 학교에 여러 줄이 오면 관리자가 정한 조건(row_filter)으로 고른다. 그래도 여러 줄이면 고르지 않고 건너뛴다.
  · 숫자가 아닌 값은 넣지 않는다(0 으로 바꾸지 않는다).
  · 새 값·바뀐 값은 '검증 전'으로 들어간다 — 원본과 대조해 관리자가 검증해야 학생 화면에 나간다.
    값이 그대로면 기존 검증 상태를 유지한다.
  · 키는 서버 환경변수(ACADEMYINFO_API_KEY)만 쓰고, 응답·로그·기록에 남기지 않는다.
  · 요청은 https://apis.data.go.kr/ 아래 주소로만 보낸다(관리자 입력으로 다른 서버를 부르지 못하게).
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Dict, List, Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import require_admin
from .database import get_db
from .models import MetricSource, University, UniversityExternalId, UniversityMetric, User

router = APIRouter(prefix="/api", tags=["university-metric-sync"])

API_BASE = "https://apis.data.go.kr/B340014/"
STUDENT = API_BASE + "StudentService"
FACULTY = API_BASE + "EducationResearchService"
FINANCE = API_BASE + "FinancesService"

# 관리자 화면의 '추천 연결' — 오퍼레이션(2026-10 활용신청 화면·키 없는 호출로 존재 확인)만 정해 둔다.
# 값 태그·단위·기준 연도는 응답 미리보기를 보고 관리자가 고른다.
PRESETS = [
    ("FRESHMAN_FILL_RATE", "신입생 충원율", STUDENT, "getComparisonFreshmanEnsureCrntSt", "대학알리미 학생 현황"),
    ("ENROLLED_FILL_RATE", "재학생 충원율", STUDENT, "getComparisonEnrolledStudentEnsureRate", "대학알리미 학생 현황"),
    ("COMPETITION_RATE", "정원내 신입생 경쟁률", STUDENT, "getComparisonInsideFixedNumberFreshmanCompetitionRate",
     "대학알리미 학생 현황"),
    ("DROPOUT_RATE", "중도탈락 학생 비율", STUDENT, "getComparisonDropOutStudentCrntSt", "대학알리미 학생 현황"),
    ("EMPLOYMENT_RATE", "졸업생 취업률", STUDENT, "getNoticeGraduateEmploymentRate", "대학알리미 학생 현황"),
    # 대학비교통계(getComparisonFullTimeFacultyEnsureCrntSt)는 2023~2025 빈 응답 → 우리대학경쟁력 오퍼레이션(2026-10-17 명세 확인)
    ("FT_FACULTY_RATE", "전임교원 확보율", FACULTY, "getNoticeFullTimeFacultyEnsureRate", "대학알리미 교원·연구 현황"),
    ("STUDENTS_PER_FACULTY", "전임교원 1인당 학생 수(재학생)", FACULTY,
     "getComparisonFullTimeFacultyForPersonStudentNumberEnrolledStudent", "대학알리미 교원·연구 현황"),
    ("RESEARCH_PER_FACULTY", "전임교원 1인당 교내 연구비", FACULTY,
     "getComparisonFullTimeFacultyInsideOfSchoolForPersonResearchGrant", "대학알리미 교원·연구 현황"),
    ("RESEARCH_OUT_PER_FACULTY", "전임교원 1인당 교외 연구비", FACULTY,
     "getComparisonFullTimeFacultyOutsideOfSchoolForPersonResearchGrant", "대학알리미 교원·연구 현황"),
    ("EDU_COST_PER_STUDENT", "학생 1인당 교육비", FINANCE, "getComparisonEducationalExpensesReductionCrntSt",
     "대학알리미 재정 현황"),
    ("SCHOLARSHIP_PER_STUDENT", "학생 1인당 장학금", FINANCE, "getComparisonScholarshipBenefitCrntSt", "대학알리미 재정 현황"),
    ("TUITION_BURDEN", "등록금", FINANCE, "getComparisonTuitionCrntSt", "대학알리미 재정 현황"),
]

# 코드표로 정할 수 없을 때 쓰는 값 — 2026-10-17 실제 응답(국립강릉원주대학교, 2024)으로 확인한 것만 적는다.
#  · 학생 1인당 교육비: 지표 번호 39 는 코드표에 단위가 없다. indctVal1=20853727 → 원(천원이면 1인당 208억 원이라 불가능).
#  · 졸업생 취업률: 값 칸 4개. indctVal2 922 ÷ indctVal3 1484 × 100 = 62.1 = indctVal4 → indctVal4 가 취업률(%).
#    (indctVal1 1637 은 졸업자 수, indctAvg 64.6 은 평균으로 보인다)
PRESET_DEFAULTS = {
    "EDU_COST_PER_STUDENT": {"unit": "원"},
    "EMPLOYMENT_RATE": {"value_field": "indctVal4", "unit": "%"},
    # 전임교원 확보율(getNoticeFullTimeFacultyEnsureRate, 2025): indctVal3 357 ÷ indctVal2 409 × 100 = 87.3 = indctVal4
    "FT_FACULTY_RATE": {"value_field": "indctVal4", "unit": "%"},
}
# 값이 없을 때 거슬러 올라가 볼 공시년도 수(예: 2025 에 없으면 2024·2023)
YEAR_BACK = 2

_NAME = re.compile(r"^[A-Za-z0-9_]{1,100}$")
_URL = re.compile(r"^https://apis\.data\.go\.kr/[A-Za-z0-9_]+/[A-Za-z0-9_]+$")
PAGE_SIZE = 999
MAX_PAGES = 20
PROBE_SCHOOLS = 5
# HTTP 세션을 만드는 곳. 테스트는 가짜 응답을 주는 것으로 바꿔 끼운다(실제 API 를 부르지 않게).
SESSION_FACTORY = requests.Session


def _check(service_url: str, operation: str) -> str:
    if not _URL.match(service_url or ""):
        raise HTTPException(status_code=422, detail="기본 주소는 https://apis.data.go.kr/기관코드/서비스명 형식이어야 합니다.")
    if not _NAME.match(operation or ""):
        raise HTTPException(status_code=422, detail="오퍼레이션 이름은 영문·숫자·_ 만 됩니다.")
    return f"{service_url}/{operation}"


def _key() -> str:
    k = os.getenv("ACADEMYINFO_API_KEY", "").strip()
    if not k:
        raise HTTPException(status_code=422, detail="서버에 ACADEMYINFO_API_KEY 가 없습니다(.env 설정 후 재시작).")
    return k


def _params(src_year: int, extra: str, page: int, size: int) -> dict:
    from .universities import parse_kv
    kv = parse_kv(extra or "")
    if kv is None:
        raise HTTPException(status_code=422, detail="추가 요청 변수는 '이름=값,이름=값' 형식입니다.")
    bad = [k for k in kv if not _NAME.match(k)]
    if bad:
        raise HTTPException(status_code=422, detail=f"요청 변수 이름이 올바르지 않습니다: {', '.join(bad)}")
    return {"serviceKey": _key(), "pageNo": page, "numOfRows": size, "svyYr": src_year, **kv}


def _fetch(url: str, params: dict, session=None):
    from .universities import _get, parse_api_xml
    return parse_api_xml(_get(session or SESSION_FACTORY(), url, params))


def to_number(v) -> Optional[float]:
    """'1,234.5' · '83.2%' · ' 12 ' → 숫자. 숫자가 아니면 None(0 으로 바꾸지 않는다)."""
    s = str(v if v is not None else "").strip().replace(",", "").replace("%", "").strip()
    if not s or s in ("-", "－"):
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def source_out(s: MetricSource) -> dict:
    return {"id": s.id, "code": s.code, "name": s.name, "service_url": s.service_url, "operation": s.operation,
            "svy_year": s.svy_year, "base_year": s.base_year, "id_field": s.id_field, "value_field": s.value_field or "",
            "unit": s.unit or "", "row_filter": s.row_filter or "", "extra_params": s.extra_params or "",
            "source_label": s.source_label or "", "enabled": bool(s.enabled), "ready": bool(s.value_field and s.unit),
            "per_school": bool(s.per_school), "started_at": s.started_at,
            "progress_done": s.progress_done or 0, "progress_total": s.progress_total or 0,
            "running": _is_running(s),
            "last_synced_at": s.last_synced_at, "last_status": s.last_status or "",
            "last_message": s.last_message or "", "updated_at": s.updated_at}


# ══════════════════════════════════════════════════════════════
#  관리자 API
# ══════════════════════════════════════════════════════════════
@router.get("/admin/metric-sources")
def admin_metric_sources(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(MetricSource).order_by(MetricSource.code, MetricSource.svy_year.desc()).all()
    return {"items": [source_out(s) for s in rows], "key_set": bool(os.getenv("ACADEMYINFO_API_KEY", "").strip()),
            "presets": [{"code": c, "name": n, "service_url": u, "operation": o, "source_label": lb}
                        for c, n, u, o, lb in PRESETS]}


class ProbeIn(BaseModel):
    service_url: str = Field(max_length=200)
    operation: str = Field(max_length=100)
    svy_year: int = Field(ge=2000, le=2100)
    extra_params: str = Field("", max_length=200)
    per_school: bool = False
    id_field: str = Field("schlId", max_length=40)
    code: str = Field("", max_length=40)
    find_year: bool = False      # 비어 있으면 이전 공시년도도 본다


def _probe(db: Session, service_url: str, operation: str, svy_year: int, extra: str = "",
           per_school: bool = False, id_field: str = "schlId", session=None) -> dict:
    """키로 3건만 받아 응답 태그·예시 값·코드표 힌트를 돌려준다(저장하지 않는다). 실패하면 SyncError."""
    url = _check(service_url, operation)
    params = _params(svy_year, extra, 1, 3)
    idf = id_field if _NAME.match(id_field or "") else "schlId"
    session = session or SESSION_FACTORY()
    if per_school and idf not in params:
        # 학교별 오퍼레이션은 학교 ID 가 있어야 값이 온다 — 대학 목록 앞쪽 학교로 본다.
        # 그 학교가 해당 지표를 공시하지 않았을 수 있어(폐교 등) 값이 올 때까지 최대 PROBE_SCHOOLS 곳 시도한다.
        firsts = (db.query(University.external_id).filter(University.is_active.is_(True),
                                                           University.external_id.isnot(None),
                                                           University.external_id != "")
                  .order_by(University.id).limit(PROBE_SCHOOLS).all())
        items, total = [], 0
        for (ext,) in firsts:
            items, total = _fetch(url, {**params, idf: ext}, session)
            if items:
                break
        if not firsts:
            items, total = _fetch(url, params, session)
    else:
        items, total = _fetch(url, params, session)
    fields: Dict[str, List[str]] = {}
    for it in items:
        for k, v in it.items():
            fields.setdefault(k, []).append(v)
    hint = None
    ind_ids = {it.get("indctId") for it in items if it.get("indctId")}
    if len(ind_ids) == 1:
        # 응답의 지표 번호(indctId)를 주요지표 코드표(getKeyIndicatorCode)와 맞춰 이름·단위를 알려 준다.
        from .universities import SyncError
        try:
            codes, _t = _fetch(API_BASE + "BasicInformationService_2/getKeyIndicatorCode",
                               {"serviceKey": _key(), "pageNo": 1, "numOfRows": 999}, session)
            iid = ind_ids.pop()
            hit = next((c for c in codes if (c.get("cdid") or "").strip() == iid), None)
            if hit:
                hint = {"indctId": iid, "name": hit.get("cdnm", ""), "unit": hit.get("rmk", "")}
        except (SyncError, HTTPException):
            hint = None
    return {"total_count": total, "items": items[:3], "indicator_hint": hint,
            "fields": [{"name": k, "samples": v, "numeric": all(to_number(x) is not None for x in v if x)}
                       for k, v in fields.items()]}


_VALUE_TAG = re.compile(r"^indctVal\d+$")


def probe_years(db: Session, service_url: str, operation: str, svy_year: int, extra: str = "",
                per_school: bool = False, id_field: str = "schlId", session=None) -> dict:
    """공시년도에 값이 없으면 YEAR_BACK 해까지 거슬러 올라가 본다. 값이 나온 해를 found_year 로 돌려준다."""
    session = session or SESSION_FACTORY()
    out = None
    for y in range(svy_year, svy_year - YEAR_BACK - 1, -1):
        out = _probe(db, service_url, operation, y, extra, per_school, id_field, session)
        if out["items"]:
            out["found_year"] = y
            return out
    out["found_year"] = None
    return out


def auto_choice(probe: dict, code: str = "") -> dict:
    """미리보기 결과로 값 태그·단위를 정한다. 확실할 때만 정하고, 아니면 ValueError(이유).

    · 값 태그 — 숫자 값이 든 지표 값 태그(indctVal1, indctVal2 …)가 **딱 하나**일 때만
    · 단위 — 응답의 지표 번호가 주요지표 코드표에 있을 때 그 단위
    추측해서 고르지 않는다. 값 칸이 여러 개면 관리자가 직접 고른다."""
    if not probe.get("items"):
        raise ValueError("응답이 비어 있음(공시년도를 바꿔 보세요)")
    cands = [f["name"] for f in probe["fields"] if _VALUE_TAG.match(f["name"]) and f["numeric"]
             and any((x or "").strip() for x in f["samples"])]
    pre = PRESET_DEFAULTS.get(code, {})
    if pre.get("value_field") in cands:
        cands = [pre["value_field"]]
    if not cands:
        raise ValueError("숫자 값 태그(indctVal…)가 없음")
    if len(cands) > 1:
        raise ValueError(f"값 칸이 여러 개({', '.join(cands)}) — 수정에서 직접 고르세요")
    hint = probe.get("indicator_hint") or {}
    unit = (hint.get("unit") or "").strip() or pre.get("unit", "")
    if not unit:
        ids = sorted({(it.get("indctId") or "").strip() for it in probe["items"]} - {""})
        why = (f"지표 번호 {', '.join(ids)}의 단위가 코드표에 없음" if hint or len(ids) == 1
               else f"지표 번호가 여러 개({', '.join(ids)})" if ids else "응답에 지표 번호가 없음")
        raise ValueError(f"단위를 정하지 못함({why}) — 수정에서 단위를 적어 주세요")
    names = {f["name"] for f in probe["fields"]}
    return {"value_field": cands[0], "unit": unit[:20], "hint_name": hint.get("name", ""),
            "id_field": "schlId" if "schlId" in names else None}


@router.post("/admin/metric-sources/probe")
def admin_probe(payload: ProbeIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """서버가 키로 3건만 받아 응답 태그와 예시 값을 보여 준다(저장하지 않는다)."""
    from .universities import SyncError, _redact
    try:
        if payload.find_year:
            out = probe_years(db, payload.service_url, payload.operation, payload.svy_year, payload.extra_params,
                              payload.per_school, payload.id_field)
        else:
            out = _probe(db, payload.service_url, payload.operation, payload.svy_year, payload.extra_params,
                         payload.per_school, payload.id_field)
    except SyncError as exc:
        raise HTTPException(status_code=502, detail=_redact(exc))
    try:
        out["auto"] = auto_choice(out, payload.code)
    except ValueError as exc:
        out["auto"], out["auto_reason"] = None, str(exc)
    return out


class SourceIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    service_url: str = Field(max_length=200)
    operation: str = Field(max_length=100)
    svy_year: int = Field(ge=2000, le=2100)
    base_year: Optional[int] = Field(None, ge=2000, le=2100)
    id_field: str = Field("schlId", max_length=40)
    value_field: str = Field("", max_length=60)
    unit: str = Field("", max_length=20)
    row_filter: str = Field("", max_length=200)
    extra_params: str = Field("", max_length=200)
    source_label: str = Field("", max_length=120)
    enabled: bool = True
    per_school: bool = True


def _apply(s: MetricSource, p: SourceIn) -> None:
    from .universities import parse_kv
    _check(p.service_url, p.operation)
    for f in (p.id_field, p.value_field):
        if f and not _NAME.match(f):
            raise HTTPException(status_code=422, detail=f"응답 태그 이름이 올바르지 않습니다: {f}")
    if p.row_filter and parse_kv(p.row_filter) is None:
        raise HTTPException(status_code=422, detail="줄 고르기 조건은 '태그=값,태그=값' 형식입니다.")
    if not re.match(r"^[A-Z][A-Z0-9_]{1,39}$", p.code):
        raise HTTPException(status_code=422, detail="지표 코드는 영문 대문자·숫자·_ 로 적습니다(예: FRESHMAN_FILL_RATE).")
    for k, v in p.model_dump().items():
        setattr(s, k, v.strip() if isinstance(v, str) else v)
    s.source_label = s.source_label or "대학알리미"


@router.post("/admin/metric-sources")
def admin_create_source(payload: SourceIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if db.query(MetricSource.id).filter(MetricSource.code == payload.code,
                                        MetricSource.svy_year == payload.svy_year).first():
        raise HTTPException(status_code=409, detail="같은 지표 코드·공시년도 연결이 이미 있습니다.")
    s = MetricSource()
    _apply(s, payload)
    db.add(s)
    db.commit()
    return source_out(s)


@router.put("/admin/metric-sources/{source_id}")
def admin_update_source(source_id: int, payload: SourceIn, db: Session = Depends(get_db),
                        user: User = Depends(require_admin)):
    s = db.get(MetricSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="연결 설정을 찾을 수 없습니다.")
    clash = db.query(MetricSource.id).filter(MetricSource.code == payload.code, MetricSource.svy_year == payload.svy_year,
                                             MetricSource.id != s.id).first()
    if clash:
        raise HTTPException(status_code=409, detail="같은 지표 코드·공시년도 연결이 이미 있습니다.")
    _apply(s, payload)
    db.commit()
    return source_out(s)


@router.delete("/admin/metric-sources/{source_id}")
def admin_delete_source(source_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(MetricSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="연결 설정을 찾을 수 없습니다.")
    db.delete(s)      # 이미 받은 지표 값(university_metrics)은 지우지 않는다
    db.commit()
    return {"ok": True}


def _university_for(db: Session, ext: str, cache: Dict[str, Optional[int]]) -> Optional[int]:
    if ext in cache:
        return cache[ext]
    u = db.query(University.id).filter(University.external_id == ext).first()
    if not u:
        m = db.query(UniversityExternalId.university_id).filter(UniversityExternalId.external_id == ext).first()
        u = (m[0],) if m else None
    cache[ext] = u[0] if u else None
    return cache[ext]


def _store(db: Session, s: MetricSource, uid: int, val: float, url: str, rep: dict, now: datetime) -> None:
    base_year = s.base_year or s.svy_year
    label = s.source_label or "대학알리미"
    m = db.query(UniversityMetric).filter(UniversityMetric.university_id == uid, UniversityMetric.code == s.code,
                                          UniversityMetric.base_year == base_year,
                                          UniversityMetric.source == label).first()
    if m is None:
        db.add(UniversityMetric(university_id=uid, code=s.code, name=s.name, value=val, unit=s.unit,
                                base_year=base_year, disclosure_year=s.svy_year, source=label,
                                source_url=url, collected_at=now, verify_status="unverified"))
        rep["created"] += 1
    elif m.value == val and (m.unit or "") == s.unit:
        m.collected_at = now
        rep["unchanged"] += 1
    else:
        m.value, m.unit, m.name, m.collected_at = val, s.unit, s.name, now
        m.disclosure_year, m.verify_status = s.svy_year, "unverified"   # 바뀐 값은 다시 검증
        rep["updated"] += 1


def _pick(rows: List[dict], want: Dict[str, str], rep: dict) -> List[dict]:
    out = []
    for it in rows:
        if any((it.get(k) or "").strip() != v for k, v in want.items()):
            rep["filtered_out"] += 1
        else:
            out.append(it)
    return out


def _note(samples: Dict[str, List[str]], key: str, text: str) -> None:
    if len(samples[key]) < 5:
        samples[key].append(text)


def sync_source(db: Session, s: MetricSource, actor: Optional[User] = None, session=None) -> dict:
    """한 지표 연결을 동기화한다.

    · 학교별(per_school) — 대학 목록의 학교 ID 를 하나씩 넣어 부른다. 받은 만큼 저장하고, 중간에 호출 한도 등으로
      멈추면 거기까지만 반영하고 '일부'로 남긴다(받지 못한 학교는 그대로).
    · 전체(per_school=False) — 모든 페이지를 받은 뒤 반영하고, 실패하면 아무것도 바꾸지 않는다."""
    from .universities import SyncError, _redact, log_change, parse_kv
    if not (s.value_field and s.unit):
        raise HTTPException(status_code=422, detail="응답 미리보기로 지표 값 태그와 단위를 먼저 정해 주세요.")
    url = _check(s.service_url, s.operation)
    want = parse_kv(s.row_filter or "") or {}
    rep = {"fetched": 0, "created": 0, "updated": 0, "unchanged": 0, "unmatched": 0, "not_number": 0,
           "ambiguous": 0, "filtered_out": 0, "no_data": 0, "requested": 0}
    samples: Dict[str, List[str]] = {"unmatched": [], "not_number": [], "ambiguous": [], "no_data": []}
    now = datetime.utcnow()
    stopped = ""
    session = session or SESSION_FACTORY()
    if s.per_school:
        schools = (db.query(University.id, University.external_id, University.name)
                   .filter(University.is_active.is_(True), University.external_id.isnot(None),
                           University.external_id != "").order_by(University.id).all())
        s.progress_total, s.progress_done = len(schools), 0
        db.commit()
        for n, (uid, ext, uname) in enumerate(schools, start=1):
            params = _params(s.svy_year, s.extra_params, 1, 50)
            params[s.id_field or "schlId"] = ext
            try:
                got, _total = _fetch(url, params, session)
            except SyncError as exc:
                stopped = _redact(exc)
                break
            rep["requested"] += 1
            rep["fetched"] += len(got)
            rows = _pick(got, want, rep)
            if not rows:
                rep["no_data"] += 1
                _note(samples, "no_data", uname)
            elif len(rows) > 1:
                rep["ambiguous"] += 1
                _note(samples, "ambiguous", uname)
            else:
                val = to_number(rows[0].get(s.value_field))
                if val is None:
                    rep["not_number"] += 1
                    _note(samples, "not_number", f"{uname}={rows[0].get(s.value_field)!r}")
                else:
                    _store(db, s, uid, val, url, rep, now)
            if n % 20 == 0 or n == len(schools):
                s.progress_done = n
                db.commit()
    else:
        try:
            items, page = [], 1
            while page <= MAX_PAGES:
                got, total = _fetch(url, _params(s.svy_year, s.extra_params, page, PAGE_SIZE), session)
                items += got
                if not got or (total is not None and page * PAGE_SIZE >= total):
                    break
                page += 1
        except SyncError as exc:
            s.last_synced_at, s.last_status, s.last_message = datetime.utcnow(), "failed", _redact(exc)
            db.commit()
            return {**rep, "status": "failed", "message": s.last_message}
        rep["fetched"] = len(items)
        by_school: Dict[str, List[dict]] = {}
        for it in _pick(items, want, rep):
            by_school.setdefault((it.get(s.id_field) or "").strip(), []).append(it)
        cache: Dict[str, Optional[int]] = {}
        for ext, rows in by_school.items():
            name = (rows[0].get("schlKrnNm") or ext)
            if len(rows) > 1:
                rep["ambiguous"] += 1
                _note(samples, "ambiguous", name)
                continue
            uid = _university_for(db, ext, cache) if ext else None
            if not uid:
                rep["unmatched"] += 1
                _note(samples, "unmatched", name)
                continue
            val = to_number(rows[0].get(s.value_field))
            if val is None:
                rep["not_number"] += 1
                _note(samples, "not_number", f"{name}={rows[0].get(s.value_field)!r}")
                continue
            _store(db, s, uid, val, url, rep, now)
    skipped = rep["unmatched"] + rep["not_number"] + rep["ambiguous"] + rep["no_data"]
    got_any = rep["created"] + rep["updated"] + rep["unchanged"]
    status = ("failed" if stopped and not got_any else "partial" if (stopped or skipped) else "success")
    notes = []
    if not got_any and not stopped and rep["no_data"] and rep["no_data"] == rep["requested"]:
        status = "failed"
        notes.append(f"{s.svy_year}년에는 모든 학교가 값 없음 — 공시년도를 바꿔 보세요")
        samples["no_data"] = []
    if stopped:
        notes.append(f"중간에 멈춤({rep['requested']}/{s.progress_total or rep['requested']}곳까지): {stopped}")
    if samples["no_data"]:
        notes.append(f"값 없음 {rep['no_data']}곳: " + ", ".join(samples["no_data"]))
    if samples["unmatched"]:
        notes.append("대학 목록에 없음: " + ", ".join(samples["unmatched"]))
    if samples["not_number"]:
        notes.append("숫자가 아님: " + ", ".join(samples["not_number"]))
    if samples["ambiguous"]:
        notes.append("한 학교에 여러 줄(줄 고르기 조건 필요): " + ", ".join(samples["ambiguous"]))
    s.last_synced_at, s.last_status, s.last_message = datetime.utcnow(), status, "; ".join(notes)[:2000]
    log_change(db, actor, "university_metric", s.code, "api_sync", None,
               {**rep, "svy_year": s.svy_year, "base_year": s.base_year or s.svy_year,
                "source": s.source_label or "대학알리미"}, s.operation)
    db.commit()
    return {**rep, "status": status, "message": s.last_message}


# ── 백그라운드 실행 — 학교별 호출은 몇 분 걸려 화면 요청(60초 제한)과 떼어 놓는다 ──
RUN_LOCK_HOURS = 2


def _is_running(s: MetricSource) -> bool:
    from datetime import timedelta
    return (s.last_status == "running" and s.started_at is not None
            and s.started_at > datetime.utcnow() - timedelta(hours=RUN_LOCK_HOURS))


def auto_setup(db: Session, s: MetricSource, session=None) -> str:
    """미리보기 1번으로 값 태그·단위를 정해 저장한다. 정하지 못하면 ValueError. 돌려주는 값은 기록용 설명."""
    from .universities import SyncError, _redact
    try:
        pr = probe_years(db, s.service_url, s.operation, s.svy_year, s.extra_params or "", bool(s.per_school),
                         s.id_field or "schlId", session)
    except SyncError as exc:
        raise ValueError(_redact(exc))
    if not pr["items"]:
        raise ValueError(f"{s.svy_year}~{s.svy_year - YEAR_BACK}년 모두 응답이 비어 있음")
    ch = auto_choice(pr, s.code)
    moved = ""
    if pr["found_year"] != s.svy_year:
        if db.query(MetricSource.id).filter(MetricSource.code == s.code, MetricSource.svy_year == pr["found_year"],
                                            MetricSource.id != s.id).first():
            raise ValueError(f"{s.svy_year}년엔 값이 없고 {pr['found_year']}년 연결은 따로 있음")
        moved = f"{s.svy_year}년엔 값이 없어 {pr['found_year']}년으로 바꿈; "
        s.svy_year, s.base_year = pr["found_year"], None
    s.value_field, s.unit = ch["value_field"], ch["unit"]
    if ch["id_field"]:
        s.id_field = ch["id_field"]
    s.updated_at = datetime.utcnow()
    db.commit()
    return moved + f"자동 설정: {ch['value_field']} · {ch['unit']}" + (f"(코드표: {ch['hint_name']})" if ch["hint_name"] else "")


def _run_ids(ids: List[int], actor_id: Optional[int]) -> None:
    from .database import SessionLocal
    db = SessionLocal()
    try:
        actor = db.get(User, actor_id) if actor_id else None
        for sid in ids:
            s = db.get(MetricSource, sid)
            if s is None:
                continue
            try:
                note = ""
                if not (s.value_field and s.unit):
                    try:
                        note = auto_setup(db, s)
                    except ValueError as exc:
                        s.last_status, s.last_synced_at = "failed", datetime.utcnow()
                        s.last_message = f"자동 설정 못 함: {exc}"[:2000]
                        db.commit()
                        continue
                sync_source(db, s, actor)
                if note:
                    s.last_message = (note + ("; " + s.last_message if s.last_message else ""))[:2000]
                    db.commit()
            except Exception as exc:   # 한 지표가 실패해도 다음 지표로
                from .universities import _redact
                db.rollback()
                s = db.get(MetricSource, sid)
                s.last_status, s.last_message = "failed", _redact(f"{type(exc).__name__}: {exc}")
                s.last_synced_at = datetime.utcnow()
                db.commit()
    finally:
        db.close()


def start_sync(db: Session, sources: List[MetricSource], actor: Optional[User], background: bool = True,
               auto: bool = False):
    """auto=True 면 값 태그·단위가 비어 있는 연결도 시작한다(받기 전에 미리보기로 자동 설정)."""
    ready = [s for s in sources if (auto or (s.value_field and s.unit)) and not _is_running(s)]
    for s in ready:
        s.last_status, s.started_at, s.progress_done, s.progress_total = "running", datetime.utcnow(), 0, 0
        s.last_message = ""
    db.commit()
    ids = [s.id for s in ready]
    if background:
        import threading
        threading.Thread(target=_run_ids, args=(ids, actor.id if actor else None), daemon=True).start()
    else:
        _run_ids(ids, actor.id if actor else None)
    return ids


@router.post("/admin/metric-sources/{source_id}/sync")
def admin_sync_source(source_id: int, request: Request, background: bool = True,
                      db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .universities import _audit
    s = db.get(MetricSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="연결 설정을 찾을 수 없습니다.")
    if not (s.value_field and s.unit):
        raise HTTPException(status_code=422, detail="응답 미리보기로 지표 값 태그와 단위를 먼저 정해 주세요.")
    if _is_running(s):
        raise HTTPException(status_code=409, detail="이미 받는 중입니다. 끝난 뒤 다시 시도해 주세요.")
    _key()
    start_sync(db, [s], user, background)
    _audit(db, request, user, "metric.api_sync", "metric_source", s.id, s.code)
    db.refresh(s)
    return source_out(s)


@router.post("/admin/metric-sources/sync-all")
def admin_sync_all(request: Request, background: bool = True, auto: bool = False, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)):
    """켜진 연결을 차례로 받는다(백그라운드). auto=False 면 미설정은 건너뛰고, auto=True 면 미설정 연결은
    미리보기로 값 태그·단위를 자동으로 정한 뒤 받는다(확실하지 않으면 정하지 않고 '실패'로 이유를 남긴다)."""
    from .universities import _audit
    _key()
    srcs = db.query(MetricSource).filter(MetricSource.enabled.is_(True)).order_by(MetricSource.code).all()
    started = start_sync(db, srcs, user, background, auto)
    skipped = [] if auto else [{"code": s.code, "name": s.name} for s in srcs if not (s.value_field and s.unit)]
    _audit(db, request, user, "metric.api_sync_all", "metric_source", "", f"{len(started)}개 시작")
    return {"started": len(started), "skipped": skipped,
            "running": [s.code for s in srcs if _is_running(s) and s.id not in started]}


class YearIn(BaseModel):
    svy_year: int = Field(ge=2000, le=2100)


@router.post("/admin/metric-sources/set-year")
def admin_set_year(payload: YearIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)):
    """켜진 연결의 공시년도를 한 번에 바꾼다. 기준 연도는 공시년도를 따르게 비운다.
    이미 받은 지표 값은 그대로 남는다(연도별로 따로 저장). 받는 중이거나 같은 지표·연도 연결이 따로 있으면 건너뛴다."""
    from .universities import _audit
    y = payload.svy_year
    changed, skipped = 0, []
    for s in db.query(MetricSource).filter(MetricSource.enabled.is_(True)).order_by(MetricSource.code).all():
        if s.svy_year == y and not s.base_year:
            continue
        if _is_running(s):
            skipped.append({"name": s.name, "reason": "받는 중"})
            continue
        if db.query(MetricSource.id).filter(MetricSource.code == s.code, MetricSource.svy_year == y,
                                            MetricSource.id != s.id).first():
            skipped.append({"name": s.name, "reason": f"{y}년 연결이 따로 있음"})
            continue
        s.svy_year, s.base_year, s.updated_at = y, None, datetime.utcnow()
        changed += 1
    db.commit()
    _audit(db, request, user, "metric.set_year", "metric_source", "", f"{y}년 · {changed}개")
    return {"changed": changed, "skipped": skipped}


# ── 지표 묶음 검증 — 원본(대학알리미 화면·공개 파일)과 대조한 뒤 묶음 단위로 바꾼다 ──
@router.get("/admin/metric-groups")
def admin_metric_groups(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from sqlalchemy import case, func
    rows = (db.query(UniversityMetric.code, func.max(UniversityMetric.name), UniversityMetric.source,
                     UniversityMetric.unit, UniversityMetric.base_year, func.count(UniversityMetric.id),
                     func.sum(case((UniversityMetric.verify_status == "verified", 1), else_=0)),
                     func.min(UniversityMetric.value), func.max(UniversityMetric.value),
                     func.max(UniversityMetric.collected_at))
            .group_by(UniversityMetric.code, UniversityMetric.source, UniversityMetric.unit, UniversityMetric.base_year)
            .order_by(UniversityMetric.code, UniversityMetric.base_year.desc()).all())
    return [{"code": c, "name": n, "source": s, "unit": u or "", "base_year": y, "count": int(k or 0),
             "verified": int(v or 0), "min": lo, "max": hi, "collected_at": t}
            for c, n, s, u, y, k, v, lo, hi, t in rows]


class GroupVerifyIn(BaseModel):
    code: str = Field(max_length=40)
    source: str = Field(max_length=120)
    base_year: int
    unit: str = Field("", max_length=20)
    verify_status: str
    note: str = Field("", max_length=300)


@router.post("/admin/metric-groups/verify")
def admin_verify_group(payload: GroupVerifyIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    if payload.verify_status not in ("verified", "unverified", "rejected"):
        raise HTTPException(status_code=422, detail="검증 상태가 올바르지 않습니다.")
    if payload.verify_status == "verified" and not payload.note.strip():
        raise HTTPException(status_code=422, detail="무엇과 대조했는지 적어 주세요(예: 대학알리미 공시 화면 5곳 대조).")
    n = db.query(UniversityMetric).filter(
        UniversityMetric.code == payload.code, UniversityMetric.source == payload.source,
        UniversityMetric.base_year == payload.base_year, UniversityMetric.unit == payload.unit,
    ).update({UniversityMetric.verify_status: payload.verify_status}, synchronize_session=False)
    log_change(db, user, "university_metric", payload.code, "verify_group", None,
               {"source": payload.source, "base_year": payload.base_year, "unit": payload.unit,
                "status": payload.verify_status, "rows": n}, payload.note)
    db.commit()
    _audit(db, request, user, "metric.verify_group", "university_metric", payload.code,
           f"{payload.base_year} {payload.verify_status} {n}건")
    return {"ok": True, "rows": n}
