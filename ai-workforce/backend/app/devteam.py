"""여러 AI 개발자 병렬 개발(명세 20).

글 쓰는 직원(개발자)이 둘 이상인 업무에서 쓴다. 한 명이면 orchestrator 가 통합 작업 공간에서 바로 일한다.

1. 협의: 프론트엔드·백엔드가 함께면 작업 전에 API 약속(엔드포인트·요청/응답·인증·오류 규칙·데이터 타입)을,
   DB 를 바꾸면 백엔드·개발자 C 가 DB 구조를 먼저 정한다(초안 → 검토 → 필요하면 한 번 고침). 결과는 업무 계획에 남고
   모든 개발자 작업 패킷에 들어간다.
2. 개발: 개발자마다 통합 브랜치에서 갈라진 자기 worktree·브랜치에서 일한다. 담당 파일이 겹치는 작업은 동시에 돌리지 않는다.
   동시에 일하는 개발자 수 = 설정 dev_parallel(기본 2), 팀장이 복잡하다고 본 업무는 dev_parallel_max(기본 3).
3. 통합: 시스템이 개발자 브랜치를 차례로 합친다. 충돌·공통 파일 담당 위반·남은 충돌 표시는 그 개발자에게 다시 맡긴다.
   다 합쳐지면 통합 담당이 API 호환·데이터 구조·기존 기능·테스트를 검토하고, 실패하면 지목한 개발자에게 다시 맡긴다.
4. 그 뒤 QA·보안·팀장 승인은 orchestrator 가 통합 작업 공간에서 한다(QA 통과 전에는 완료 아님).
"""
from __future__ import annotations

import fnmatch
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from sqlalchemy import select

from . import models as M
from . import workspace as W
from .core import emit, get_setting
from .db import session
from .runner import RunBlocked

READ_ONLY = ["Read", "Grep", "Glob"]
QA_TOOLS = ["Read", "Grep", "Glob", "Bash"]


def writer_ids() -> set[str]:
    with session() as s:
        return {a.id for a in s.scalars(select(M.Agent).where(M.Agent.employment == "active", M.Agent.can_write.is_(True)))}


def dev_cap(plan: dict) -> int:
    lim = get_setting("limits") or {}
    base = max(1, int(lim.get("dev_parallel", 2) or 2))
    mx = max(base, int(lim.get("dev_parallel_max", 3) or 3))
    need = int(plan.get("developers_needed") or 0)
    hard = need >= 3 or int(plan.get("difficulty") or 0) >= 4
    return mx if hard else base


def _rel(f: str, subdir: str) -> str:
    return f[len(subdir) + 1:] if subdir and f.startswith(subdir + "/") else f


# ---------------------------------------------------------------- 1. 협의
def _agree_one(task: M.Task, topic: str, drafter: str, reviewer: str, subs: list[M.Task], cwd: str | None,
               call: Callable, post: Callable) -> dict:
    base = {"task_id": task.id, "request": task.title, "detail": (task.detail or "")[:3000],
            "subtasks": [{"key": s.key, "assignee": s.assignee_id, "goal": s.title, "files": s.files} for s in subs]}
    what = "API 약속(엔드포인트·요청/응답 형식·인증·오류 규칙·데이터 타입)" if topic == "api" else "DB 구조 변경(테이블·컬럼·타입·마이그레이션·하위 호환)"
    out = {"topic": topic, "drafter": drafter, "reviewer": reviewer, "agreed": False, "agreement": {}, "concerns": []}
    try:
        d = call(drafter, f"mode=agree\nrole=draft\ntopic={topic}\n{what} 초안을 써라. 실제 코드를 읽고 근거로 삼는다.\n"
                 + json.dumps(base, ensure_ascii=False), task_id=task.id, purpose="meeting", cwd=cwd,
                 allowed_tools=READ_ONLY, activity=f"{'API 약속' if topic == 'api' else 'DB 협의'} 초안")
        if not d.ok:
            out["error"] = f"초안 실패: {d.error}"
            return out
        draft = (d.data or {}).get("agreement") or {}
        post(f"task:{task.id}", drafter, f"[{what} 초안]\n" + json.dumps(draft, ensure_ascii=False)[:3000],
             recipient=reviewer, kind="agreement", task_id=task.id, run_id=d.run_id, data={"topic": topic, "draft": draft})
        for rnd in range(2):
            r = call(reviewer, f"mode=agree\nrole=review\ntopic={topic}\n아래 {what} 초안을 검토하라.\n"
                     + json.dumps({**base, "draft": draft}, ensure_ascii=False), task_id=task.id, purpose="meeting",
                     cwd=cwd, allowed_tools=READ_ONLY, activity=f"{'API 약속' if topic == 'api' else 'DB 협의'} 검토")
            rv = r.data or {}
            post(f"task:{task.id}", reviewer, ("동의" if rv.get("agree") else "고칠 점: " + "; ".join(map(str, rv.get("concerns", [])))),
                 recipient=drafter, kind="agreement", task_id=task.id, run_id=r.run_id, data={"topic": topic, "review": rv})
            if r.ok and rv.get("agree"):
                out.update(agreed=True, agreement=draft)
                return out
            out["concerns"] = rv.get("concerns", []) if r.ok else [r.error]
            if rnd == 1 or not r.ok:
                break
            d = call(drafter, f"mode=agree\nrole=draft\ntopic={topic}\n검토 의견을 반영해 {what}을 고쳐라.\n"
                     + json.dumps({**base, "draft": draft, "concerns": out["concerns"]}, ensure_ascii=False),
                     task_id=task.id, purpose="meeting", cwd=cwd, allowed_tools=READ_ONLY, activity="협의안 수정")
            if d.ok:
                draft = (d.data or {}).get("agreement") or draft
        out["agreement"] = draft    # 합의 못 해도 마지막 초안을 기준으로 삼고, 남은 의견을 통합 검토에 넘긴다
        return out
    except RunBlocked as e:
        out["error"] = str(e)
        return out


