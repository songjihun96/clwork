"""전국·권역별 대학 순위 비교 (2026-10, universities.py 확장).

**다섯 가지를 섞지 않는다** — 화면·응답에서 칸과 이름표를 따로 둔다.
  1) 공식 전국 순위        ranking_sources.scope = domestic
  2) 공식 세계 순위        scope = world
  3) 공식 국제 권역 순위   scope = intl_region (예: 아시아) — 출처가 발표한 권역 순위
  4) UDJ 계산: 공식 순위의 권역 내 위치 — 평가 기관이 발표한 권역 순위가 아니다
  5) UDJ 계산: 공시 지표별 권역 내 순위 — 지표마다 따로, 같은 출처·같은 기준 연도끼리만
  종합 지표(여러 지표 합산)는 만들지 않는다 — 가중치를 임의로 정하게 되기 때문이다.

**권역** — 코드에 고정하지 않고 region_groups · region_sidos(관리자 설정)로 정한다.
  비어 있으면 기본 7개 권역(수도권·충청권·호남권·대경권·동남권·강원권·제주권)을 채운다.
  대학의 권역은 '실제 캠퍼스 소재 시·도(universities.sido)'로 정한다.

**같은 대학은 한 번만** — 분교·캠퍼스(parent_id)는 본교와 한 묶음이다. 한 순위 안에
  같은 묶음이 둘 이상 있으면 더 높은 순위 하나만 쓰고, 관리자 검증 화면에 '중복'으로 알린다.

**권역 내 위치 계산(4)** — 그 순위의 '전체 목록'이 다 들어와 있을 때만 계산한다.
  · 완전함 = 평가 대상 수(total_ranked)가 모든 행에서 같고, 등록된 대학 수(묶음 기준)와 같다
  · 목록 중 소재지(권역)를 모르는 대학이 하나라도 있으면 계산하지 않는다(빠진 대학 때문에 틀린다)
  · 권역 내 순위 = 1 + (권역 안에서 확실히 더 높은 대학 수). 같은 순위는 같은 권역 순위(1·2·2·4)
  · 구간 순위(1001-1200)는 권역 안에서도 구간(예: 3~5위)으로 낸다 — 하나로 정하지 않는다
  · 상위 % = 권역 내 순위 ÷ 권역 내 비교 대상 수 × 100

**지표 권역 순위(5)** — 관리자가 켠 지표(metric_rank_settings)만. 같은 지표·출처·기준 연도의
  검증된 값이 있는 대학끼리만 비교한다. 값이 없는 대학은 넣지 않는다(결측 = 제외).
  같은 값은 같은 순위. 비교 대상 수를 함께 낸다.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import require_admin
from .database import get_db
from .models import (
    MetricRankSetting,
    RankingSource,
    RegionGroup,
    RegionSido,
    University,
    UniversityMetric,
    UniversityRanking,
    User,
)

router = APIRouter(prefix="/api", tags=["university-regions"])

# 시·도 표준 이름(짧은 이름)과 다른 표기. 주소·CSV·API 의 여러 표기를 하나로 모은다.
SIDOS = {
    "서울": ("서울특별시", "서울시"), "부산": ("부산광역시", "부산시"), "대구": ("대구광역시", "대구시"),
    "인천": ("인천광역시", "인천시"), "광주": ("광주광역시", "광주시"), "대전": ("대전광역시", "대전시"),
    "울산": ("울산광역시", "울산시"), "세종": ("세종특별자치시", "세종시"), "경기": ("경기도",),
    "강원": ("강원특별자치도", "강원도"), "충북": ("충청북도",), "충남": ("충청남도",),
    "전북": ("전북특별자치도", "전라북도"), "전남": ("전라남도",), "경북": ("경상북도",),
    "경남": ("경상남도",), "제주": ("제주특별자치도", "제주도"),
}
SIDO_ORDER = list(SIDOS)

DEFAULT_REGIONS = [
    ("CAPITAL", "수도권", ("서울", "경기", "인천")),
    ("CHUNGCHEONG", "충청권", ("대전", "세종", "충북", "충남")),
    ("HONAM", "호남권", ("광주", "전북", "전남")),
    ("DAEGYEONG", "대경권", ("대구", "경북")),
    ("DONGNAM", "동남권", ("부산", "울산", "경남")),
    ("GANGWON", "강원권", ("강원",)),
    ("JEJU", "제주권", ("제주",)),
]

CAMPUS_TYPES = {"main": "본교", "branch": "분교", "campus": "캠퍼스"}
SCOPE_LABEL = {"domestic": "공식 전국 순위", "world": "공식 세계 순위", "intl_region": "공식 국제 권역 순위"}

OFFICIAL_NOTE = "평가 기관이 발표한 순위입니다."
REGION_POS_NOTE = ("UDJ 계산 — 위 공식 순위의 평가 대상 가운데 이 권역 대학만 골라 매긴 위치입니다. "
                   "평가 기관이 발표한 권역 순위가 아닙니다.")
METRIC_NOTE = ("UDJ 계산 — 같은 지표·출처·기준 연도 값이 있는 이 권역 대학끼리만 비교했습니다. "
               "값이 없는 대학은 비교에서 뺐고, 같은 값은 같은 순위입니다. 여러 지표를 합산하지 않습니다.")


# ══════════════════════════════════════════════════════════════
#  시·도 · 권역
# ══════════════════════════════════════════════════════════════
def sido_of(text) -> str:
    """'서울특별시 …', '경상북도', '강원' 같은 표기에서 시·도 짧은 이름. 모르면 빈 값."""
    t = re.sub(r"\s+", "", str(text or ""))
    if not t:
        return ""
    for short, longs in SIDOS.items():
        for name in sorted(longs, key=len, reverse=True):
            if t.startswith(name):
                return short
    for short in SIDOS:
        if t.startswith(short):
            return short
    return ""


def ensure_regions(db: Session) -> None:
    """권역 설정이 비어 있으면 기본 7개 권역을 채운다(한 번만)."""
    if db.query(RegionGroup.code).first():
        return
    for i, (code, name, sidos) in enumerate(DEFAULT_REGIONS):
        db.add(RegionGroup(code=code, name=name, sort_order=i))
        for sd in sidos:
            db.add(RegionSido(sido=sd, region_code=code))
    db.commit()


def region_config(db: Session) -> Tuple[List[RegionGroup], Dict[str, str]]:
    ensure_regions(db)
    groups = db.query(RegionGroup).order_by(RegionGroup.sort_order, RegionGroup.code).all()
    smap = {r.sido: r.region_code for r in db.query(RegionSido).all()}
    return groups, smap


def group_key(u: University) -> int:
    """본교·분교 묶음 — 분교·캠퍼스는 본교 id 로 센다."""
    return u.parent_id or u.id


def region_of(u: University, smap: Dict[str, str]) -> Optional[str]:
    return smap.get(u.sido or sido_of(u.address)) if u else None


# ══════════════════════════════════════════════════════════════
#  공식 순위 → 권역 내 위치 (UDJ 계산)
# ══════════════════════════════════════════════════════════════
def _r1(x: float) -> float:
    from .universities import _r1 as r1
    return r1(x)


def edition_entries(db: Session, source_id: int, field_name: str, base_year: int):
    """한 순위(출처·분야·연도)의 검증된 행 → 묶음마다 하나(더 높은 순위). 중복 묶음도 돌려준다."""
    rows = (db.query(UniversityRanking, University)
            .join(University, University.id == UniversityRanking.university_id)
            .filter(UniversityRanking.source_id == source_id,
                    UniversityRanking.field_name == field_name,
                    UniversityRanking.base_year == base_year,
                    UniversityRanking.verify_status == "verified").all())
    best: Dict[int, tuple] = {}
    dups: Dict[int, List[str]] = {}
    for r, u in rows:
        k = group_key(u)
        if k in best:
            dups.setdefault(k, [best[k][1].name]).append(u.name)
            if (r.rank_min, r.rank_max) < (best[k][0].rank_min, best[k][0].rank_max):
                best[k] = (r, u)
        else:
            best[k] = (r, u)
    totals = {r.total_ranked for r, _u in rows if r.total_ranked}
    return list(best.values()), dups, totals, len(rows)


def edition_check(db: Session, source_id: int, field_name: str, base_year: int) -> dict:
    """권역 내 위치를 계산해도 되는가 — 전체 목록·평가 대상 수·소재지를 확인한다."""
    _groups, smap = region_config(db)
    entries, dups, totals, n_rows = edition_entries(db, source_id, field_name, base_year)
    total = next(iter(totals)) if len(totals) == 1 else None
    no_region = [u.name for _r, u in entries if not region_of(u, smap)]
    problems = []
    if not entries:
        problems.append("검증된 순위 행이 없습니다.")
    if len(totals) > 1:
        problems.append(f"행마다 평가 대상 수가 다릅니다({', '.join(map(str, sorted(totals)))}).")
    elif total is None:
        problems.append("평가 대상 수(total_ranked)가 없습니다.")
    elif len(entries) < total:
        problems.append(f"전체 {total}개 중 {len(entries)}개만 등록되어 있습니다(전체 목록이 있어야 권역 내 위치를 계산합니다).")
    elif len(entries) > total:
        problems.append(f"등록된 대학({len(entries)})이 평가 대상 수({total})보다 많습니다.")
    if no_region:
        problems.append(f"소재지(권역)를 모르는 대학 {len(no_region)}곳: {', '.join(no_region[:5])}"
                        + (" 외" if len(no_region) > 5 else ""))
    return {"entries": entries, "duplicates": [{"names": v} for v in dups.values()], "rows": n_rows,
            "groups": len(entries), "total_ranked": total, "complete": not problems,
            "problems": problems, "region_map": smap}


def positions_in(entries: List[tuple]) -> Dict[int, Tuple[int, int]]:
    """권역 안 대학들(순위 행, 대학) → 묶음별 (가장 높은 권역 순위, 가장 낮은 권역 순위).

    · 확실히 더 높은 대학(상대 rank_max < 내 rank_min) 수 + 1 이 가장 높은 위치
    · 순위가 겹쳐 앞뒤를 알 수 없는 대학(구간끼리 겹침)만큼 뒤로 밀릴 수 있다 → 가장 낮은 위치
    · 정확히 같은 순위(공동)는 겹침으로 치지 않는다 → 같은 권역 순위(1·2·2·4)
    """
    out = {}
    for r, u in entries:
        better = sum(1 for x, _ in entries if x.rank_max < r.rank_min)
        unsure = sum(1 for x, xu in entries
                     if xu is not u and x.rank_min <= r.rank_max and x.rank_max >= r.rank_min
                     and not (x.rank_min == x.rank_max == r.rank_min == r.rank_max))
        out[group_key(u)] = (better + 1, better + 1 + unsure)
    return out


def region_positions(db: Session, source_id: int, field_name: str, base_year: int,
                     region_code: Optional[str] = None, check: Optional[dict] = None) -> dict:
    check = check or edition_check(db, source_id, field_name, base_year)
    if not check["complete"]:
        return {"available": False, "problems": check["problems"]}
    smap = check["region_map"]
    by_region: Dict[str, list] = {}
    for r, u in check["entries"]:
        by_region.setdefault(region_of(u, smap), []).append((r, u))
    result = {}
    for code, ents in by_region.items():
        if region_code and code != region_code:
            continue
        pos = positions_in(ents)
        n = len(ents)
        rows = []
        for r, u in sorted(ents, key=lambda e: (e[0].rank_min, e[0].rank_max, e[1].name)):
            lo, hi = pos[group_key(u)]
            rows.append({"university_id": u.id, "group_id": group_key(u), "name": u.name,
                         "sido": u.sido or sido_of(u.address),
                         "national_rank_text": r.rank_text, "region_rank_min": lo, "region_rank_max": hi,
                         "region_rank_text": str(lo) if lo == hi else f"{lo}~{hi}",
                         "region_total": n,
                         "percentile_min": _r1(lo * 100.0 / n), "percentile_max": _r1(hi * 100.0 / n)})
        result[code] = {"region_total": n, "rows": rows}
    return {"available": True, "regions": result, "total_ranked": check["total_ranked"]}


# ══════════════════════════════════════════════════════════════
#  공시 지표 → 권역 내 순위 (UDJ 계산)
# ══════════════════════════════════════════════════════════════
def metric_region_rank(db: Session, code: str, source: str, base_year: int, region: str,
                       higher_is_better: bool, smap: Dict[str, str]) -> Tuple[List[dict], int]:
    """같은 지표·출처·연도, 검증된 값이 있는 권역 대학끼리. 묶음마다 하나(본교 값 우선)."""
    rows = (db.query(UniversityMetric, University)
            .join(University, University.id == UniversityMetric.university_id)
            .filter(UniversityMetric.code == code, UniversityMetric.source == source,
                    UniversityMetric.base_year == base_year,
                    UniversityMetric.verify_status == "verified",
                    University.is_active.is_(True)).all())
    chosen: Dict[int, tuple] = {}
    for m, u in rows:
        k = group_key(u)
        if k not in chosen or (u.id == k and chosen[k][1].id != k):
            chosen[k] = (m, u)
    ents = [(m, u) for m, u in chosen.values() if region_of(u, smap) == region]
    n = len(ents)
    out = []
    for m, u in ents:
        better = sum(1 for x, _ in ents if (x.value > m.value if higher_is_better else x.value < m.value))
        out.append({"group_id": group_key(u), "university_id": u.id, "name": u.name, "value": m.value,
                    "rank": better + 1, "percentile": _r1((better + 1) * 100.0 / n) if n else None})
    out.sort(key=lambda x: (x["rank"], x["name"]))
    return out, n


# ══════════════════════════════════════════════════════════════
#  대학 상세의 '전국·권역 비교' 블록
# ══════════════════════════════════════════════════════════════
def comparison_block(db: Session, u: University) -> dict:
    from .universities import ranking_out, source_publishable
    groups, smap = region_config(db)
    gname = {g.code: g.name for g in groups}
    rcode = region_of(u, smap)
    block = {"region": {"code": rcode, "name": gname.get(rcode, ""), "sido": u.sido or sido_of(u.address)}
             if rcode else None,
             "campus_type": u.campus_type, "campus_label": CAMPUS_TYPES.get(u.campus_type, ""),
             "official": {"domestic": [], "world": [], "intl_region": []},
             "region_positions": [], "metric_ranks": [],
             "notes": {"official": OFFICIAL_NOTE, "region_position": REGION_POS_NOTE, "metric": METRIC_NOTE}}
    # 같은 묶음(본교·분교)의 공개 순위를 함께 본다 — 순위는 보통 대학 단위로 한 번만 실린다.
    gid = group_key(u)
    members = [x.id for x in db.query(University.id).filter(
        (University.id == gid) | (University.parent_id == gid)).all()]
    rows = (db.query(UniversityRanking, RankingSource)
            .join(RankingSource, RankingSource.id == UniversityRanking.source_id)
            .filter(UniversityRanking.university_id.in_(members),
                    UniversityRanking.is_public.is_(True),
                    UniversityRanking.verify_status == "verified")
            .order_by(UniversityRanking.base_year.desc()).all())
    seen = set()
    for r, s in rows:
        if not source_publishable(s):
            continue
        key = (s.id, r.field_name, r.base_year)
        if key in seen:
            continue
        seen.add(key)
        item = {**ranking_out(r, s), "target_desc": s.target_desc or "", "method_desc": s.method_desc or "",
                "scope_region": s.scope_region or "", "kind_label": SCOPE_LABEL.get(s.scope, "")}
        block["official"].setdefault(s.scope, []).append(item)
        # 공식 '전국' 순위만 권역 내 위치를 계산한다(세계 순위는 평가 대상이 국내 대학만이 아니다).
        if s.scope == "domestic" and rcode:
            pos = region_positions(db, s.id, r.field_name, r.base_year, rcode)
            entry = {"source": item["source"], "base_year": r.base_year, "field_name": r.field_name,
                     "national_rank_text": r.rank_text, "region_name": gname.get(rcode, "")}
            if not pos["available"]:
                entry.update(available=False, reason="원본 순위의 전체 목록·소재지가 확인되지 않아 계산하지 않았습니다.")
            else:
                mine = next((x for x in pos["regions"].get(rcode, {}).get("rows", []) if x["group_id"] == gid), None)
                if mine:
                    entry.update(available=True, **{k: mine[k] for k in (
                        "region_rank_text", "region_rank_min", "region_rank_max", "region_total",
                        "percentile_min", "percentile_max")})
                    from .universities import pct_label
                    entry["percentile_label"] = pct_label(mine["percentile_min"], mine["percentile_max"])
                else:
                    entry.update(available=False, reason="이 대학이 원본 순위의 평가 대상에 없습니다.")
            block["region_positions"].append(entry)
    if rcode:
        settings = {s.code: s for s in db.query(MetricRankSetting).filter(MetricRankSetting.enabled.is_(True)).all()}
        # 이 대학(묶음 대표)의 검증된 지표 — 지표·출처마다 가장 최근 연도 하나
        mine = (db.query(UniversityMetric).filter(UniversityMetric.university_id == u.id,
                                                  UniversityMetric.code.in_(list(settings) or ["-"]),
                                                  UniversityMetric.verify_status == "verified")
                .order_by(UniversityMetric.base_year.desc()).all())
        done = set()
        for m in mine:
            if (m.code, m.source) in done:
                continue
            done.add((m.code, m.source))
            st = settings[m.code]
            ranks, n = metric_region_rank(db, m.code, m.source, m.base_year, rcode, st.higher_is_better, smap)
            me = next((x for x in ranks if x["group_id"] == gid), None)
            if not me:
                continue
            from .universities import pct_label
            block["metric_ranks"].append({
                "code": m.code, "label": st.label or m.name, "value": m.value, "unit": m.unit or "",
                "base_year": m.base_year, "source": m.source, "source_url": m.source_url or "",
                "region_name": gname.get(rcode, ""), "rank": me["rank"], "region_total": n,
                "percentile_label": pct_label(me["percentile"], me["percentile"]),
                "higher_is_better": st.higher_is_better,
                "method": (st.method_note or "") + (" 높을수록 앞 순위." if st.higher_is_better else " 낮을수록 앞 순위."),
            })
    return block


# ══════════════════════════════════════════════════════════════
#  관리자 — 권역 설정 · 지표 순위 설정 · 순위 검증·미리보기
# ══════════════════════════════════════════════════════════════
def regions_out(db: Session) -> dict:
    groups, smap = region_config(db)
    unis = db.query(University.sido, University.address).filter(University.is_active.is_(True)).all()
    counts: Dict[str, int] = {}
    unknown = 0
    for sd, addr in unis:
        code = smap.get(sd or sido_of(addr))
        if code:
            counts[code] = counts.get(code, 0) + 1
        else:
            unknown += 1
    return {"groups": [{"code": g.code, "name": g.name, "sort_order": g.sort_order,
                        "sidos": [s for s in SIDO_ORDER if smap.get(s) == g.code],
                        "universities": counts.get(g.code, 0)} for g in groups],
            "all_sidos": SIDO_ORDER, "unmapped": [s for s in SIDO_ORDER if s not in smap],
            "unknown_location": unknown,
            "defaults": [{"code": c, "name": n, "sidos": list(s)} for c, n, s in DEFAULT_REGIONS]}


class RegionGroupIn(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=1, max_length=30)
    sidos: List[str] = []


class RegionsIn(BaseModel):
    groups: List[RegionGroupIn] = Field(min_length=1, max_length=30)
    reason: str = Field("", max_length=300)


@router.get("/admin/regions")
def admin_regions(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return regions_out(db)


@router.put("/admin/regions")
def admin_save_regions(payload: RegionsIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_admin)):
    """권역 설정 전체를 한 번에 바꾼다. 모든 시·도가 정확히 한 권역에 들어가야 한다."""
    from .universities import _audit, log_change
    codes, seen = set(), {}
    for g in payload.groups:
        if not re.match(r"^[A-Z][A-Z0-9_]{1,19}$", g.code):
            raise HTTPException(status_code=422, detail=f"권역 코드는 영문 대문자·숫자·_ 로: {g.code}")
        if g.code in codes:
            raise HTTPException(status_code=422, detail=f"권역 코드가 겹칩니다: {g.code}")
        codes.add(g.code)
        for sd in g.sidos:
            if sd not in SIDOS:
                raise HTTPException(status_code=422, detail=f"모르는 시·도: {sd}")
            if sd in seen:
                raise HTTPException(status_code=422, detail=f"{sd}이(가) {seen[sd]}와 {g.name} 두 권역에 들어 있습니다.")
            seen[sd] = g.name
    missing = [s for s in SIDO_ORDER if s not in seen]
    if missing:
        raise HTTPException(status_code=422, detail=f"권역이 정해지지 않은 시·도: {', '.join(missing)}")
    before = regions_out(db)["groups"]
    db.query(RegionSido).delete()
    db.query(RegionGroup).delete()
    db.flush()
    for i, g in enumerate(payload.groups):
        db.add(RegionGroup(code=g.code, name=g.name.strip(), sort_order=i))
    db.flush()
    for g in payload.groups:
        for sd in g.sidos:
            db.add(RegionSido(sido=sd, region_code=g.code))
    log_change(db, user, "region_config", "", "update", before,
               [{"code": g.code, "name": g.name, "sidos": g.sidos} for g in payload.groups], payload.reason)
    db.commit()
    _audit(db, request, user, "region.update", "region_config", "", f"{len(payload.groups)}개 권역")
    return regions_out(db)


class MetricSettingIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    higher_is_better: bool = True
    enabled: bool = False
    method_note: str = Field("", max_length=300)


class MetricSettingsIn(BaseModel):
    items: List[MetricSettingIn] = Field(max_length=100)


@router.get("/admin/metric-rank-settings")
def admin_metric_settings(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    have = {s.code: s for s in db.query(MetricRankSetting).all()}
    codes = db.query(UniversityMetric.code, UniversityMetric.name).distinct().all()
    names = {}
    for c, n in codes:
        names.setdefault(c, n)
    out = [{"code": c, "label": s.label, "higher_is_better": s.higher_is_better, "enabled": s.enabled,
            "method_note": s.method_note or "", "in_data": c in names} for c, s in have.items()]
    out += [{"code": c, "label": n, "higher_is_better": True, "enabled": False, "method_note": "",
             "in_data": True, "new": True} for c, n in names.items() if c not in have]
    return sorted(out, key=lambda x: x["code"])


@router.put("/admin/metric-rank-settings")
def admin_save_metric_settings(payload: MetricSettingsIn, request: Request, db: Session = Depends(get_db),
                               user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    before = admin_metric_settings(db, user)
    for it in payload.items:
        row = db.get(MetricRankSetting, it.code) or MetricRankSetting(code=it.code)
        row.label, row.higher_is_better = it.label.strip(), it.higher_is_better
        row.enabled, row.method_note = it.enabled, it.method_note.strip()
        db.add(row)
    log_change(db, user, "metric_rank_settings", "", "update", before, [i.model_dump() for i in payload.items])
    db.commit()
    _audit(db, request, user, "metric_rank.update", "metric_rank_settings", "", f"{len(payload.items)}개")
    return admin_metric_settings(db, user)


@router.get("/admin/ranking-editions")
def admin_ranking_editions(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """순위 묶음(출처·분야·연도)마다 비교 대상 수·전체 목록 여부·소재지·중복을 검증한다."""
    from sqlalchemy import case, func
    from .universities import source_out
    keys = (db.query(UniversityRanking.source_id, UniversityRanking.field_name, UniversityRanking.base_year,
                     func.count(UniversityRanking.id),
                     func.sum(case((UniversityRanking.is_public.is_(True), 1), else_=0)))
            .group_by(UniversityRanking.source_id, UniversityRanking.field_name, UniversityRanking.base_year)
            .order_by(UniversityRanking.base_year.desc()).all())
    srcs = {s.id: s for s in db.query(RankingSource).all()}
    out = []
    for sid, fname, year, n, n_pub in keys:
        chk = edition_check(db, sid, fname, year)
        s = srcs.get(sid)
        out.append({"source": source_out(s) if s else None, "field_name": fname, "base_year": year,
                    "rows": int(n or 0), "public_rows": int(n_pub or 0), "verified_groups": chk["groups"],
                    "total_ranked": chk["total_ranked"], "duplicates": chk["duplicates"],
                    "region_ready": chk["complete"] and bool(s and s.scope == "domestic"),
                    "problems": chk["problems"] + ([] if not s or s.scope == "domestic" else
                                                   ["전국(국내) 순위가 아니라 권역 내 위치는 계산하지 않습니다."])})
    return out


@router.get("/admin/ranking-editions/preview")
def admin_ranking_preview(source_id: int = Query(...), field_name: str = Query(..., max_length=80),
                          base_year: int = Query(...), db: Session = Depends(get_db),
                          user: User = Depends(require_admin)):
    """전국 순위와 권역별 위치를 나란히 — 공개 전에 계산 결과를 확인한다."""
    from .universities import pct_label
    s = db.get(RankingSource, source_id)
    if not s:
        raise HTTPException(status_code=404, detail="순위 출처를 찾을 수 없습니다.")
    groups, _smap = region_config(db)
    chk = edition_check(db, source_id, field_name, base_year)
    pos = region_positions(db, source_id, field_name, base_year, check=chk) \
        if s.scope == "domestic" else {"available": False, "problems": ["전국(국내) 순위만 권역 내 위치를 계산합니다."]}
    regions = []
    if pos["available"]:
        for g in groups:
            blk = pos["regions"].get(g.code)
            if not blk:
                continue
            regions.append({"code": g.code, "name": g.name, "region_total": blk["region_total"],
                            "rows": [{**r, "percentile_label": pct_label(r["percentile_min"], r["percentile_max"])}
                                     for r in blk["rows"]]})
    return {"source": {"id": s.id, "provider": s.provider, "system_name": s.system_name, "scope": s.scope},
            "field_name": field_name, "base_year": base_year, "check": {k: chk[k] for k in (
                "rows", "groups", "total_ranked", "complete", "problems", "duplicates")},
            "available": pos["available"], "problems": pos.get("problems", []), "regions": regions,
            "note": REGION_POS_NOTE}


@router.get("/admin/metric-region-preview")
def admin_metric_preview(code: str = Query(..., max_length=40), source: str = Query(..., max_length=120),
                         base_year: int = Query(...), db: Session = Depends(get_db),
                         user: User = Depends(require_admin)):
    st = db.get(MetricRankSetting, code)
    groups, smap = region_config(db)
    hib = st.higher_is_better if st else True
    out = []
    for g in groups:
        ranks, n = metric_region_rank(db, code, source, base_year, g.code, hib, smap)
        if n:
            out.append({"code": g.code, "name": g.name, "region_total": n, "rows": ranks})
    return {"code": code, "source": source, "base_year": base_year, "higher_is_better": hib,
            "enabled": bool(st and st.enabled), "regions": out, "note": METRIC_NOTE}
