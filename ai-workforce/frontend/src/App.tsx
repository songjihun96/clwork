import { useEffect, useMemo, useState } from "react";
import { Agent, AgentWork, api, elapsed, hhmm, STATUS_KO, TASK_KO, useApi, useLive, VERIFY_KO } from "./api";
import OfficeCanvas from "./office/OfficeCanvas";
import { Chat, Departments, Employees, GoogleDocs, Hire, Meetings, OfficeEditor, Performance, Settings, TaskDetail, Tasks } from "./pages";

const MENU = [
  ["home", "홈", "⌂"], ["employees", "직원 관리", "☺"], ["hire", "직원 채용", "+"], ["departments", "부서 관리", "▦"],
  ["tasks", "업무 관리", "☰"], ["chat", "직원 간 대화", "✉"], ["meetings", "회의 및 협업", "◎"],
  ["performance", "성과 평가", "▲"], ["office", "사무실 확장", "⌗"], ["google", "Google Docs 연동", "G"], ["settings", "시스템 설정", "⚙"],
] as const;
type Page = (typeof MENU)[number][0];

export default function App() {
  const { snap, conn, error, refresh, flashes } = useLive();
  const [page, setPage] = useState<Page>((location.hash.slice(1) as Page) || "home");
  const [sel, setSel] = useState<string | null>(null);
  const [taskOpen, setTaskOpen] = useState<string | null>(null);
  const [clock, setClock] = useState(new Date());
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => { const t = setInterval(() => setClock(new Date()), 15000); return () => clearInterval(t); }, []);
  useEffect(() => { location.hash = page; setMenuOpen(false); }, [page]);

  if (!snap) return <div className="boot">{error ? `서버에 연결할 수 없습니다: ${error}` : "사무실 불러오는 중…"}</div>;
  const st = snap.stats;
  const openTask = (id: string) => setTaskOpen(id.replace(/-s\d+$/, ""));

  return (
    <div className="app">
      <header className="topbar">
        <button className="brand" onClick={() => setPage("home")} aria-label="홈으로">
          <span className="logo" aria-hidden>◆</span>
          <span><b>{snap.company}</b><small>AI Company</small></span>
        </button>
        <button className="burger" onClick={() => setMenuOpen((v) => !v)} aria-label="메뉴">☰</button>
        <div className="stats">
          <Stat icon="▣" label="전체 업무" value={`${st.total}건`} />
          <Stat icon="✓" label="완료" value={`${st.done}건`} tone="ok" />
          <Stat icon="◔" label="진행률" value={st.progress == null ? "—" : `${Math.round(st.progress * 100)}%`}
            bar={st.progress} hint={st.progress == null ? "등록된 업무 없음" : "완료 업무 / 전체 업무"} />
          <Stat icon="⚑" label="작업 중 직원" value={`${st.working_agents}명`} hint="지금 실제로 실행 중인 직원" />
        </div>
        <div className="clock">
          {snap.demo && <span className="demo-badge">DEMO 데이터</span>}
          <span className={`conn ${conn}`} title="실시간 연결">{conn === "live" ? "실시간" : conn === "offline" ? "끊김·재연결 중" : "연결 중"}</span>
          <time>{clock.toLocaleDateString("ko-KR", { month: "2-digit", day: "2-digit", weekday: "short" })} {clock.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })}</time>
          <button className="icon" onClick={() => setPage("settings")} aria-label="시스템 설정">⚙</button>
          <button className="icon" onClick={() => setPage("home")} aria-label="홈">⌂</button>
        </div>
      </header>

      <nav className={`side ${menuOpen ? "open" : ""}`} aria-label="주 메뉴">
        {MENU.map(([id, label, ic]) => (
          <button key={id} className={page === id ? "on" : ""} onClick={() => setPage(id)} aria-current={page === id ? "page" : undefined}>
            <span className="mi" aria-hidden>{ic}</span>{label}
          </button>
        ))}
        <SetupHints />
      </nav>

      <main className={`main pg-${page}`}>
        {page === "home" ? (
          <Home snap={snap} flashes={flashes} sel={sel} setSel={setSel} openTask={openTask} go={setPage} />
        ) : page === "employees" ? <Employees snap={snap} onSelect={(id) => { setSel(id); setPage("home"); }} refresh={refresh} />
          : page === "hire" ? <Hire snap={snap} refresh={refresh} />
          : page === "departments" ? <Departments snap={snap} refresh={refresh} />
          : page === "tasks" ? <Tasks openTask={openTask} />
          : page === "chat" ? <Chat snap={snap} />
          : page === "meetings" ? <Meetings snap={snap} />
          : page === "performance" ? <Performance />
          : page === "office" ? <OfficeEditor snap={snap} refresh={refresh} />
          : page === "google" ? <GoogleDocs refresh={refresh} />
          : <Settings refresh={refresh} />}
      </main>
      {taskOpen && <TaskDetail id={taskOpen} onClose={() => setTaskOpen(null)} snap={snap} />}
    </div>
  );
}

