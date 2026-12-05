"""AI Workforce API. 기본으로 127.0.0.1 에만 열어 둔다(로컬 관리 도구)."""
from __future__ import annotations

import asyncio
import os
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, inspect as sa_inspect, select

from . import config
from . import models as M
from . import office, performance, registry
from .core import (STATUSES, bus, emit, event_dict, get_setting, put_setting, set_task_status)
from .db import init_db, now, session
from .google_ws import client as gclient
from .runner import cli_status, mark_interrupted_on_startup, sweep_stale
from .scheduler import state as sched_state


def row(o) -> dict:
    d = {}
    for c in sa_inspect(o).mapper.column_attrs:
        v = getattr(o, c.key)
        d[c.key] = v.isoformat() if isinstance(v, (datetime, date)) else v
    return d


def bootstrap() -> None:
    init_db()
    registry.sync_agents()
    registry.load_projects()
    mark_interrupted_on_startup()
    office.auto_place()


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    bus.bind_loop(asyncio.get_running_loop())

    async def sweeper():
        while True:
            await asyncio.sleep(30)
            try:
                await asyncio.to_thread(sweep_stale)
            except Exception:  # noqa: BLE001
                pass

    async def schedule_loop():
        # '예약 실행' 토글이 켜져 있으면 limits.schedule_interval_min(기본 10분)마다 문서를 확인한다
        from .scheduler import tick
        while True:
            await asyncio.sleep(30)
            try:
                await asyncio.to_thread(tick)
            except Exception:  # noqa: BLE001
                pass

    t = asyncio.create_task(sweeper())
    t2 = asyncio.create_task(schedule_loop())
    yield
    t.cancel()
    t2.cancel()


app = FastAPI(title="AI Workforce", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5210", "http://127.0.0.1:5210"],
                   allow_methods=["*"], allow_headers=["*"])

ADMIN_TOKEN = os.environ.get("AIW_ADMIN_TOKEN")


def admin(x_aiw_token: str | None = Header(default=None)) -> str:
    if ADMIN_TOKEN and x_aiw_token != ADMIN_TOKEN:
        raise HTTPException(401, "관리자 토큰 필요")
    return "admin"


# ---------------------------------------------------------------- 백그라운드 작업
JOBS: dict[str, dict] = {}


def background(name: str, fn, *a, **kw) -> dict:
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"id": jid, "name": name, "status": "running", "started_at": now().isoformat(), "result": None}

    def run():
        try:
            JOBS[jid]["result"] = fn(*a, **kw)
            JOBS[jid]["status"] = "done"
        except Exception as e:  # noqa: BLE001
            JOBS[jid]["status"], JOBS[jid]["result"] = "error", f"{type(e).__name__}: {e}"
        emit("job_finished", message=f"{name}: {JOBS[jid]['status']}", data={"job": jid})

    threading.Thread(target=run, daemon=True).start()
    return JOBS[jid]


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404)
    return JOBS[jid]


# ---------------------------------------------------------------- 스냅샷·이벤트
@app.get("/api/health")
def health():
    return {"ok": True, "time": now().isoformat()}


def _stats(s) -> dict:
    tops = list(s.scalars(select(M.Task).where(M.Task.parent_id.is_(None), M.Task.status != "CANCELLED")))
    done = sum(t.status == "DONE" for t in tops)
    working = s.scalar(select(func.count(func.distinct(M.AgentRun.agent_id))).where(M.AgentRun.status == "running")) or 0
    by = {st: sum(t.status == st for t in tops) for st in STATUSES}
    return {"total": len(tops), "done": done, "progress": round(done / len(tops), 3) if tops else None,
            "working_agents": working, "by_status": by}


def _agent_view(a: M.Agent, s) -> dict:
    d = row(a)
    run = s.scalar(select(M.AgentRun).where(M.AgentRun.agent_id == a.id, M.AgentRun.status.in_(["running", "stale"]))
                   .order_by(M.AgentRun.started_at.desc()))
    d["run"] = row(run) if run else None
    if a.current_task_id:
        t = s.get(M.Task, a.current_task_id)
        d["task"] = {"id": t.id, "title": t.title, "status": t.status} if t else None
    else:
        d["task"] = None
    d["work"] = _work_view(a, run, s) if run and run.status == "running" else None
    return d