def agree(task: M.Task, plan: dict, subs: list[M.Task], cwd: str | None, call: Callable, post: Callable) -> dict:
    who = {s.assignee_id for s in subs}
    ctx: dict = {}
    if {"frontend-developer", "backend-developer"} <= who or plan.get("contract_needed"):
        ctx["contract"] = _agree_one(task, "api", "backend-developer", "frontend-developer", subs, cwd, call, post)
    if plan.get("db_change") or {"data-developer", "backend-developer"} <= who:
        ctx["db_agreement"] = _agree_one(task, "db", "data-developer", "backend-developer", subs, cwd, call, post)
    for k, v in ctx.items():
        emit("task_status", task_id=task.id, agent_id="team-leader",
             message=f"{'API 약속' if k == 'contract' else 'DB 협의'} " + ("합의" if v.get("agreed") else "합의 못 함 — 마지막 초안 기준으로 진행, 통합 검토에서 확인"),
             data={"topic": k})
    return ctx


# ---------------------------------------------------------------- 2·3. 개발·통합
def develop(task: M.Task, proj: M.Project, integ: W.Workspace, writers: list[M.Task], plan: dict, *,
            work: Callable, call: Callable, set_fields: Callable, pending: dict[str, str] | None = None,
            dev_ws: dict[str, W.Workspace] | None = None) -> tuple[dict, dict[str, W.Workspace]]:
    """개발자별 작업 → 합치기 → 통합 검토. (보고, 개발자 작업 공간)."""
    W.commit_all(integ, f"[AI Workforce {task.id}] 통합 기준")
    dev_ws = dict(dev_ws or {})
    for s in writers:
        if s.key not in dev_ws:
            dev_ws[s.key] = W.open_dev_workspace(proj, task.id, s.key, integ)
            set_fields(s.id, branch=dev_ws[s.key].branch, worktree=str(dev_ws[s.key].worktree))
    by_key = {s.key: s for s in writers}
    shared = {str(x.get("path")): str(x.get("owner") or "") for x in plan.get("shared_files") or [] if x.get("path")}
    cap = dev_cap(plan)
    max_rework = int((get_setting("limits") or {}).get("max_rework", 1))
    todo = dict(pending) if pending is not None else {k: "" for k in by_key}
    rep: dict = {"cap": cap, "rounds": [], "passed": False}
    for rnd in range(max_rework + 1):
        rd: dict = {"round": rnd + 1, "worked": sorted(todo), "merged": [], "conflicts": [], "violations": [],
                    "scope_warnings": []}
        # 통합 브랜치 최신 내용을 먼저 받는다(다시 맡긴 경우 충돌 표시를 개발자가 푼다)
        for k in sorted(todo):
            conf = W.sync_from_integration(dev_ws[k])
            if conf:
                todo[k] += f"\n\n통합 브랜치를 가져오는 중 충돌: {', '.join(conf)}. 파일의 <<<<<<< / >>>>>>> 표시를 풀어 양쪽 의도를 모두 살려라."
        _run_parallel(task, [by_key[k] for k in sorted(todo)], plan, cap, dev_ws, todo, work)
        nxt: dict[str, str] = {}
        for k in sorted(todo):
            s, ws = by_key[k], dev_ws[k]
            W.commit_all(ws, f"[AI Workforce {task.id} {k}] {s.title[:50]}")
            files = W.own_changes(ws)
            rel = [_rel(f, ws.subdir) for f in files]
            marks = W.has_conflict_markers(ws, files)
            wrong = [f for f in rel if f in shared and shared[f] != k]
            if marks or wrong:
                why = ([f"충돌 표시가 남은 파일: {', '.join(marks)}"] if marks else []) + \
                      ([f"공통 파일 담당이 아닌데 고침: {', '.join(wrong)} (담당 " + ", ".join(shared[f] for f in wrong) + ") — 되돌려라"] if wrong else [])
                rd["violations"].append({"key": k, "reason": "; ".join(why)})
                nxt[k] = "\n".join(why)
                continue
            pats = s.files or []
            out_scope = [f for f in rel if pats and not any(fnmatch.fnmatch(f, p) or f.startswith(p.rstrip("*/") + "/") for p in pats)]
            if out_scope:
                rd["scope_warnings"].append({"key": k, "files": out_scope})
            ok, conf = W.merge_into(integ, ws.branch)
            if ok:
                rd["merged"].append({"key": k, "files": rel})
            else:
                rd["conflicts"].append({"key": k, "files": conf})
                nxt[k] = f"다른 개발자 작업과 같은 곳을 고쳐 합치지 못함: {', '.join(conf)}. 통합 브랜치 내용을 받아 충돌을 풀어라."
        rep["rounds"].append(rd)
        emit("task_status", task_id=task.id, message=f"통합 {rnd + 1}차: 합침 {len(rd['merged'])} · 충돌 {len(rd['conflicts'])} · 위반 {len(rd['violations'])}",
             data={"integration": rd})
        if nxt:
            todo = nxt
            continue
        review = _review(task, integ, writers, plan, rep, call)
        rd["integrator"] = review
        if review.get("passed"):
            rep["passed"] = True
            break
        back = {x.get("key"): str(x.get("reason", "")) for x in review.get("rework", []) if x.get("key") in by_key}
        todo = back or {k: review.get("summary", "통합 검토 실패") for k in by_key}
        todo = {k: f"통합 검토에서 돌려보냄: {v}" for k, v in todo.items()}
    rep["integrator"] = (rep["rounds"][-1] or {}).get("integrator") if rep["rounds"] else None
    return rep, dev_ws