function Stat({ icon, label, value, tone, bar, hint }: { icon: string; label: string; value: string; tone?: string; bar?: number | null; hint?: string }) {
  return (
    <div className={`stat ${tone ?? ""}`} title={hint}>
      <span className="si" aria-hidden>{icon}</span>
      <span><small>{label}</small><b>{value}</b></span>
      {bar != null && <span className="bar"><i style={{ width: `${bar * 100}%` }} /></span>}
    </div>
  );
}

function SetupHints() {
  const { data, reload } = useApi<any>("/api/system");
  const { data: g, reload: reloadG } = useApi<any>("/api/google/status");
  // 로그인·인증은 화면 밖(터미널)에서 바뀐다 → 30초마다, 그리고 창으로 돌아올 때 다시 확인
  useEffect(() => {
    const again = () => { reload(); reloadG(); };
    const t = window.setInterval(again, 30_000);
    window.addEventListener("focus", again);
    return () => { window.clearInterval(t); window.removeEventListener("focus", again); };
  }, [reload, reloadG]);
  if (!data || !g) return null;
  const items: string[] = [];
  if (!data.cli.ready) items.push(`Claude CLI: ${data.cli.detail}`);
  if (!g.auth.valid) items.push(`Google: ${g.auth.detail}`);
  if (!data.projects.length) items.push("프로젝트 미등록(config/projects.yaml)");
  if (!items.length) return <div className="setup ok">실행 조건 정상</div>;
  return (
    <div className="setup" role="status">
      <b>설정이 필요합니다</b>
      {items.map((x) => <p key={x}>{x}</p>)}
    </div>
  );
}

