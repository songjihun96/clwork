"""직원 성과 지표. 서열이 아니라 배정·개선 참고용. 표본이 적으면 점수를 만들지 않는다."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from . import models as M
from .db import now, session

MIN_SAMPLE = 3

FORMULAS = {
    "completion_rate": "담당 하위 작업 중 REVIEW_REQUIRED/DONE 으로 끝난 비율 = 완료 / 종료된 담당 작업",
    "qa_pass_rate": "담당 업무 QA 실행 중 pass 비율(명령+QA 직원 점검)",
    "rework_rate": "담당 실행 중 재작업(rework) 실행 비율 = rework / (work + rework)",
    "error_rate": "실행 중 error/stale/interrupted 비율",
    "avg_minutes": "끝난 실행의 평균 소요 시간(분)",
    "collab_count": "참여한 협업(여러 직원이 함께한 업무) 수",
    "avg_difficulty": "담당 상위 업무 난이도 평균(팀장 판단 1~5)",
}


def compute(days: int = 30) -> dict:
    since: datetime = now() - timedelta(days=days)
    with session() as s:
        agents = list(s.scalars(select(M.Agent)))
        runs = list(s.scalars(select(M.AgentRun).where(M.AgentRun.started_at >= since, M.AgentRun.purpose != "verify")))
        subs = list(s.scalars(select(M.Task).where(M.Task.parent_id.isnot(None), M.Task.updated_at >= since)))
        parents = {t.id: t for t in s.scalars(select(M.Task).where(M.Task.parent_id.is_(None)))}
        qa = list(s.scalars(select(M.QARun).where(M.QARun.created_at >= since)))
    out = []
    for a in agents:
        ar = [r for r in runs if r.agent_id == a.id]
        mine = [t for t in subs if t.assignee_id == a.id and t.status in ("REVIEW_REQUIRED", "DONE", "PARTIAL", "FAILED", "BLOCKED")]
        done = [t for t in mine if t.status in ("REVIEW_REQUIRED", "DONE")]
        my_parents = {t.parent_id for t in mine}
        my_qa = [q for q in qa if q.task_id in my_parents and q.result in ("pass", "fail")]
        work = [r for r in ar if r.purpose in ("work", "rework")]
        finished = [r for r in ar if r.finished_at]
        collab = [pid for pid in my_parents
                  if len({t.assignee_id for t in subs if t.parent_id == pid}) > 1]
        diffs = [parents[p].difficulty for p in my_parents if p in parents and parents[p].difficulty]
        m = {
            "completion_rate": (len(done) / len(mine) if mine else None, len(mine)),
            "qa_pass_rate": (sum(q.result == "pass" for q in my_qa) / len(my_qa) if my_qa else None, len(my_qa)),
            "rework_rate": (sum(r.purpose == "rework" for r in work) / len(work) if work else None, len(work)),
            "error_rate": (sum(r.status in ("error", "stale", "interrupted") for r in ar) / len(ar) if ar else None, len(ar)),
            "avg_minutes": (sum((r.finished_at - r.started_at).total_seconds() for r in finished) / 60 / len(finished)
                            if finished else None, len(finished)),
            "collab_count": (float(len(collab)), len(my_parents)),
            "avg_difficulty": (sum(diffs) / len(diffs) if diffs else None, len(diffs)),
        } if mine or ar else {}
        metrics = {}
        for k, (v, n) in m.items():
            enough = n >= MIN_SAMPLE
            metrics[k] = {"value": round(v, 3) if (v is not None and enough) else None, "sample": n,
                          "status": "ok" if (v is not None and enough) else "평가 자료 부족"}
        cost = [r.cost_usd for r in ar if r.cost_usd is not None]
        out.append({"agent_id": a.id, "name": a.name, "role": a.role, "department_id": a.department_id,
                    "runs": len(ar), "metrics": metrics,
                    "cost_usd": round(sum(cost), 4) if cost else None,
                    "reliability": "평가 자료 부족" if len(ar) < MIN_SAMPLE else ("낮음" if len(ar) < 10 else "보통" if len(ar) < 30 else "높음"),
                    "advice": _advice(metrics)})
    return {"days": days, "min_sample": MIN_SAMPLE, "formulas": FORMULAS, "agents": out}


def _advice(m: dict) -> list[str]:
    out = []
    if (m.get("rework_rate") or {}).get("value") is not None and m["rework_rate"]["value"] > 0.4:
        out.append("재작업이 잦음 — 작업 패킷의 완료 조건을 더 구체적으로(근거: 재작업률)")
    if (m.get("error_rate") or {}).get("value") is not None and m["error_rate"]["value"] > 0.2:
        out.append("실행 오류가 잦음 — 도구 권한·시간 한도 점검(근거: 오류율)")
    if (m.get("qa_pass_rate") or {}).get("value") is not None and m["qa_pass_rate"]["value"] < 0.6:
        out.append("QA 통과율 낮음 — 제출 전 직접 테스트 실행 강조(근거: QA 통과율)")
    return out