def _run_parallel(task: M.Task, batch: list[M.Task], plan: dict, cap: int, dev_ws: dict, fb: dict, work: Callable) -> None:
    """같은 묶음(parallel_groups) 안에서 담당 파일이 겹치지 않는 작업만 동시에, 최대 cap 명."""
    groups = plan.get("parallel_groups") or [[s.key for s in batch]]
    keys = {s.key for s in batch}
    seen: set[str] = set()
    waves: list[list[M.Task]] = []
    for g in groups + [[s.key for s in batch]]:
        wave = [s for s in batch if s.key in g and s.key in keys and s.key not in seen]
        if wave:
            waves.append(wave)
            seen |= {s.key for s in wave}
    for wave in waves:
        files_seen: set[str] = set()
        safe, serial = [], []
        for s in wave:
            fs = set(s.files or [])
            (serial if fs & files_seen else safe).append(s)
            files_seen |= fs
        with ThreadPoolExecutor(max_workers=max(1, cap)) as ex:
            list(ex.map(lambda x: work(task, x, dev_ws[x.key], feedback=fb.get(x.key, "")), safe))
        for s in serial:
            work(task, s, dev_ws[s.key], feedback=fb.get(s.key, ""))


def _review(task: M.Task, integ: W.Workspace, writers: list[M.Task], plan: dict, rep: dict, call: Callable) -> dict:
    merged = {m["key"]: m["files"] for rd in rep["rounds"] for m in rd["merged"]}
    payload = {"task_id": task.id, "request": task.title, "done_criteria": task.done_criteria,
               "developers": [{"key": s.key, "assignee": s.assignee_id, "goal": s.title, "assigned_files": s.files,
                               "changed_files": merged.get(s.key, [])} for s in writers],
               "contract": (plan.get("contract") or {}).get("agreement"),
               "contract_open_concerns": (plan.get("contract") or {}).get("concerns"),
               "db_agreement": (plan.get("db_agreement") or {}).get("agreement"),
               "shared_files": plan.get("shared_files") or [],
               "scope_warnings": [w for rd in rep["rounds"] for w in rd["scope_warnings"]],
               "base_branch": integ.base}
    try:
        r = call("integrator", "통합 결과를 검토하라. 작업 폴더가 합친 결과다.\n" + json.dumps(payload, ensure_ascii=False, indent=1),
                 task_id=task.id, purpose="qa", cwd=str(integ.project_dir), allowed_tools=QA_TOOLS, activity="통합 검토")
    except RunBlocked as e:
        return {"passed": False, "summary": f"통합 검토 실행 못 함: {e}", "checks": [], "rework": []}
    data = r.data or {}
    with session() as s:
        for c in data.get("checks", []) or []:
            s.add(M.QARun(task_id=task.id, source="integration", name=f"통합: {str(c.get('name', ''))[:110]}",
                          command="", result=str(c.get("result", "not_run"))[:10], log=str(c.get("detail", ""))[:4000], run_id=r.run_id))
    if not r.ok:
        return {"passed": False, "summary": f"통합 검토 실패: {r.error}", "checks": [], "rework": []}
    # 돌리지 않은 검사만으로 통과라 하지 않는다: fail 이 있으면 통과 아님
    if any(c.get("result") == "fail" for c in data.get("checks", []) or []):
        data["passed"] = False
    return {"passed": bool(data.get("passed")), "summary": str(data.get("summary", ""))[:500],
            "checks": data.get("checks", []), "rework": data.get("rework", []) or [], "run_id": r.run_id}


def cleanup(dev_ws: dict[str, W.Workspace]) -> list[str]:
    """개발자 작업 폴더 정리(브랜치는 남김). 되돌리기용 브랜치 이름 목록."""
    out = []
    for ws in dev_ws.values():
        W.remove_worktree(ws)
        out.append(ws.branch)
    return out