PURPOSE_KO = {"plan": "계획", "work": "개발", "qa": "테스트", "security": "보안 검토", "approve": "승인 검토",
              "meeting": "협의", "verify": "검증", "rework": "재작업"}


def _short_path(p: str, cwd: str) -> str:
    p2, c2 = p.replace("\\", "/"), (cwd or "").replace("\\", "/").rstrip("/")
    if c2 and p2.lower().startswith(c2.lower() + "/"):
        return p2[len(c2) + 1:]
    return "/".join(p2.split("/")[-3:])


def _work_view(a: M.Agent, run: M.AgentRun, s) -> dict:
    """실제로 실행 중인 직원의 작업 정보: 프로젝트·업무·파일·진행률·협업 직원·상태."""
    t = s.get(M.Task, run.task_id) if run.task_id else None
    root = s.get(M.Task, t.parent_id) if t and t.parent_id else t
    subs = list(s.scalars(select(M.Task).where(M.Task.parent_id == root.id))) if root else []
    touched: list[str] = []
    for e in s.scalars(select(M.AgentEvent).where(M.AgentEvent.run_id == run.id, M.AgentEvent.type == "agent_progress")
                       .order_by(M.AgentEvent.seq.desc()).limit(300)):
        f = (e.data or {}).get("file")
        if f:
            sp = _short_path(f, run.cwd)
            if sp not in touched:
                touched.append(sp)
    others = s.scalars(select(M.AgentRun).where(M.AgentRun.status == "running", M.AgentRun.agent_id != a.id))
    coll = sorted({r.agent_id for r in others if r.task_id and root and r.task_id.startswith(root.id)})
    done = sum(x.status in ("REVIEW_REQUIRED", "DONE") for x in subs)
    return {"project_id": (t or root).project_id if (t or root) else None,
            "task_id": t.id if t else None, "task_title": t.title if t else "",
            "root_id": root.id if root else None, "root_title": root.title if root else "",
            "key": t.key if t and t.parent_id else "", "purpose": PURPOSE_KO.get(run.purpose, run.purpose),
            "files": list((t.files if t and t.parent_id else []) or [])[:8], "files_touched": touched[:6],
            "progress": {"done": done, "total": len(subs)} if subs else None,
            "collaborators": coll, "status": t.status if t else ""}


@app.get("/api/snapshot")
def snapshot():
    with session() as s:
        agents = [_agent_view(a, s) for a in s.scalars(select(M.Agent).order_by(M.Agent.id))]
        depts = [row(d) for d in s.scalars(select(M.Department))]
        tasks = [row(t) for t in s.scalars(select(M.Task).where(M.Task.parent_id.is_(None))
                                           .order_by(M.Task.updated_at.desc()).limit(100))]
        subs = list(s.scalars(select(M.Task).where(M.Task.parent_id.in_([t["id"] for t in tasks])))) if tasks else []
        for t in tasks:  # 진행률은 하위 작업이 있을 때만(근거 없는 % 를 만들지 않는다)
            mine = [x for x in subs if x.parent_id == t["id"]]
            t["progress"] = round(sum(x.status in ("REVIEW_REQUIRED", "DONE") for x in mine) / len(mine), 3) if mine else None
        events = [event_dict(e) for e in s.scalars(select(M.AgentEvent).order_by(M.AgentEvent.seq.desc()).limit(60))]
        meetings = [row(m) for m in s.scalars(select(M.Meeting).where(M.Meeting.status == "open"))]
        stats = _stats(s)
        last_seq = s.scalar(select(func.max(M.AgentEvent.seq))) or 0
        # 진행 중 협업: 같은 상위 업무에 '실행 중' 직원이 둘 이상
        running = list(s.scalars(select(M.AgentRun).where(M.AgentRun.status == "running")))
    collabs: dict[str, set] = {}
    for r in running:
        if r.task_id:
            root = r.task_id.rsplit("-s", 1)[0] if "-s" in r.task_id[11:] else r.task_id
            collabs.setdefault(root, set()).add(r.agent_id)
    return {"company": config.COMPANY_NAME, "now": now().isoformat(), "stats": stats, "agents": agents,
            "departments": depts, "tasks": tasks, "events": events[::-1], "meetings": meetings,
            "collaborations": [{"task_id": k, "agents": sorted(v)} for k, v in collabs.items() if len(v) > 1],
            "layout": office.current(), "toggles": get_setting("toggles"), "last_seq": last_seq,
            "demo": "demo" in config.DB_URL}


