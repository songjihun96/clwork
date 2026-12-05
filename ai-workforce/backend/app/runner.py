"""실제 AI 직원 실행기: Claude Code CLI 를 `claude -p --agent <id> --output-format stream-json` 로 부른다.

- 직원 정의는 ai-workforce/.claude/agents/<id>.md (Claude Code Custom Subagent 형식).
  작업 폴더(cwd)가 다른 저장소(worktree)여도 --agents 로 같은 정의를 넘겨 쓴다.
- 화면에 보이는 상태는 이 실행에서 나온 stream 이벤트와 프로세스 생존 여부에서만 만든다.
- 비용·토큰은 CLI result 가 준 값만 저장한다(추정하지 않는다).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Callable, Iterator

from sqlalchemy import func, select

from . import config
from . import models as M
from .core import emit, get_setting
from .db import now, session

PURPOSE_STATUS = {"plan": "analyzing", "work": "working", "collab": "collaborating", "qa": "testing",
                  "security": "reviewing", "approve": "reviewing", "meeting": "meeting",
                  "verify": "working", "doc": "working", "rework": "working"}

# 어떤 직원에게도 허용하지 않는 명령(운영 배포·원격 반영·대량 삭제)
ALWAYS_DENY = ["Bash(git push:*)", "Bash(git remote:*)", "Bash(git reset --hard:*)", "Bash(rm -rf:*)",
               "Bash(ssh:*)", "Bash(scp:*)", "Bash(rsync:*)", "Bash(curl:*)", "Bash(wget:*)",
               "Bash(Remove-Item:*)", "Bash(del:*)", "Bash(rmdir:*)", "Bash(npm publish:*)",
               "Bash(docker push:*)", "Bash(kubectl:*)", "Bash(terraform:*)", "WebFetch", "WebSearch"]


class RunBlocked(RuntimeError):
    """실행 전 막힘(로그인 안 됨·한도 초과·퇴사 직원 등). 업무는 BLOCKED 가 된다.

    transient=True: 시간이 지나면 풀리는 조건(CLI 상태·하루 한도·예산). 직원을 부르기 전이라 비용이 없으므로
    다음 문서 확인 때 자동으로 다시 시도한다.
    """

    def __init__(self, msg: str, *, transient: bool = False):
        super().__init__(msg)
        self.transient = transient


@dataclass
class RunResult:
    run_id: str
    agent_id: str
    ok: bool
    text: str = ""
    data: dict | None = None
    error: str = ""
    blocked: bool = False
    cost_usd: float | None = None
    usage: dict = field(default_factory=dict)
    session_id: str = ""


# ---------------------------------------------------------------- CLI 확인
_auth_cache: dict = {"t": 0.0, "v": None}


def claude_bin() -> str | None:
    return shutil.which(config.CLAUDE_BIN) or (config.CLAUDE_BIN if Path(config.CLAUDE_BIN).exists() else None)


_auth_lock = threading.Lock()


def cli_status(force: bool = False) -> dict:
    # 여러 스레드가 동시에 `claude auth status` 를 띄우지 않게 한 번에 하나만 확인한다
    with _auth_lock:
        return _cli_status(force)


def _auth_status_json(b: str) -> dict:
    """`claude auth status` 결과. 서버가 막 켜진 직후 등에 가끔 비정상 종료(0xC000013A)해서 한 번 더 해 본다."""
    err = ""
    for i in range(2):
        r = subprocess.run([b, "auth", "status"], capture_output=True, text=True, timeout=30, encoding="utf-8",
                           stdin=subprocess.DEVNULL)
        out = (r.stdout or "").strip()
        if out.startswith("{"):
            return json.loads(out)
        # 빈 출력·오류 문구는 '로그아웃'이 아니라 '확인 실패'다
        err = (r.stderr or out or f"exit {r.returncode}").strip()[:120]
        if i == 0:
            time.sleep(3)
    raise ValueError(err)


def _cli_status(force: bool = False) -> dict:
    if not force and _auth_cache["v"] and time.time() - _auth_cache["t"] < 60:
        return _auth_cache["v"]
    b = claude_bin()
    st = {"installed": bool(b), "version": "", "logged_in": False, "auth_method": "", "api_key_env": bool(os.environ.get("ANTHROPIC_API_KEY")), "detail": ""}
    if not b:
        st["detail"] = "claude CLI 를 찾을 수 없습니다"
    else:
        try:
            st["version"] = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=30,
                                           encoding="utf-8").stdout.strip()
            j = _auth_status_json(b)
            st["logged_in"] = bool(j.get("loggedIn"))
            st["auth_method"] = j.get("authMethod", "")
            st["detail"] = "정상" if st["logged_in"] or st["api_key_env"] else "로그인 필요: 터미널에서 `claude auth login`"
        except Exception as e:  # noqa: BLE001
            prev = _auth_cache["v"]
            if prev and prev.get("ready") and time.time() - _auth_cache["t"] < 600:
                # 방금까지 정상이었으면 한 번의 확인 실패로 '로그인 필요'를 띄우지 않는다(10분 안)
                return prev
            st["detail"] = f"상태 확인 실패: {type(e).__name__} {e}"[:200]
    st["ready"] = st["installed"] and (st["logged_in"] or st["api_key_env"])
    _auth_cache.update(t=time.time(), v=st)
    return st


# ---------------------------------------------------------------- 실행 한도
_sem_lock = threading.Lock()
_sem: threading.BoundedSemaphore | None = None
_sem_size = 0


def _semaphore() -> threading.BoundedSemaphore:
    global _sem, _sem_size
    n = int(get_setting("limits").get("max_concurrency", 2))
    with _sem_lock:
        if _sem is None or n != _sem_size:
            _sem, _sem_size = threading.BoundedSemaphore(n), n
        return _sem


def can_run_now() -> bool:
    """자동 재시도 전에 가볍게 본다: CLI 준비됨 + 오늘 호출 한도 안."""
    if not cli_status()["ready"]:
        return False
    lim = get_setting("limits")
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    with session() as s:
        calls = s.scalar(select(func.count()).select_from(M.AgentRun).where(
            M.AgentRun.started_at >= start, M.AgentRun.purpose != "verify")) or 0
    return calls < int(lim.get("daily_agent_calls", 60))


def _check_budget(agent: M.Agent) -> None:
    lim = get_setting("limits")
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    with session() as s:
        calls = s.scalar(select(func.count()).select_from(M.AgentRun).where(
            M.AgentRun.started_at >= start, M.AgentRun.purpose != "verify")) or 0
        if calls >= int(lim.get("daily_agent_calls", 60)):
            raise RunBlocked(f"오늘 호출 한도({lim.get('daily_agent_calls')}회)에 닿았습니다", transient=True)
        if agent.daily_budget_usd is not None:
            spent = s.scalar(select(func.coalesce(func.sum(M.AgentRun.cost_usd), 0.0)).where(
                M.AgentRun.agent_id == agent.id, M.AgentRun.started_at >= start)) or 0.0
            if spent >= agent.daily_budget_usd:
                raise RunBlocked(f"{agent.name} 오늘 예산(${agent.daily_budget_usd})을 다 썼습니다", transient=True)


# ---------------------------------------------------------------- 결과 JSON
JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)


def extract_json(text: str) -> dict | None:
    blocks = JSON_BLOCK.findall(text or "")
    for raw in reversed(blocks):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            continue
    return None


# ---------------------------------------------------------------- 프로세스(시험 때 바꿔 끼울 수 있게)
class Proc:
    def __init__(self, cmd: list[str], cwd: str, stdin_text: str):
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        env = {**os.environ, "CLAUDE_CODE_ENTRYPOINT": "ai-workforce"}
        self.p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                  creationflags=flags, env=env)
        assert self.p.stdin
        self.p.stdin.write(stdin_text)
        self.p.stdin.close()
        self.pid = self.p.pid

    def lines(self) -> Iterator[str]:
        assert self.p.stdout
        yield from self.p.stdout

    def alive(self) -> bool:
        return self.p.poll() is None

    def kill(self) -> None:
        try:
            self.p.kill()
        except Exception:  # noqa: BLE001
            pass

    def wait(self) -> tuple[int, str]:
        rc = self.p.wait()
        err = self.p.stderr.read() if self.p.stderr else ""
        return rc, err


ProcFactory = Callable[[list[str], str, str], Proc]
proc_factory: ProcFactory = Proc  # 시험에서 가짜로 바꾼다


def _agents_json() -> str:
    """worktree 처럼 다른 폴더에서 실행할 때 쓸 --agents JSON(정의 파일 그대로)."""
    from .registry import read_agent_file
    out = {}
    for f in config.AGENTS_DIR.glob("*.md"):
        meta, body = read_agent_file(f)
        out[meta["name"]] = {"description": meta.get("description", ""), "prompt": body,
                             **({"tools": [t.strip() for t in meta["tools"].split(",")]} if meta.get("tools") else {}),
                             **({"model": meta["model"]} if meta.get("model") else {})}
    return json.dumps(out, ensure_ascii=False)


def _set_agent_state(agent_id: str, status: str, task_id: str | None, activity: str) -> None:
    with session() as s:
        a = s.get(M.Agent, agent_id)
        if a:
            a.status, a.current_task_id, a.current_activity, a.last_heartbeat = status, task_id, activity[:300], now()
    emit("agent_state", agent_id=agent_id, task_id=task_id, message=activity[:300], data={"status": status})


def run_agent(agent_id: str, prompt: str, *, purpose: str, task_id: str | None = None,
              cwd: str | Path | None = None, permission_mode: str = "default",
              allowed_tools: list[str] | None = None, extra_deny: list[str] | None = None,
              model: str | None = None, timeout_s: int | None = None, add_dirs: list[str] | None = None,
              activity: str = "") -> RunResult:
    run_id = "R" + uuid.uuid4().hex[:12]
    with session() as s:
        agent = s.get(M.Agent, agent_id)
        if agent is None:
            raise RunBlocked(f"등록되지 않은 직원: {agent_id}")
        if agent.employment != "active":
            raise RunBlocked(f"{agent.name} 은(는) 현재 {agent.employment} 상태라 업무를 받을 수 없습니다")
    _check_budget(agent)
    st = cli_status()
    if not st["ready"]:
        raise RunBlocked(f"Claude CLI 사용 불가: {st['detail']}", transient=True)
    b = claude_bin()
    assert b
    cwd = str(cwd or config.ROOT)
    timeout_s = timeout_s or int(get_setting("limits").get("agent_timeout_s", 1800))
    cmd = [b, "-p", "--agent", agent_id, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--permission-mode", permission_mode]
    if Path(cwd).resolve() != config.ROOT.resolve():
        cmd += ["--agents", _agents_json()]
    if model:
        cmd += ["--model", model]
    if allowed_tools:
        cmd += ["--allowedTools", *allowed_tools]
    cmd += ["--disallowedTools", *ALWAYS_DENY, *(extra_deny or [])]
    for d in add_dirs or []:
        cmd += ["--add-dir", d]

    sem = _semaphore()
    _set_agent_state(agent_id, "waiting", task_id, "실행 자리 대기 중")
    sem.acquire()
    try:
        with session() as s:
            s.add(M.AgentRun(id=run_id, agent_id=agent_id, task_id=task_id, purpose=purpose, status="running",
                             cwd=cwd, model=model or agent.model, last_heartbeat=now()))
        _set_agent_state(agent_id, PURPOSE_STATUS.get(purpose, "working"), task_id, activity or purpose)
        emit("agent_started", agent_id=agent_id, task_id=task_id, run_id=run_id,
             message=f"{agent.name} 실행 시작: {activity or purpose}", data={"purpose": purpose})
        return _drive(run_id, agent, cmd, cwd, prompt, task_id, purpose, timeout_s)
    finally:
        sem.release()
        with session() as s:
            still = s.scalar(select(func.count()).select_from(M.AgentRun).where(
                M.AgentRun.agent_id == agent_id, M.AgentRun.status == "running")) or 0
        if not still:
            _set_agent_state(agent_id, "idle", None, "")


def _drive(run_id: str, agent: M.Agent, cmd: list[str], cwd: str, prompt: str, task_id: str | None,
           purpose: str, timeout_s: int) -> RunResult:
    res = RunResult(run_id=run_id, agent_id=agent.id, ok=False)
    proc = proc_factory(cmd, cwd, prompt)
    with session() as s:
        s.get(M.AgentRun, run_id).pid = getattr(proc, "pid", None)
    stop = threading.Event()
    deadline = time.time() + timeout_s

    def heartbeat() -> None:
        # 프로세스가 살아 있는 동안만 heartbeat(화면의 '작업 중' 근거)
        while not stop.wait(15):
            if not proc.alive():
                return
            if time.time() > deadline:
                proc.kill()
                return
            with session() as s:
                r = s.get(M.AgentRun, run_id)
                r.last_heartbeat = now()
                a = s.get(M.Agent, agent.id)
                a.last_heartbeat = now()
            emit("agent_heartbeat", agent_id=agent.id, task_id=task_id, run_id=run_id)

    hb = threading.Thread(target=heartbeat, daemon=True)
    hb.start()
    tool_calls, last_progress = 0, 0.0
    final = None
    try:
        for line in proc.lines():
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = o.get("type")
            if t == "system" and o.get("subtype") == "init":
                res.session_id = o.get("session_id", "")
                with session() as s:
                    r = s.get(M.AgentRun, run_id)
                    r.session_id, r.model = res.session_id, o.get("model", r.model)
            elif t == "assistant":
                for c in (o.get("message") or {}).get("content") or []:
                    if c.get("type") == "tool_use":
                        tool_calls += 1
                        inp = c.get("input") or {}
                        target = inp.get("file_path") or inp.get("pattern") or inp.get("command") or ""
                        emit("agent_progress", agent_id=agent.id, task_id=task_id, run_id=run_id,
                             message=f"{c.get('name')} {str(target)[:120]}",
                             data={"tool": c.get("name"), "tool_calls": tool_calls,
                                   **({"file": str(inp["file_path"])[-240:]}
                                      if c.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit")
                                      and inp.get("file_path") else {})})
                    elif c.get("type") == "text" and time.time() - last_progress > 5:
                        last_progress = time.time()
                        txt = [ln.strip() for ln in c.get("text", "").splitlines()
                               if ln.strip() and not ln.strip().startswith("```")
                               and not ln.strip().startswith(("{", "}", "\""))]
                        if txt:
                            emit("agent_progress", agent_id=agent.id, task_id=task_id, run_id=run_id,
                                 message=txt[0][:200], data={"tool_calls": tool_calls})
                with session() as s:
                    r = s.get(M.AgentRun, run_id)
                    r.last_heartbeat, r.tool_calls = now(), tool_calls
            elif t == "result":
                final = o
    finally:
        stop.set()
        rc, err = proc.wait()
    timed_out = time.time() > deadline
    if final is not None:
        res.text = final.get("result") or ""
        res.cost_usd = final.get("total_cost_usd")
        res.usage = final.get("usage") or {}
        res.ok = not final.get("is_error") and rc == 0
        if final.get("is_error"):
            res.error = res.text[:500]
    else:
        res.error = ("시간 초과로 중단" if timed_out else f"결과 없이 종료(rc={rc}) {err[-300:]}").strip()
    if "Not logged in" in (res.text or res.error):
        res.blocked, res.error = True, "Claude CLI 로그인 필요"
        _auth_cache["v"] = None
    res.data = extract_json(res.text) if res.ok else None
    if res.ok and res.data is None:
        res.ok, res.error = False, "결과 JSON 블록이 없습니다(직원 정의의 결과 형식 위반)"
    status = "done" if res.ok else ("blocked" if res.blocked else "error")
    with session() as s:
        r = s.get(M.AgentRun, run_id)
        r.status, r.finished_at, r.tool_calls = status, now(), tool_calls
        r.result_text, r.result_json, r.error = res.text[:20000], res.data, res.error
        r.cost_usd, r.usage = res.cost_usd, res.usage
    if res.ok:
        emit("agent_completed", agent_id=agent.id, task_id=task_id, run_id=run_id,
             message=f"{agent.name} {purpose} 완료", data={"cost_usd": res.cost_usd, "tool_calls": tool_calls})
    else:
        emit("agent_error", agent_id=agent.id, task_id=task_id, run_id=run_id,
             message=f"{agent.name} 실행 실패: {res.error}", data={"blocked": res.blocked})
    return res


# ---------------------------------------------------------------- 끊김 감지
def mark_interrupted_on_startup() -> int:
    """서버가 다시 켜졌을 때 'running' 으로 남은 실행은 추적이 끊긴 것이므로 interrupted 로 바꾼다."""
    n = 0
    with session() as s:
        for r in s.scalars(select(M.AgentRun).where(M.AgentRun.status == "running")):
            r.status, r.finished_at, r.error = "interrupted", now(), "서버 재시작으로 추적이 끊김"
            n += 1
        for a in s.scalars(select(M.Agent).where(M.Agent.status.notin_(["idle", "stale"]))):
            a.status, a.current_activity = "idle", ""
    return n


def sweep_stale() -> list[str]:
    """heartbeat 가 오래된 실행 → 직원 상태를 stale(연결 끊김/상태 확인 중)로."""
    limit = int(get_setting("limits").get("stale_after_s", 180))
    cut = now() - timedelta(seconds=limit)
    out = []
    with session() as s:
        for r in s.scalars(select(M.AgentRun).where(M.AgentRun.status == "running",
                                                    M.AgentRun.last_heartbeat < cut)):
            r.status = "stale"
            a = s.get(M.Agent, r.agent_id)
            if a:
                a.status, a.current_activity = "stale", "연결 끊김/상태 확인 중"
            out.append(r.agent_id)
    for aid in out:
        emit("agent_stale", agent_id=aid, message="heartbeat 끊김: 연결 끊김/상태 확인 중")
    return out