function Home({ snap, flashes, sel, setSel, openTask, go }: any) {
  const [q, setQ] = useState("");
  const [stFilter, setStFilter] = useState("");
  const filter = useMemo(() => {
    if (!q && !stFilter) return undefined;
    return (a: Agent) => (!q || (a.name + a.role).includes(q)) && (!stFilter || a.status === stFilter);
  }, [q, stFilter]);
  const [rightTab, setRightTab] = useState<"agent" | "team">("agent");
  const agent = snap.agents.find((a: Agent) => a.id === sel) ?? null;
  return (
    <div className="home">
      <section className="center">
        <div className="filters">
          <input placeholder="직원 검색" value={q} onChange={(e) => setQ(e.target.value)} aria-label="직원 검색" />
          <select value={stFilter} onChange={(e) => setStFilter(e.target.value)} aria-label="상태 필터">
            <option value="">모든 상태</option>
            {Object.entries(STATUS_KO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        <OfficeCanvas snap={snap} flashes={flashes} selected={sel} onSelect={(id) => { setSel(id); setRightTab("agent"); }}
          onTask={openTask} filter={filter} onZone={(z: any) => (z.kind === "meeting" ? go("meetings") : go("departments"))} />
        <MobileList snap={snap} onSelect={setSel} />
      </section>
      <aside className="right">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={rightTab === "agent"} className={rightTab === "agent" ? "on" : ""} onClick={() => setRightTab("agent")}>직원 정보</button>
          <button role="tab" aria-selected={rightTab === "team"} className={rightTab === "team" ? "on" : ""} onClick={() => setRightTab("team")}>팀 현황</button>
        </div>
        {rightTab === "agent" ? <AgentPanel agent={agent} openTask={openTask} snap={snap} go={go} /> : <TeamPanel snap={snap} />}
      </aside>
      <section className="bottom">
        <LiveLog snap={snap} />
        <RecentDone snap={snap} openTask={openTask} />
        <DeptChart snap={snap} />
        <div className="panel hire-card">
          <h3>＋ AI 직원 채용</h3>
          <p>직무·권한·모델을 정해 새 직원을 만들고, 실제 호출 검증을 통과하면 배치합니다.</p>
          <button className="primary" onClick={() => go("hire")}>직원 채용하기</button>
        </div>
      </section>
    </div>
  );
}

function MobileList({ snap, onSelect }: any) {
  const [dept, setDept] = useState(snap.departments[0]?.id);
  return (
    <div className="mobile-list">
      <div className="chips">{snap.departments.map((d: any) => <button key={d.id} className={dept === d.id ? "on" : ""} onClick={() => setDept(d.id)}>{d.name}</button>)}</div>
      {snap.agents.filter((a: Agent) => a.department_id === dept).map((a: Agent) => (
        <button key={a.id} className="m-agent" onClick={() => onSelect(a.id)}>
          <i className={`dot s-${a.status}`} /><b>{a.name}</b><span>{STATUS_KO[a.status]}</span><small>{a.current_activity}</small>
        </button>
      ))}
    </div>
  );
}

function AgentPanel({ agent, openTask, snap, go }: { agent: Agent | null; openTask: (id: string) => void; snap: any; go: (p: any) => void }) {
  const { data } = useApi<any>(agent ? `/api/agents/${agent.id}` : null, [agent?.status, agent?.current_activity, snap.last_seq]);
  if (!agent) return <div className="panel empty">사무실에서 직원을 누르면 정보가 보입니다.</div>;
  const task = snap.tasks.find((t: any) => agent.current_task_id && agent.current_task_id.startsWith(t.id));
  const dept = snap.departments.find((d: any) => d.id === agent.department_id);
  const run = agent.run;
  return (
    <div className="panel agent">
      <div className="who">
        <Portrait ap={agent.appearance} />
        <div>
          <span className={`badge s-${agent.status}`}>● {agent.employment !== "active" ? "근무 외" : STATUS_KO[agent.status] ?? agent.status}</span>
          <b>{agent.role}</b>
          <span className="name">{agent.name}</span>
          <small>{dept?.name ?? "부서 없음"} · {agent.rank} · {VERIFY_KO[agent.verified] ?? agent.verified}</small>
        </div>
      </div>
      <dl>
        <dt>현재 업무</dt><dd>{agent.current_task_id ? <button className="link" onClick={() => openTask(agent.current_task_id!)}>{task?.title?.slice(0, 40) ?? agent.current_task_id}</button> : "없음"}</dd>
        <dt>지금 하는 일</dt><dd>{agent.status === "stale" ? "연결 끊김/상태 확인 중" : agent.current_activity || "—"}</dd>
        <dt>진행률</dt><dd>{task?.progress != null ? <span className="bar inline"><i style={{ width: `${task.progress * 100}%` }} /> {Math.round(task.progress * 100)}%</span> : agent.current_task_id ? "진행 상황 수집 중" : "—"}</dd>
        <dt>시작 시간</dt><dd>{run ? `${hhmm(run.started_at)} (${elapsed(run.started_at)} 경과)` : "—"}</dd>
        <dt>도구 호출</dt><dd>{run ? `${run.tool_calls}회` : "—"}</dd>
        <dt>협업 직원</dt><dd>{data?.collaborators?.length ? data.collaborators.map((c: string) => snap.agents.find((a: Agent) => a.id === c)?.name ?? c).join(", ") : "없음"}</dd>
      </dl>
      {agent.work && <WorkBox w={agent.work} snap={snap} openTask={openTask} />}
      <h4>최근 활동</h4>
      <ul className="recent">
        {(data?.events ?? []).filter((e: any) => e.type !== "agent_heartbeat").slice(0, 6).map((e: any) => (
          <li key={e.event_id}><time>{hhmm(e.ts)}</time> {e.message}</li>
        ))}
        {data && !data.events.length && <li className="muted">아직 실행 기록 없음</li>}
      </ul>
      {data?.qa?.length > 0 && (<><h4>최근 테스트</h4><ul className="recent">{data.qa.slice(0, 3).map((q: any) => <li key={q.id}><span className={`r-${q.result}`}>{q.result}</span> {q.name}</li>)}</ul></>)}
      <button className="ghost wide" onClick={() => go("employees")}>직원 관리에서 상세 보기 ›</button>
    </div>
  );
}

function WorkBox({ w, snap, openTask }: { w: AgentWork; snap: any; openTask: (id: string) => void }) {
  // 실제로 실행 중인 직원만 서버가 work 를 준다(멈춘 직원은 '작업 중'으로 보이지 않음)
  const nm = (id: string) => snap.agents.find((a: Agent) => a.id === id)?.name ?? id;
  const pct = w.progress ? Math.round((w.progress.done / w.progress.total) * 100) : null;
  return (
    <div className="workbox">
      <h4>지금 맡은 작업{w.key ? ` · ${w.key}` : ""} <small>({w.purpose})</small></h4>
      <dl>
        <dt>프로젝트</dt><dd>{w.project_id ?? "—"}</dd>
        <dt>업무</dt><dd>{w.root_id ? <button className="link" onClick={() => openTask(w.root_id!)}>{(w.root_title || w.root_id).slice(0, 40)}</button> : "—"}{w.key && w.task_title ? <div className="muted">{w.task_title.slice(0, 60)}</div> : null}</dd>
        <dt>맡은 파일</dt><dd>{w.files.length ? <ul className="files">{w.files.map((f) => <li key={f}><code>{f}</code></li>)}</ul> : "범위 지정 없음"}</dd>
        <dt>고치는 중</dt><dd>{w.files_touched.length ? <ul className="files">{w.files_touched.map((f) => <li key={f}><code>{f}</code></li>)}</ul> : "아직 고친 파일 없음"}</dd>
        <dt>진행률</dt><dd>{w.progress ? <span className="bar inline"><i style={{ width: `${pct}%` }} /> {w.progress.done}/{w.progress.total} 작업 ({pct}%)</span> : "—"}</dd>
        <dt>협업 직원</dt><dd>{w.collaborators.length ? w.collaborators.map(nm).join(", ") : "혼자 작업 중"}</dd>
        <dt>업무 상태</dt><dd>{TASK_KO[w.status] ?? (w.status || "—")}</dd>
      </dl>
    </div>
  );
}

export function Portrait({ ap }: { ap: any }) {
  // 작은 확대 초상(캔버스 없이 CSS 박스로)
  const hair = ap?.hair ?? "#333", skin = ap?.skin ?? "#f3c9a5", shirt = ap?.shirt ?? "#4b8bfb";
  return (
    <div className="portrait" aria-hidden>
      <i style={{ background: hair, left: 10, top: 6, width: 44, height: 14 }} />
      <i style={{ background: hair, left: 6, top: 14, width: 8, height: ap?.hairStyle === 1 ? 34 : 18 }} />
      <i style={{ background: hair, left: 50, top: 14, width: 8, height: ap?.hairStyle === 1 ? 34 : 18 }} />
      <i style={{ background: skin, left: 14, top: 18, width: 36, height: 28 }} />
      <i style={{ background: "#1b1b2b", left: 22, top: 28, width: 4, height: 8 }} />
      <i style={{ background: "#1b1b2b", left: 38, top: 28, width: 4, height: 8 }} />
      <i style={{ background: shirt, left: 8, top: 48, width: 48, height: 16 }} />
    </div>
  );
}

function TeamPanel({ snap }: any) {
  return (
    <div className="panel">
      {snap.departments.map((d: any) => {
        const m = snap.agents.filter((a: Agent) => a.department_id === d.id && a.employment === "active");
        return (
          <div key={d.id} className="team-row">
            <b style={{ color: d.color }}>{d.name}</b>
            <span>{m.length}명</span>
            <span className="muted">{m.filter((a: Agent) => a.status !== "idle").length}명 활동</span>
          </div>
        );
      })}
      <h4>열린 회의</h4>
      {snap.meetings.length ? snap.meetings.map((m: any) => <p key={m.id}>{m.purpose}</p>) : <p className="muted">없음</p>}
    </div>
  );
}

function LiveLog({ snap }: any) {
  const evs = snap.events.filter((e: any) => !["agent_heartbeat", "agent_state", "job_finished"].includes(e.type)).slice(-6).reverse();
  return (
    <div className="panel log">
      <h3><i className="live-dot" />실시간 업무 로그</h3>
      <ul>
        {evs.map((e: any) => (
          <li key={e.event_id}><time>{hhmm(e.ts)}</time><i className={`dot t-${e.type}`} />{e.message}{e.is_demo && <em> DEMO</em>}</li>
        ))}
        {!evs.length && <li className="muted">아직 기록된 이벤트가 없습니다. 실제 실행이 시작되면 여기에 쌓입니다.</li>}
      </ul>
    </div>
  );
}

function RecentDone({ snap, openTask }: any) {
  const done = snap.tasks.filter((t: any) => t.status === "DONE").slice(0, 3);
  return (
    <div className="panel">
      <h3>🏆 최근 완료된 업무</h3>
      <ul className="done">
        {done.map((t: any) => <li key={t.id}><button className="link" onClick={() => openTask(t.id)}>✔ {t.title.slice(0, 32)}</button><time>{hhmm(t.finished_at)}</time></li>)}
        {!done.length && <li className="muted">완료 승인된 업무가 아직 없습니다.</li>}
      </ul>
    </div>
  );
}

function DeptChart({ snap }: any) {
  const { data } = useApi<any[]>("/api/departments", [snap.last_seq]);
  const rows = (data ?? []).filter((d) => d.tasks.total > 0);
  const total = rows.reduce((s, d) => s + d.tasks.total, 0);
  let acc = 0;
  const segs = rows.map((d) => { const a = acc; acc += d.tasks.total / total; return { d, a, b: acc }; });
  const grad = segs.map((s) => `${s.d.color} ${s.a * 360}deg ${s.b * 360}deg`).join(",");
  const doneAll = rows.reduce((s, d) => s + d.tasks.done, 0);
  return (
    <div className="panel dept">
      <h3>▮ 부서별 업무 현황</h3>
      {total ? (
        <div className="donut-wrap">
          <div className="donut" style={{ background: `conic-gradient(${grad})` }}><span>{Math.round((doneAll / total) * 100)}%</span></div>
          <ul>{rows.map((d) => <li key={d.id}><i style={{ background: d.color }} />{d.name}<b>{d.tasks.done}/{d.tasks.total}</b></li>)}</ul>
        </div>
      ) : <p className="muted">부서에 배정된 하위 업무가 아직 없습니다.</p>}
    </div>
  );
}

export { api, TASK_KO };