@app.get("/api/events")
def events(after: int = 0, limit: int = Query(200, le=1000), task_id: str | None = None, agent_id: str | None = None):
    with session() as s:
        q = select(M.AgentEvent).where(M.AgentEvent.seq > after)
        if task_id:
            q = q.where(M.AgentEvent.task_id.like(f"{task_id}%"))
        if agent_id:
            q = q.where(M.AgentEvent.agent_id == agent_id)
        return [event_dict(e) for e in s.scalars(q.order_by(M.AgentEvent.seq).limit(limit))]


@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    q = bus.subscribe()
    try:
        await sock.send_json({"kind": "hello", "time": now().isoformat()})
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=25)
                await sock.send_json(msg)
            except asyncio.TimeoutError:
                await sock.send_json({"kind": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q)


# ---------------------------------------------------------------- 직원
@app.get("/api/agents")
def agents():
    with session() as s:
        return [_agent_view(a, s) for a in s.scalars(select(M.Agent).order_by(M.Agent.id))]


@app.get("/api/agents/{aid}")
def agent_detail(aid: str):
    with session() as s:
        a = s.get(M.Agent, aid)
        if not a:
            raise HTTPException(404)
        d = _agent_view(a, s)
        d["runs"] = [row(r) | {"result_text": (r.result_text or "")[:400]} for r in s.scalars(
            select(M.AgentRun).where(M.AgentRun.agent_id == aid).order_by(M.AgentRun.started_at.desc()).limit(30))]
        d["events"] = [event_dict(e) for e in s.scalars(select(M.AgentEvent).where(M.AgentEvent.agent_id == aid)
                                                        .order_by(M.AgentEvent.seq.desc()).limit(30))]
        d["assignments"] = [row(x) for x in s.scalars(select(M.TaskAssignment).where(M.TaskAssignment.agent_id == aid)
                                                      .order_by(M.TaskAssignment.id.desc()).limit(30))]
        d["config_history"] = [{"version": k.version, "hash": k.content_hash[:12], "at": k.created_at.isoformat()}
                               for k in s.scalars(select(M.AgentSkill).where(M.AgentSkill.agent_id == aid)
                                                  .order_by(M.AgentSkill.id.desc()))]
        # 실제 협업 중인 직원: 같은 상위 업무에서 지금 실행 중인 다른 직원
        coll = []
        if a.current_task_id:
            root = a.current_task_id.split("-s")[0] if a.current_task_id.count("-") > 2 else a.current_task_id
            coll = sorted({r.agent_id for r in s.scalars(select(M.AgentRun).where(
                M.AgentRun.status == "running", M.AgentRun.task_id.like(f"{root}%"))) if r.agent_id != aid})
        d["collaborators"] = coll
        tids = {r["task_id"] for r in d["runs"] if r["task_id"]}
        d["qa"] = [row(q) | {"log": q.log[:300]} for q in s.scalars(select(M.QARun).where(M.QARun.task_id.in_(tids))
                                                                     .order_by(M.QARun.id.desc()).limit(10))] if tids else []
        return d


@app.post("/api/agents/hire")
def hire(form: dict = Body(...), who: str = Depends(admin)):
    try:
        a = registry.hire_agent(form, actor=who)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    office.auto_place(actor=who)
    job = background(f"채용 검증 {a.id}", registry.verify_agent, a.id) if form.get("verify", True) else None
    return {"agent_id": a.id, "verify_job": job}


@app.post("/api/agents/{aid}/verify")
def verify(aid: str, who: str = Depends(admin)):
    return background(f"호출 검증 {aid}", registry.verify_agent, aid)


@app.patch("/api/agents/{aid}")
def patch_agent(aid: str, fields: dict = Body(...), who: str = Depends(admin)):
    registry.update_agent(aid, fields, actor=who)
    if "department_id" in fields:
        office.auto_place(actor=who)
    return agent_detail(aid)


@app.post("/api/agents/{aid}/employment")
def employment(aid: str, body: dict = Body(...), who: str = Depends(admin)):
    try:
        registry.set_employment(aid, body["employment"], actor=who)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    office.auto_place(actor=who)
    return {"ok": True}


@app.post("/api/agents/sync")
def sync_agents(who: str = Depends(admin)):
    ch = registry.sync_agents()
    office.auto_place(actor=who)
    return {"changed": ch, "note": "정의 파일을 다시 읽었습니다. claude -p 는 실행마다 정의를 새로 읽으므로 재시작은 필요 없습니다."}


# ---------------------------------------------------------------- 부서
@app.get("/api/departments")
def departments():
    with session() as s:
        out = []
        for d in s.scalars(select(M.Department)):
            members = list(s.scalars(select(M.Agent).where(M.Agent.department_id == d.id, M.Agent.employment != "retired")))
            ids = [m.id for m in members]
            subs = list(s.scalars(select(M.Task).where(M.Task.assignee_id.in_(ids)))) if ids else []
            out.append(row(d) | {"members": [{"id": m.id, "name": m.name, "status": m.status} for m in members],
                                 "tasks": {"active": sum(t.status in ("QUEUED", "IN_PROGRESS", "COLLABORATING") for t in subs),
                                           "done": sum(t.status in ("REVIEW_REQUIRED", "DONE") for t in subs),
                                           "failed": sum(t.status == "FAILED" for t in subs), "total": len(subs)}})
        return out


@app.post("/api/departments")
def add_department(body: dict = Body(...), who: str = Depends(admin)):
    did = body["id"].strip().lower()
    with session() as s:
        if s.get(M.Department, did):
            raise HTTPException(400, "이미 있는 부서 ID")
        s.add(M.Department(id=did, name=body["name"], description=body.get("description", ""),
                           color=body.get("color", "#4b8bfb")))
    from .core import audit
    audit(who, "department_add", did, after=body)
    return {"ok": True}


# ---------------------------------------------------------------- 업무
@app.get("/api/tasks")
def tasks(status: str | None = None, request_date: str | None = None, include_demo: bool = True):
    with session() as s:
        q = select(M.Task).where(M.Task.parent_id.is_(None))
        if status:
            q = q.where(M.Task.status == status)
        if request_date:
            q = q.where(M.Task.request_date == request_date)
        out = []
        for t in s.scalars(q.order_by(M.Task.request_date.desc(), M.Task.id)):
            d = row(t)
            subs = list(s.scalars(select(M.Task).where(M.Task.parent_id == t.id)))
            done = sum(x.status in ("REVIEW_REQUIRED", "DONE") for x in subs)
            d["subtask_count"] = len(subs)
            d["progress"] = round(done / len(subs), 3) if subs else None   # 근거 없으면 None
            d["doc_updates"] = s.scalar(select(func.count()).select_from(M.DocumentUpdate).where(
                M.DocumentUpdate.task_id == t.id, M.DocumentUpdate.status == "applied")) or 0
            out.append(d)
        return out


@app.get("/api/tasks/{tid}")
def task_detail(tid: str):
    with session() as s:
        t = s.get(M.Task, tid)
        if not t:
            raise HTTPException(404)
        ids = [tid] + list(s.scalars(select(M.Task.id).where(M.Task.parent_id == tid)))
        return row(t) | {
            "sources": [row(x) for x in s.scalars(select(M.TaskSource).where(M.TaskSource.task_id == tid).order_by(M.TaskSource.version))],
            "subtasks": [row(x) for x in s.scalars(select(M.Task).where(M.Task.parent_id == tid).order_by(M.Task.key))],
            "assignments": [row(x) for x in s.scalars(select(M.TaskAssignment).where(M.TaskAssignment.task_id.in_(ids)))],
            "runs": [row(x) | {"result_text": (x.result_text or "")[:600]} for x in s.scalars(
                select(M.AgentRun).where(M.AgentRun.task_id.in_(ids)).order_by(M.AgentRun.started_at))],
            "qa": [row(x) for x in s.scalars(select(M.QARun).where(M.QARun.task_id == tid).order_by(M.QARun.id))],
            "security": [row(x) for x in s.scalars(select(M.SecurityReview).where(M.SecurityReview.task_id == tid))],
            "doc_updates": [row(x) for x in s.scalars(select(M.DocumentUpdate).where(M.DocumentUpdate.task_id == tid))],
            "messages": [row(x) for x in s.scalars(select(M.Message).where(M.Message.task_id == tid).order_by(M.Message.id))],
            "doc_url": f"https://docs.google.com/document/d/{config.DEFAULT_DOC_ID}/edit",
        }


@app.post("/api/tasks/{tid}/process")
def process_task(tid: str, who: str = Depends(admin)):
    from .orchestrator import _process
    return background(f"업무 처리 {tid}", _process, [tid])


@app.post("/api/tasks/{tid}/cancel")
def cancel_task(tid: str, body: dict = Body(default={}), who: str = Depends(admin)):
    try:
        set_task_status(tid, "CANCELLED", actor=who, reason=body.get("reason", "관리자 취소"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.patch("/api/tasks/{tid}")
def patch_task(tid: str, body: dict = Body(...), who: str = Depends(admin)):
    allowed = {"project_id", "priority"}
    from .core import audit
    with session() as s:
        t = s.get(M.Task, tid)
        before = {k: getattr(t, k) for k in body if k in allowed}
        for k, v in body.items():
            if k in allowed:
                setattr(t, k, v)
    audit(who, "task_update", tid, before, body)
    return {"ok": True}


# ---------------------------------------------------------------- 대화·회의
@app.get("/api/messages")
def messages(channel: str | None = None, task_id: str | None = None, limit: int = 200):
    with session() as s:
        q = select(M.Message)
        if channel:
            q = q.where(M.Message.channel == channel) if not channel.endswith("*") else q.where(M.Message.channel.like(channel[:-1] + "%"))
        if task_id:
            q = q.where(M.Message.task_id == task_id)
        rows = [row(m) for m in s.scalars(q.order_by(M.Message.id.desc()).limit(limit))][::-1]
        chans = [c for (c,) in s.execute(select(M.Message.channel).distinct())]
        return {"messages": rows, "channels": chans}


@app.get("/api/meetings")
def meetings():
    with session() as s:
        return [row(m) | {"notes": s.scalar(select(func.count()).select_from(M.MeetingNote).where(M.MeetingNote.meeting_id == m.id))}
                for m in s.scalars(select(M.Meeting).order_by(M.Meeting.started_at.desc()))]


@app.get("/api/meetings/{mid}")
def meeting(mid: str):
    with session() as s:
        m = s.get(M.Meeting, mid)
        if not m:
            raise HTTPException(404)
        return row(m) | {"notes": [row(n) for n in s.scalars(select(M.MeetingNote).where(M.MeetingNote.meeting_id == mid).order_by(M.MeetingNote.id))]}


@app.post("/api/meetings")
def start_meeting(body: dict = Body(...), who: str = Depends(admin)):
    from .orchestrator import hold_meeting
    return background("회의", hold_meeting, body.get("task_id"), body["purpose"], body.get("agenda", ""),
                      body.get("participants", [])[:5])


@app.patch("/api/meetings/notes/{nid}")
def edit_note(nid: int, body: dict = Body(...), who: str = Depends(admin)):
    from .core import audit
    with session() as s:
        n = s.get(M.MeetingNote, nid)
        before = {"content": n.content, "basis": n.basis}
        n.content, n.basis, n.edited_by = body.get("content", n.content), body.get("basis", n.basis), who
    audit(who, "meeting_note_edit", str(nid), before, body)
    return {"ok": True}


# ---------------------------------------------------------------- 성과·사무실
@app.get("/api/performance")
def perf(days: int = 30):
    return performance.compute(days)


@app.get("/api/office")
def get_office():
    return office.current()


@app.put("/api/office")
def put_office(body: dict = Body(...), who: str = Depends(admin)):
    try:
        return office.save(body, note=body.get("note", "수동 배치"), actor=who)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/office/auto")
def auto_office(who: str = Depends(admin)):
    return office.auto_place(actor=who, only_missing=True)


@app.post("/api/office/reset")
def reset_office(who: str = Depends(admin)):
    office.save(office.default_layout(), note="기본 배치로 초기화(이전 버전 보존)", actor=who)
    return office.auto_place(actor=who)


@app.get("/api/office/history")
def office_history():
    return office.history()


@app.post("/api/office/restore/{v}")
def office_restore(v: int, who: str = Depends(admin)):
    return office.restore(v, actor=who)


# ---------------------------------------------------------------- Google·설정·시스템
@app.get("/api/google/status")
def google_status():
    gs = get_setting("google")
    return {"auth": gclient.auth_status(), "doc_id": gs.get("doc_id") or config.DEFAULT_DOC_ID,
            "doc_url": f"https://docs.google.com/document/d/{gs.get('doc_id') or config.DEFAULT_DOC_ID}/edit",
            "scopes": config.GOOGLE_SCOPES}


@app.post("/api/pipeline/run")
def pipeline(body: dict = Body(default={}), who: str = Depends(admin)):
    from .orchestrator import run_pipeline
    mode = body.get("mode", "dry-run")
    if mode not in ("dry-run", "run-now", "retry"):
        raise HTTPException(400, "mode")
    return background(f"파이프라인 {mode}", run_pipeline, mode, trigger="manual", doc_json=body.get("doc_json"),
                      with_agents=bool(body.get("with_agents")))


@app.get("/api/settings/{key}")
def get_set(key: str):
    return get_setting(key)


@app.put("/api/settings/{key}")
def put_set(key: str, value: dict = Body(...), who: str = Depends(admin)):
    try:
        return put_setting(key, value, actor=who)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e


@app.get("/api/system")
def system():
    with session() as s:
        projects = [row(p) for p in s.scalars(select(M.Project))]
        runs = [row(r) for r in s.scalars(select(M.SchedulerRun).order_by(M.SchedulerRun.id.desc()).limit(20))]
        audits = [row(a) for a in s.scalars(select(M.AuditLog).order_by(M.AuditLog.id.desc()).limit(30))]
    return {"cli": cli_status(), "projects": projects, "projects_file": str(config.PROJECTS_FILE),
            "projects_file_exists": config.PROJECTS_FILE.exists(), "scheduler_runs": runs, "audit": audits,
            "limits": get_setting("limits"), "toggles": get_setting("toggles"), "schedule": sched_state(), "db": config.DB_URL.split("///")[-1]}


@app.get("/api/reports")
def reports():
    return sorted([p.name for p in config.REPORTS.glob("*.md")], reverse=True)[:50]


@app.get("/api/reports/{name}")
def report(name: str):
    p = (config.REPORTS / name).resolve()
    if p.parent != config.REPORTS.resolve() or not p.exists():
        raise HTTPException(404)
    return {"name": name, "body": p.read_text(encoding="utf-8")}


# 빌드된 프론트엔드가 있으면 같은 포트에서 제공
_dist = config.ROOT / "frontend" / "dist"
if _dist.exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="ui")
