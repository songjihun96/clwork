"""UDJ 자체 대학 비교 평가 (2026-10).

**공식 대학 순위가 아니다.** 정부·평가 기관이 인증한 서열이 아니라, 공개된 공시 지표를
UDJ 가 정한(공개한) 기준으로 비교한 결과다. 모든 응답에 이 사실(DISCLAIMER)을 싣는다.

모델(eval_models) — 버전마다 영역(eval_areas)·지표(eval_indicators)·가중치를 고정한다.
  · 초안(draft)만 고칠 수 있다. 공개(published)한 모델은 바꿀 수 없고, 바꾸려면 새 버전을 만든다.
  · 켠 지표의 가중치 합계가 100 이 아니거나 필수 설정이 빠지면 공개를 막는다.
  · 같은 원본 지표(코드+출처)를 두 번 쓰지 못한다(중복 가중 방지).
산출(eval_runs · eval_results) — 산출할 때마다 새 회차로 남긴다. 예전 회차를 덮어쓰지 않는다.
  · 미리보기로 만들고, 관리자가 확인해 공개한다(공개된 모델의 회차만 공개 가능).

**점수 계산**
  1) 비교 집단 = 같은 모델 · 같은 세부 학교 유형(일반대학·전문대학 …). 유형을 섞지 않는다.
  2) 지표마다: 같은 지표 코드·출처·기준 연도(·공시 연도)·단위의 '검증된' 원본 값이 있는 대학만.
     단위가 다른 값은 쓰지 않고 요약에 '단위 불일치'로 센다.
     값의 순위(공동 순위: 같은 값 = 같은 순위, 1·2·2·4) → 지표 점수 = 100 × (N − 순위) ÷ (N − 1)
     낮을수록 좋은 지표는 오름차순으로 순위를 매긴다. N = 1 이면 점수를 내지 않는다.
  3) 값이 없으면 0점이 아니라 '없음'이다. 최저값·평균값으로 채우지 않는다.
  4) 종합 점수 = Σ(지표 점수 × 가중치) ÷ Σ(실제 적용한 가중치)
     · 필수 지표가 하나라도 없으면 종합 점수를 내지 않는다(평가 데이터 부족, 사유 표시)
     · 적용한 가중치 합계가 기준(min_weight_coverage, 기본 80%) 미만이어도 내지 않는다
  5) 영역 점수 = 그 영역 지표만으로 같은 방식. 지표가 하나도 없으면 '없음'.
  6) 전국 순위 = 집단 안 종합 점수 내림차순(소수 둘째 자리까지 같으면 공동 순위).
     권역 순위 = 같은 종합 점수로 같은 집단·같은 권역 대학끼리 다시 매긴 순위(가중치는 그대로).
     상위 % = 순위 ÷ 비교 대상 수 × 100. 비교 대상이 min_group_size(기본 10) 미만이면 순위·백분위를 숨긴다.
  7) 지표 데이터 확보율(집단 안 값이 있는 대학 ÷ 집단 대학)이 기준(기본 80%) 미만인 지표가 있으면
     공개할 때 관리자가 확인(acknowledge)해야 한다.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import require_admin
from .database import get_db
from .models import (
    EvalArea,
    EvalIndicator,
    EvalModel,
    EvalResult,
    EvalRun,
    University,
    UniversityMetric,
    User,
)

router = APIRouter(prefix="/api", tags=["university-eval"])

DISCLAIMER = ("UDJ 자체 비교 지표입니다. 정부나 평가 기관이 인증한 공식 대학 순위가 아니며, 공개된 공시 지표를 "
              "아래 기준(지표·가중치)으로 같은 유형의 대학끼리 비교한 상대적 위치입니다. 대학의 교육 품질 전체를 나타내지 않습니다.")
REGION_NOTE = "권역 순위는 전국 비교와 같은 점수로, 같은 권역·같은 유형 대학끼리만 다시 매긴 순위입니다."
STATUS_LABEL = {"ranked": "평가 결과 공개", "insufficient": "평가 데이터 부족", "excluded": "평가 대상 제외",
                "not_evaluated": "순위 정보 없음", "pending": "데이터 검증 중", "restricted": "비교 대상 부족"}

# 초기 제안 모델. 실제 원본 지표(코드·출처·단위·기준 연도)를 연결하고 검증한 뒤에 켠다 — 처음엔 모두 꺼져 있다.
DEFAULT_AREAS = [("EDU_ENV", "교육 환경"), ("OUTCOME", "학생 성과"), ("ADMISSION", "입학 경쟁력"),
                 ("SUPPORT", "학생 지원"), ("RESEARCH", "연구 역량")]
DEFAULT_INDICATORS = [
    ("EDU_ENV", "FT_FACULTY_RATE", "전임교원 확보율", 12, "higher", "%", "전임교원 수 ÷ 법정 교원 수"),
    ("EDU_ENV", "STUDENTS_PER_FACULTY", "전임교원 1인당 학생 수", 8, "lower", "명", "적을수록 교원 1명이 맡는 학생이 적다"),
    ("EDU_ENV", "EDU_COST_PER_STUDENT", "학생 1인당 교육비", 10, "higher", "원", ""),
    ("OUTCOME", "EMPLOYMENT_RATE", "취업률", 15, "higher", "%", "공시 정의·분모를 확인한 값만"),
    ("OUTCOME", "ENROLLED_FILL_RATE", "재학생 충원율", 10, "higher", "%", ""),
    ("OUTCOME", "DROPOUT_RATE", "중도탈락 학생 비율", 5, "lower", "%", "낮을수록 높은 점수"),
    ("ADMISSION", "FRESHMAN_FILL_RATE", "신입생 충원율", 10, "higher", "%", ""),
    ("ADMISSION", "COMPETITION_RATE", "정원내 신입생 경쟁률", 5, "higher", "대1",
     "입학 경쟁 상황을 나타내며, 교육의 질을 직접 보여 주지는 않는다"),
    ("SUPPORT", "SCHOLARSHIP_PER_STUDENT", "학생 1인당 장학금", 10, "higher", "원", ""),
    ("SUPPORT", "TUITION_BURDEN", "등록금 부담 지표", 5, "lower", "원", "등록금 부담이 낮을수록 높은 점수"),
    ("RESEARCH", "RESEARCH_PER_FACULTY", "전임교원 1인당 연구비", 10, "higher", "원", ""),
]


def _r(x: Optional[float], n: int = 2) -> Optional[float]:
    from .universities import _r1
    if x is None:
        return None
    return _r1(x) if n == 1 else float(f"{x:.{n}f}")


def effective_type(u: University) -> str:
    from .universities import institution_type_of
    return u.institution_type or institution_type_of("", u.university_type)


def types_of(m: EvalModel) -> List[str]:
    return [t.strip() for t in (m.institution_types or "").split(",") if t.strip()]


def competition_ranks(values: List[Tuple[int, float]], higher_is_better: bool) -> Dict[int, int]:
    """[(id, 값)] → {id: 순위}. 같은 값은 같은 순위(1·2·2·4)."""
    out = {}
    for i, v in values:
        better = sum(1 for _j, w in values if (w > v if higher_is_better else w < v))
        out[i] = better + 1
    return out


# ══════════════════════════════════════════════════════════════
#  모델 검증
# ══════════════════════════════════════════════════════════════
def model_parts(db: Session, m: EvalModel) -> Tuple[List[EvalArea], List[EvalIndicator]]:
    areas = db.query(EvalArea).filter(EvalArea.model_id == m.id).order_by(EvalArea.sort_order).all()
    inds = db.query(EvalIndicator).filter(EvalIndicator.model_id == m.id).order_by(EvalIndicator.sort_order).all()
    return areas, inds


def validate_model(db: Session, m: EvalModel) -> dict:
    areas, inds = model_parts(db, m)
    codes = {a.code for a in areas}
    errors, warnings = [], []
    on = [i for i in inds if i.enabled]
    if not types_of(m):
        errors.append("평가할 세부 학교 유형을 하나 이상 정해 주세요(예: 일반대학).")
    if not on:
        errors.append("켜진 지표가 없습니다.")
    total = sum(i.weight for i in on)
    if abs(total - 100.0) > 1e-6:
        errors.append(f"켜진 지표의 가중치 합계가 {total:g}점입니다. 100점이어야 공개할 수 있습니다.")
    seen = {}
    for i in on:
        tag = f"[{i.name}]"
        if i.area_code not in codes:
            errors.append(f"{tag} 영역이 없습니다({i.area_code}).")
        if not i.metric_code or not i.metric_source:
            errors.append(f"{tag} 원본 지표 코드·출처를 연결해 주세요.")
        if not i.unit:
            errors.append(f"{tag} 단위를 정해 주세요(다른 단위 값과 섞지 않으려고).")
        if not i.base_year:
            errors.append(f"{tag} 기준 연도를 정해 주세요.")
        elif i.base_year > m.eval_year:
            errors.append(f"{tag} 기준 연도({i.base_year})가 평가 연도({m.eval_year})보다 늦습니다.")
        if i.direction not in ("higher", "lower"):
            errors.append(f"{tag} 점수 방향은 higher/lower 입니다.")
        if i.weight <= 0:
            errors.append(f"{tag} 켠 지표의 가중치는 0보다 커야 합니다.")
        key = (i.metric_code, i.metric_source)
        if i.metric_code and key in seen:
            errors.append(f"{tag} 원본 지표가 [{seen[key]}]와 같습니다(같은 지표를 두 번 가중할 수 없음).")
        seen[key] = i.name
        if i.metric_code:
            have = db.query(UniversityMetric.unit).filter(
                UniversityMetric.code == i.metric_code, UniversityMetric.source == i.metric_source,
                UniversityMetric.base_year == i.base_year).distinct().all()
            units = {u or "" for (u,) in have}
            if not units:
                warnings.append(f"{tag} 연결한 원본 지표 값이 아직 없습니다.")
            elif units - {i.unit}:
                warnings.append(f"{tag} 원본 값 중 단위가 다른 것({', '.join(sorted(units - {i.unit}))})은 쓰지 않습니다.")
    years = {i.base_year for i in on if i.base_year}
    if len(years) > 1:
        warnings.append(f"지표마다 기준 연도가 다릅니다({', '.join(map(str, sorted(years)))}). 화면에 지표별 기준 연도가 표시됩니다.")
    if m.min_group_size < 2:
        errors.append("비교 대상 최소 수는 2 이상이어야 합니다.")
    for k in ("min_coverage", "min_weight_coverage"):
        if not 0 <= getattr(m, k) <= 100:
            errors.append(f"{k} 는 0~100 사이여야 합니다.")
    req_w = sum(i.weight for i in on if i.required)
    if on and not any(i.required for i in on):
        warnings.append("필수 지표가 없습니다. 적용 가중치 기준만으로 평가 대상을 정합니다.")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "weight_total": total,
            "required_weight": req_w, "enabled": len(on)}


# ══════════════════════════════════════════════════════════════
#  산출
# ══════════════════════════════════════════════════════════════
def compute_run(db: Session, m: EvalModel, actor: Optional[User] = None) -> EvalRun:
    from .university_regions import region_config, region_of
    v = validate_model(db, m)
    if not v["ok"]:
        raise HTTPException(status_code=422, detail="모델 검증 실패: " + " / ".join(v["errors"]))
    areas, inds = model_parts(db, m)
    on = [i for i in inds if i.enabled]
    _groups, smap = region_config(db)
    types = types_of(m)
    unis = [u for u in db.query(University).filter(University.is_active.is_(True)).all()
            if effective_type(u) in types]
    by_type: Dict[str, List[University]] = {t: [] for t in types}
    for u in unis:
        by_type[effective_type(u)].append(u)

    run = EvalRun(model_id=m.id, status="preview", computed_by=actor.id if actor else None)
    db.add(run)
    db.flush()
    summary = {"model": {"id": m.id, "name": m.name, "version": m.version, "eval_year": m.eval_year,
                         "indicators": [{"code": i.code, "name": i.name, "area": i.area_code, "weight": i.weight,
                                         "direction": i.direction, "unit": i.unit, "base_year": i.base_year,
                                         "metric_code": i.metric_code, "metric_source": i.metric_source,
                                         "required": i.required} for i in on]},
               "groups": {}, "unit_mismatch": {}, "low_coverage": []}

    for t, members in by_type.items():
        ids = {u.id for u in members}
        ind_data: Dict[str, dict] = {}
        for i in on:
            q = db.query(UniversityMetric).filter(
                UniversityMetric.code == i.metric_code, UniversityMetric.source == i.metric_source,
                UniversityMetric.base_year == i.base_year, UniversityMetric.verify_status == "verified",
                UniversityMetric.university_id.in_(list(ids) or [-1]))
            if i.disclosure_year:
                q = q.filter(UniversityMetric.disclosure_year == i.disclosure_year)
            vals, mismatch = {}, 0
            for row in q.all():
                if (row.unit or "").strip() != i.unit:
                    mismatch += 1
                    continue
                vals[row.university_id] = row.value
            if mismatch:
                summary["unit_mismatch"][i.code] = summary["unit_mismatch"].get(i.code, 0) + mismatch
            n = len(vals)
            ranks = competition_ranks(list(vals.items()), i.direction == "higher")
            scores = {uid: (100.0 * (n - rk) / (n - 1) if n > 1 else None) for uid, rk in ranks.items()}
            cov = (n * 100.0 / len(members)) if members else 0.0
            thr = i.min_coverage if i.min_coverage is not None else m.min_coverage
            ind_data[i.code] = {"vals": vals, "ranks": ranks, "scores": scores, "n": n, "coverage": cov,
                                "low": cov < thr}
            if cov < thr and members:
                summary["low_coverage"].append({"group": t, "indicator": i.code, "name": i.name,
                                                "coverage": _r(cov, 1), "threshold": thr})

        results: List[EvalResult] = []
        for u in members:
            per, avail_w, missing_req = {}, 0.0, []
            weighted = 0.0
            for i in on:
                d = ind_data[i.code]
                sc = d["scores"].get(u.id)
                per[i.code] = {"name": i.name, "area": i.area_code, "weight": i.weight, "direction": i.direction,
                               "value": d["vals"].get(u.id), "unit": i.unit, "rank": d["ranks"].get(u.id),
                               "n": d["n"], "score": _r(sc), "base_year": i.base_year,
                               "source": i.metric_source}
                if sc is None:
                    if i.required:
                        missing_req.append(i.name)
                    continue
                avail_w += i.weight
                weighted += sc * i.weight
            cov_w = avail_w  # 가중치 합계 100 기준이라 그대로 %
            area_scores = {}
            for a in areas:
                aw = [(per[i.code]["score"], i.weight) for i in on if i.area_code == a.code
                      and per[i.code]["score"] is not None]
                tw = sum(w for _s, w in aw)
                area_scores[a.code] = _r(sum(s * w for s, w in aw) / tw) if tw else None
            r = EvalResult(run_id=run.id, university_id=u.id, institution_type=t,
                           indicator_scores=json.dumps(per, ensure_ascii=False),
                           area_scores=json.dumps(area_scores, ensure_ascii=False),
                           weight_coverage=_r(cov_w, 1), region_code=region_of(u, smap) or "")
            if missing_req:
                r.status, r.reason = "insufficient", "필수 지표 데이터 없음: " + ", ".join(missing_req)
            elif avail_w <= 0:
                r.status, r.reason = "insufficient", "평가할 지표 데이터가 없습니다."
            elif cov_w < m.min_weight_coverage:
                r.status = "insufficient"
                r.reason = f"데이터가 있는 지표의 가중치 합계 {cov_w:g}점이 기준({m.min_weight_coverage:g}점)보다 적습니다."
            else:
                r.status, r.total_score = "ranked", _r(weighted / avail_w)
            results.append(r)

        ranked = [r for r in results if r.status == "ranked"]
        nr = competition_ranks([(r.university_id, round(r.total_score, 2)) for r in ranked], True)
        n = len(ranked)
        for r in ranked:
            r.national_rank, r.national_n = nr[r.university_id], n
            r.national_percentile = _r(r.national_rank * 100.0 / n, 1)
            r.rank_restricted = n < m.min_group_size
        by_region: Dict[str, List[EvalResult]] = {}
        for r in ranked:
            if r.region_code:
                by_region.setdefault(r.region_code, []).append(r)
        for code, rs in by_region.items():
            rr = competition_ranks([(x.university_id, round(x.total_score, 2)) for x in rs], True)
            for x in rs:
                x.region_rank, x.region_n = rr[x.university_id], len(rs)
                x.region_percentile = _r(x.region_rank * 100.0 / len(rs), 1)
                x.region_restricted = len(rs) < m.min_group_size
        db.add_all(results)
        summary["groups"][t] = {
            "universities": len(members), "ranked": n,
            "insufficient": sum(1 for r in results if r.status == "insufficient"),
            "rank_restricted": n < m.min_group_size,
            "coverage": {i.code: _r(ind_data[i.code]["coverage"], 1) for i in on},
            "regions": {k: len(v) for k, v in by_region.items()},
            "no_region": sum(1 for r in ranked if not r.region_code),
            "ties": n - len(set(nr.values())),
        }
    run.summary = json.dumps(summary, ensure_ascii=False)
    db.commit()
    return run


# ══════════════════════════════════════════════════════════════
#  출력
# ══════════════════════════════════════════════════════════════
def model_out(db: Session, m: EvalModel, public: bool = False) -> dict:
    areas, inds = model_parts(db, m)
    ind_list = [{"code": i.code, "name": i.name, "area_code": i.area_code, "description": i.description or "",
                 "metric_code": i.metric_code or "", "metric_source": i.metric_source or "",
                 "source_field": i.source_field or "", "unit": i.unit or "", "base_year": i.base_year,
                 "disclosure_year": i.disclosure_year, "direction": i.direction, "weight": i.weight,
                 "required": i.required, "min_coverage": i.min_coverage, "enabled": i.enabled,
                 "sort_order": i.sort_order}
                for i in inds if (i.enabled or not public)]
    weights = {a.code: sum(i["weight"] for i in ind_list if i["area_code"] == a.code and i["enabled"]) for a in areas}
    return {"id": m.id, "name": m.name, "version": m.version, "label": f"{m.name} v{m.version}",
            "description": m.description or "", "status": m.status, "eval_year": m.eval_year,
            "institution_types": types_of(m), "min_coverage": m.min_coverage,
            "min_weight_coverage": m.min_weight_coverage, "min_group_size": m.min_group_size,
            "based_on_id": m.based_on_id, "published_at": m.published_at, "updated_at": m.updated_at,
            "areas": [{"code": a.code, "name": a.name, "description": a.description or "",
                       "sort_order": a.sort_order, "weight": weights.get(a.code, 0)} for a in areas],
            "indicators": ind_list, "disclaimer": DISCLAIMER,
            "method": ("지표 점수 = 100 × (N − 순위) ÷ (N − 1), N = 같은 유형에서 그 지표 값이 있는 대학 수(같은 값은 같은 순위). "
                       "종합 점수 = Σ(지표 점수 × 가중치) ÷ Σ(실제 적용한 가중치). 값이 없는 지표는 0점이 아니라 계산에서 빠집니다. "
                       f"필수 지표가 없거나 적용 가중치가 {m.min_weight_coverage:g}점 미만이면 종합 점수를 내지 않습니다. "
                       f"비교 대상이 {m.min_group_size}곳 미만이면 순위·상위 %를 표시하지 않습니다."),
            "region_note": REGION_NOTE}


def result_out(r: EvalResult, public: bool = True, region_names: Optional[Dict[str, str]] = None) -> dict:
    out = {"university_id": r.university_id, "institution_type": r.institution_type, "status": r.status,
           "status_label": STATUS_LABEL.get(r.status, r.status), "reason": r.reason or "",
           "total_score": r.total_score, "weight_coverage": r.weight_coverage,
           "area_scores": json.loads(r.area_scores or "{}"),
           "indicators": json.loads(r.indicator_scores or "{}"),
           "region_code": r.region_code, "region_name": (region_names or {}).get(r.region_code, ""),
           "national_n": r.national_n, "region_n": r.region_n,
           "rank_restricted": r.rank_restricted, "region_restricted": r.region_restricted}
    hide_nat = public and r.rank_restricted
    hide_reg = public and r.region_restricted
    out.update({
        "national_rank": None if hide_nat else r.national_rank,
        "national_percentile": None if hide_nat else r.national_percentile,
        "region_rank": None if hide_reg else r.region_rank,
        "region_percentile": None if hide_reg else r.region_percentile,
    })
    if r.status == "ranked" and hide_nat:
        out["status_label"] = STATUS_LABEL["restricted"]
    return out


def latest_public_run(db: Session, model_id: int) -> Optional[EvalRun]:
    return (db.query(EvalRun).filter(EvalRun.model_id == model_id, EvalRun.status == "published")
            .order_by(EvalRun.published_at.desc(), EvalRun.id.desc()).first())


def public_models(db: Session) -> List[EvalModel]:
    return db.query(EvalModel).filter(EvalModel.status == "published").order_by(EvalModel.published_at.desc()).all()


def university_evaluations(db: Session, u: University) -> List[dict]:
    """대학 상세·카드용 — 공개된 모델마다 가장 최근 공개 회차의 이 대학 결과."""
    from .university_regions import region_config
    groups, _ = region_config(db)
    names = {g.code: g.name for g in groups}
    out = []
    for m in public_models(db):
        run = latest_public_run(db, m.id)
        base = {"model": {"id": m.id, "label": f"{m.name} v{m.version}", "eval_year": m.eval_year},
                "disclaimer": DISCLAIMER}
        if not run:
            out.append({**base, "status": "pending", "status_label": STATUS_LABEL["pending"]})
            continue
        r = db.query(EvalResult).filter(EvalResult.run_id == run.id, EvalResult.university_id == u.id).first()
        if not r:
            t = effective_type(u)
            reason = (f"이 모델은 {', '.join(types_of(m))} 유형만 비교합니다(이 대학: {t})."
                      if t not in types_of(m) else "평가 당시 대상 목록에 없었습니다.")
            out.append({**base, "status": "excluded", "status_label": STATUS_LABEL["excluded"], "reason": reason,
                        "computed_at": run.published_at})
            continue
        out.append({**base, **result_out(r, True, names), "computed_at": run.published_at,
                    "areas": model_out(db, m, True)["areas"]})
    return out


def eval_summary(db: Session, university_ids: List[int]) -> Dict[int, dict]:
    """카드에 붙일 짧은 요약(첫 번째 공개 모델 기준)."""
    ms = public_models(db)
    if not ms or not university_ids:
        return {}
    m = ms[0]
    run = latest_public_run(db, m.id)
    if not run:
        return {}
    from .university_regions import region_config
    groups, _ = region_config(db)
    names = {g.code: g.name for g in groups}
    rows = db.query(EvalResult).filter(EvalResult.run_id == run.id, EvalResult.university_id.in_(university_ids)).all()
    return {r.university_id: {**{k: v for k, v in result_out(r, True, names).items() if k != "indicators"},
                              "model_label": f"{m.name} v{m.version}", "eval_year": m.eval_year,
                              "disclaimer": DISCLAIMER} for r in rows}


# ══════════════════════════════════════════════════════════════
#  공개 API
# ══════════════════════════════════════════════════════════════
@router.get("/evaluations")
def list_evaluations(db: Session = Depends(get_db)):
    out = []
    for m in public_models(db):
        run = latest_public_run(db, m.id)
        out.append({**{k: v for k, v in model_out(db, m, True).items() if k not in ("indicators",)},
                    "computed_at": run.published_at if run else None, "has_results": bool(run)})
    return {"items": out, "disclaimer": DISCLAIMER}


@router.get("/evaluations/{model_id}")
def evaluation_detail(model_id: int, db: Session = Depends(get_db)):
    m = db.get(EvalModel, model_id)
    if not m or m.status != "published":
        raise HTTPException(status_code=404, detail="공개된 평가 모델이 아닙니다.")
    run = latest_public_run(db, m.id)
    s = json.loads(run.summary or "{}") if run else {}
    return {**model_out(db, m, True), "computed_at": run.published_at if run else None,
            "groups": {t: {"universities": g["universities"], "ranked": g["ranked"],
                           "rank_restricted": g["rank_restricted"], "coverage": g["coverage"]}
                       for t, g in s.get("groups", {}).items()}}


@router.get("/evaluations/{model_id}/rankings")
def evaluation_rankings(model_id: int, institution_type: str = Query("", max_length=30),
                        region: str = Query("", max_length=20), page: int = Query(1, ge=1, le=1000),
                        size: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)):
    """공개 회차의 순위표. 비교 대상 부족 집단은 순위·백분위를 숨긴다."""
    from .universities import univ_public
    from .university_regions import region_config
    m = db.get(EvalModel, model_id)
    if not m or m.status != "published":
        raise HTTPException(status_code=404, detail="공개된 평가 모델이 아닙니다.")
    run = latest_public_run(db, m.id)
    if not run:
        return {"items": [], "total": 0, "status": "pending", "status_label": STATUS_LABEL["pending"],
                "disclaimer": DISCLAIMER}
    t = institution_type or (types_of(m)[0] if types_of(m) else "")
    q = db.query(EvalResult, University).join(University, University.id == EvalResult.university_id).filter(
        EvalResult.run_id == run.id, EvalResult.institution_type == t, EvalResult.status == "ranked")
    order = EvalResult.national_rank
    if region:
        q = q.filter(EvalResult.region_code == region)
        order = EvalResult.region_rank
    total = q.count()
    rows = q.order_by(order, University.name).offset((page - 1) * size).limit(size).all()
    groups, _ = region_config(db)
    names = {g.code: g.name for g in groups}
    return {"model": {"id": m.id, "label": f"{m.name} v{m.version}", "eval_year": m.eval_year},
            "institution_type": t, "region": region, "region_name": names.get(region, ""),
            "computed_at": run.published_at, "total": total, "page": page, "size": size,
            "items": [{"university": univ_public(u), **{k: v for k, v in result_out(r, True, names).items()
                                                       if k != "indicators"}} for r, u in rows],
            "disclaimer": DISCLAIMER, "region_note": REGION_NOTE}


# ══════════════════════════════════════════════════════════════
#  관리자 API
# ══════════════════════════════════════════════════════════════
class AreaIn(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=40)
    description: str = Field("", max_length=300)


class IndicatorIn(BaseModel):
    area_code: str = Field(min_length=1, max_length=30)
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    metric_code: str = Field("", max_length=40)
    metric_source: str = Field("", max_length=120)
    source_field: str = Field("", max_length=120)
    unit: str = Field("", max_length=20)
    base_year: Optional[int] = Field(None, ge=2000, le=2100)
    disclosure_year: Optional[int] = Field(None, ge=2000, le=2100)
    direction: str = "higher"
    weight: float = Field(0, ge=0, le=100)
    required: bool = False
    min_coverage: Optional[float] = Field(None, ge=0, le=100)
    enabled: bool = False


class ModelIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=4000)
    eval_year: int = Field(ge=2000, le=2100)
    institution_types: List[str] = []
    min_coverage: float = Field(80, ge=0, le=100)
    min_weight_coverage: float = Field(80, ge=0, le=100)
    min_group_size: int = Field(10, ge=2, le=1000)
    areas: List[AreaIn] = Field(default_factory=list, max_length=20)
    indicators: List[IndicatorIn] = Field(default_factory=list, max_length=60)
    reason: str = Field("", max_length=300)


class CreateIn(BaseModel):
    name: str = Field("UDJ 대학 비교", min_length=1, max_length=80)
    eval_year: int = Field(ge=2000, le=2100)
    template: bool = True


def _own_model(db: Session, model_id: int) -> EvalModel:
    m = db.get(EvalModel, model_id)
    if not m:
        raise HTTPException(status_code=404, detail="평가 모델을 찾을 수 없습니다.")
    return m


def _write_parts(db: Session, m: EvalModel, areas: List[AreaIn], inds: List[IndicatorIn]) -> None:
    acodes = [a.code.strip() for a in areas]
    if len(set(acodes)) != len(acodes):
        raise HTTPException(status_code=422, detail="영역 코드가 겹칩니다.")
    icodes = [i.code.strip() for i in inds]
    if len(set(icodes)) != len(icodes):
        raise HTTPException(status_code=422, detail="지표 코드가 겹칩니다.")
    for i in inds:
        if i.area_code not in acodes:
            raise HTTPException(status_code=422, detail=f"[{i.name}] 영역 '{i.area_code}'이 없습니다.")
        if i.direction not in ("higher", "lower"):
            raise HTTPException(status_code=422, detail=f"[{i.name}] 점수 방향은 higher/lower 입니다.")
    db.query(EvalIndicator).filter(EvalIndicator.model_id == m.id).delete()
    db.query(EvalArea).filter(EvalArea.model_id == m.id).delete()
    for n, a in enumerate(areas):
        db.add(EvalArea(model_id=m.id, code=a.code.strip(), name=a.name.strip(), description=a.description,
                        sort_order=n))
    for n, i in enumerate(inds):
        db.add(EvalIndicator(model_id=m.id, sort_order=n, **{**i.model_dump(), "code": i.code.strip(),
                                                              "unit": i.unit.strip(),
                                                              "metric_source": i.metric_source.strip(),
                                                              "metric_code": i.metric_code.strip()}))


@router.get("/admin/eval-models")
def admin_eval_models(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .universities import INSTITUTION_TYPES
    rows = db.query(EvalModel).order_by(EvalModel.name, EvalModel.version.desc()).all()
    out = []
    for m in rows:
        run = latest_public_run(db, m.id)
        out.append({"id": m.id, "name": m.name, "version": m.version, "status": m.status, "eval_year": m.eval_year,
                    "published_at": m.published_at, "updated_at": m.updated_at,
                    "public_run_at": run.published_at if run else None,
                    "validation": validate_model(db, m)})
    return {"items": out, "institution_types": INSTITUTION_TYPES}


@router.post("/admin/eval-models")
def admin_create_eval_model(payload: CreateIn, request: Request, db: Session = Depends(get_db),
                            user: User = Depends(require_admin)):
    """새 모델(초안). template=true 면 제안 영역·지표(모두 꺼짐)로 시작한다 — 실제 원본 지표를 연결하고 켠다."""
    from .universities import _audit, log_change
    last = db.query(EvalModel).filter(EvalModel.name == payload.name).order_by(EvalModel.version.desc()).first()
    m = EvalModel(name=payload.name.strip(), version=(last.version + 1) if last else 1, eval_year=payload.eval_year,
                  institution_types="일반대학", created_by=user.id,
                  description="공개된 공시 지표로 같은 유형의 대학을 비교하는 UDJ 자체 지표입니다.")
    db.add(m)
    db.flush()
    if payload.template:
        _write_parts(db, m, [AreaIn(code=c, name=n) for c, n in DEFAULT_AREAS],
                     [IndicatorIn(area_code=a, code=c, name=n, weight=w, direction=d, unit=u, description=desc,
                                  metric_code=c, enabled=False)
                      for a, c, n, w, d, u, desc in DEFAULT_INDICATORS])
    log_change(db, user, "eval_model", m.id, "create", None, {"name": m.name, "version": m.version})
    db.commit()
    _audit(db, request, user, "eval.model_create", "eval_model", m.id, f"{m.name} v{m.version}")
    return model_out(db, m)


@router.get("/admin/eval-models/{model_id}")
def admin_eval_model(model_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    m = _own_model(db, model_id)
    runs = db.query(EvalRun).filter(EvalRun.model_id == m.id).order_by(EvalRun.computed_at.desc()).limit(20).all()
    return {**model_out(db, m), "validation": validate_model(db, m),
            "runs": [run_out(r) for r in runs]}


@router.put("/admin/eval-models/{model_id}")
def admin_update_eval_model(model_id: int, payload: ModelIn, request: Request, db: Session = Depends(get_db),
                            user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    m = _own_model(db, model_id)
    if m.status != "draft":
        raise HTTPException(status_code=409, detail="공개된 모델은 고칠 수 없습니다. '새 버전 만들기'로 바꿔 주세요.")
    before = model_out(db, m)
    m.name, m.description, m.eval_year = payload.name.strip(), payload.description, payload.eval_year
    m.institution_types = ",".join(t.strip() for t in payload.institution_types if t.strip())[:300]
    m.min_coverage, m.min_weight_coverage = payload.min_coverage, payload.min_weight_coverage
    m.min_group_size = payload.min_group_size
    _write_parts(db, m, payload.areas, payload.indicators)
    m.updated_at = datetime.utcnow()
    db.flush()
    log_change(db, user, "eval_model", m.id, "update", before, model_out(db, m), payload.reason)
    db.commit()
    _audit(db, request, user, "eval.model_update", "eval_model", m.id, f"{m.name} v{m.version}")
    return {**model_out(db, m), "validation": validate_model(db, m)}


@router.post("/admin/eval-models/{model_id}/publish")
def admin_publish_eval_model(model_id: int, request: Request, db: Session = Depends(get_db),
                             user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    m = _own_model(db, model_id)
    if m.status != "draft":
        raise HTTPException(status_code=409, detail="초안만 공개할 수 있습니다.")
    v = validate_model(db, m)
    if not v["ok"]:
        raise HTTPException(status_code=422, detail="공개할 수 없습니다: " + " / ".join(v["errors"]))
    m.status, m.published_at = "published", datetime.utcnow()
    log_change(db, user, "eval_model", m.id, "publish", None, {"weight_total": v["weight_total"]})
    db.commit()
    _audit(db, request, user, "eval.model_publish", "eval_model", m.id, f"{m.name} v{m.version}")
    return model_out(db, m)


@router.post("/admin/eval-models/{model_id}/new-version")
def admin_new_version(model_id: int, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_admin)):
    """같은 이름의 다음 버전(초안)을 만든다. 예전 버전·회차는 그대로 남는다."""
    from .universities import _audit, log_change
    src = _own_model(db, model_id)
    last = db.query(EvalModel).filter(EvalModel.name == src.name).order_by(EvalModel.version.desc()).first()
    m = EvalModel(name=src.name, version=last.version + 1, description=src.description, eval_year=src.eval_year,
                  institution_types=src.institution_types, min_coverage=src.min_coverage,
                  min_weight_coverage=src.min_weight_coverage, min_group_size=src.min_group_size,
                  based_on_id=src.id, created_by=user.id)
    db.add(m)
    db.flush()
    areas, inds = model_parts(db, src)
    for a in areas:
        db.add(EvalArea(model_id=m.id, code=a.code, name=a.name, description=a.description, sort_order=a.sort_order))
    for i in inds:
        db.add(EvalIndicator(model_id=m.id, **{c.name: getattr(i, c.name) for c in EvalIndicator.__table__.columns
                                                if c.name not in ("id", "model_id")}))
    log_change(db, user, "eval_model", m.id, "create", None, {"based_on": src.id, "version": m.version})
    db.commit()
    _audit(db, request, user, "eval.model_version", "eval_model", m.id, f"{m.name} v{m.version}")
    return model_out(db, m)


@router.post("/admin/eval-models/{model_id}/archive")
def admin_archive_model(model_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .universities import log_change
    m = _own_model(db, model_id)
    if m.status != "published":
        raise HTTPException(status_code=409, detail="공개된 모델만 보관할 수 있습니다.")
    m.status = "archived"
    log_change(db, user, "eval_model", m.id, "archive", None, None)
    db.commit()
    return model_out(db, m)


@router.delete("/admin/eval-models/{model_id}")
def admin_delete_model(model_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .universities import log_change
    m = _own_model(db, model_id)
    if m.status != "draft":
        raise HTTPException(status_code=409, detail="초안만 지울 수 있습니다(공개한 모델은 보관).")
    for run in db.query(EvalRun).filter(EvalRun.model_id == m.id).all():
        db.query(EvalResult).filter(EvalResult.run_id == run.id).delete()
        db.delete(run)
    db.query(EvalIndicator).filter(EvalIndicator.model_id == m.id).delete()
    db.query(EvalArea).filter(EvalArea.model_id == m.id).delete()
    log_change(db, user, "eval_model", m.id, "delete", {"name": m.name, "version": m.version}, None)
    db.delete(m)
    db.commit()
    return {"ok": True}


def run_out(r: EvalRun) -> dict:
    s = json.loads(r.summary or "{}")
    return {"id": r.id, "model_id": r.model_id, "status": r.status, "computed_at": r.computed_at,
            "published_at": r.published_at, "publish_note": r.publish_note or "",
            "groups": s.get("groups", {}), "low_coverage": s.get("low_coverage", []),
            "unit_mismatch": s.get("unit_mismatch", {})}


@router.post("/admin/eval-models/{model_id}/runs")
def admin_compute(model_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """미리보기 산출. 사용자 요청과 섞이지 않게 관리자 화면에서만 돌린다."""
    from .universities import _audit
    m = _own_model(db, model_id)
    run = compute_run(db, m, user)
    _audit(db, request, user, "eval.compute", "eval_run", run.id, f"{m.name} v{m.version}")
    return run_out(run)


@router.get("/admin/eval-runs/{run_id}")
def admin_run_results(run_id: int, institution_type: str = Query("", max_length=30),
                      region: str = Query("", max_length=20),
                      status: str = Query("", pattern="^(|ranked|insufficient)$"),
                      page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                      db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .university_regions import region_config
    run = db.get(EvalRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="산출 회차를 찾을 수 없습니다.")
    q = db.query(EvalResult, University).join(University, University.id == EvalResult.university_id) \
        .filter(EvalResult.run_id == run.id)
    if institution_type:
        q = q.filter(EvalResult.institution_type == institution_type)
    if region:
        q = q.filter(EvalResult.region_code == region)
    if status:
        q = q.filter(EvalResult.status == status)
    total = q.count()
    rows = q.order_by(EvalResult.institution_type, EvalResult.national_rank.is_(None),
                      EvalResult.national_rank, University.name).offset((page - 1) * size).limit(size).all()
    groups, _ = region_config(db)
    names = {g.code: g.name for g in groups}
    return {**run_out(run), "total": total, "page": page, "size": size,
            "items": [{"name": u.name, "sido": u.sido or "", **result_out(r, False, names)} for r, u in rows]}


class RunPublishIn(BaseModel):
    acknowledge_low_coverage: bool = False
    note: str = Field("", max_length=300)


@router.post("/admin/eval-runs/{run_id}/publish")
def admin_publish_run(run_id: int, payload: RunPublishIn, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    run = db.get(EvalRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="산출 회차를 찾을 수 없습니다.")
    m = db.get(EvalModel, run.model_id)
    if not m or m.status != "published":
        raise HTTPException(status_code=422, detail="공개된 모델(초안 아님)의 산출 결과만 공개할 수 있습니다.")
    if run.status != "preview":
        raise HTTPException(status_code=409, detail="미리보기 회차만 공개할 수 있습니다.")
    low = json.loads(run.summary or "{}").get("low_coverage", [])
    if low and not payload.acknowledge_low_coverage:
        names = ", ".join(f"{x['name']}({x['group']} {x['coverage']}%)" for x in low[:5])
        raise HTTPException(status_code=422, detail=f"데이터 확보율이 기준 미만인 지표가 있습니다: {names}. 검토 후 확인을 체크해 주세요.")
    if low and not payload.note.strip():
        raise HTTPException(status_code=422, detail="확보율 기준 미만 지표를 포함해 공개하는 이유를 적어 주세요.")
    run.status, run.published_at, run.published_by = "published", datetime.utcnow(), user.id
    run.publish_note = payload.note.strip()
    log_change(db, user, "eval_run", run.id, "publish", None, {"model": m.id, "note": run.publish_note})
    db.commit()
    _audit(db, request, user, "eval.run_publish", "eval_run", run.id, run.publish_note)
    return run_out(run)


@router.post("/admin/eval-runs/{run_id}/hide")
def admin_hide_run(run_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .universities import _audit, log_change
    run = db.get(EvalRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="산출 회차를 찾을 수 없습니다.")
    run.status = "hidden"
    log_change(db, user, "eval_run", run.id, "hide", None, None)
    db.commit()
    _audit(db, request, user, "eval.run_hide", "eval_run", run.id, "")
    return run_out(run)


@router.get("/admin/eval-metric-candidates")
def admin_metric_candidates(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """지표를 원본 데이터에 연결할 때 고를 후보 — 코드·출처·단위·기준 연도별 검증된 값 개수."""
    from sqlalchemy import func
    rows = (db.query(UniversityMetric.code, UniversityMetric.name, UniversityMetric.source, UniversityMetric.unit,
                     UniversityMetric.base_year, func.count(UniversityMetric.id))
            .filter(UniversityMetric.verify_status == "verified")
            .group_by(UniversityMetric.code, UniversityMetric.name, UniversityMetric.source,
                      UniversityMetric.unit, UniversityMetric.base_year)
            .order_by(UniversityMetric.code, UniversityMetric.base_year.desc()).all())
    return [{"code": c, "name": n, "source": s, "unit": u or "", "base_year": y, "count": k}
            for c, n, s, u, y, k in rows]
