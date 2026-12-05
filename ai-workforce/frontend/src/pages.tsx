import { useEffect, useState } from "react";
import { Agent, api, EMPLOY_KO, hhmm, Snapshot, STATUS_KO, TASK_KO, useApi, VERIFY_KO } from "./api";

function useAction() {
  const [msg, setMsg] = useState<string | null>(null);
  const run = async (fn: () => Promise<any>, ok = "완료") => {
    try { const r = await fn(); setMsg(ok); return r; } catch (e: any) { setMsg(`실패: ${e.message}`); }
  };
  return { msg, run, setMsg };
}

function Page({ title, desc, children }: any) {
  return <div className="page"><h2>{title}</h2>{desc && <p className="desc">{desc}</p>}{children}</div>;
}

// ================================================================ 직원 관리
export function Employees({ snap, onSelect, refresh }: { snap: Snapshot; onSelect: (id: string) => void; refresh: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const { msg, run } = useAction();
  const { data } = useApi<any>(open ? `/api/agents/${open}` : null, [open, snap.last_seq]);
  return (
    <Page title="직원 관리" desc="상태·소속·담당 업무·실행 이력. 퇴사해도 기록은 남고 새 업무는 받지 않습니다.">
      {msg && <p className="flash">{msg}</p>}
      <table className="grid">
        <thead><tr><th>직원</th><th>직무</th><th>부서</th><th>근무</th><th>상태</th><th>모델</th><th>설정</th><th>호출 검증</th><th /></tr></thead>
        <tbody>
          {snap.agents.map((a) => (
            <tr key={a.id} className={open === a.id ? "sel" : ""}>
              <td><button className="link" onClick={() => setOpen(a.id)}>{a.name}</button><small>{a.id}</small></td>
              <td>{a.role}</td>
              <td>
                <select value={a.department_id ?? ""} onChange={(e) => run(() => api(`/api/agents/${a.id}`, { method: "PATCH", json: { department_id: e.target.value } }).then(refresh), "부서 이동·자리 재배치 완료")} aria-label="부서">
                  {snap.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </td>
              <td>
                <select value={a.employment} onChange={(e) => run(() => api(`/api/agents/${a.id}/employment`, { method: "POST", json: { employment: e.target.value } }).then(refresh))} aria-label="근무 상태">
                  {Object.entries(EMPLOY_KO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </td>
              <td><i className={`dot s-${a.status}`} />{STATUS_KO[a.status] ?? a.status}</td>
              <td>{a.model}</td>
              <td>v{a.config_version}</td>
              <td title={a.verify_detail}>{VERIFY_KO[a.verified] ?? a.verified}</td>
              <td><button className="ghost sm" onClick={() => run(() => api(`/api/agents/${a.id}/verify`, { method: "POST" }), "호출 검증 시작(결과는 잠시 뒤 상태에 반영)")}>호출 검증</button>
                <button className="ghost sm" onClick={() => onSelect(a.id)}>사무실에서 보기</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {data && (
        <div className="panel detail">
          <h3>{data.name} · 실행 이력</h3>
          <p className="muted">허용 도구: {data.tools.join(", ") || "없음"} · 쓰기 {data.can_write ? "가능" : "불가"} · 테스트 {data.can_test ? "가능" : "불가"} · 검증: {data.verify_detail || "-"}</p>
          <table className="grid sm">
            <thead><tr><th>시작</th><th>목적</th><th>업무</th><th>상태</th><th>도구</th><th>비용(CLI 보고)</th><th>오류</th></tr></thead>
            <tbody>{data.runs.map((r: any) => (
              <tr key={r.id}><td>{r.started_at.slice(5, 16)}</td><td>{r.purpose}</td><td>{r.task_id ?? "-"}</td><td>{r.status}</td>
                <td>{r.tool_calls}</td><td>{r.cost_usd != null ? `$${r.cost_usd.toFixed(4)}` : "-"}</td><td className="err">{r.error}</td></tr>))}
              {!data.runs.length && <tr><td colSpan={7} className="muted">실행 기록 없음</td></tr>}
            </tbody>
          </table>
          <h4>설정 변경 이력</h4>
          <p className="muted">{data.config_history.map((c: any) => `v${c.version}(${c.hash})`).join(" · ")}</p>
        </div>
      )}
    </Page>
  );
}

// ================================================================ 직원 채용
const TEMPLATES: Record<string, any> = {
  frontend: { role: "앱 개발자", tools: "Read, Grep, Glob, Edit, Write, Bash", model: "sonnet", department_id: "development" },
  backend: { role: "DB 전문가", tools: "Read, Grep, Glob, Edit, Write, Bash", model: "sonnet", department_id: "development" },
  analyst: { role: "데이터 분석가", tools: "Read, Grep, Glob", model: "haiku", department_id: "planning" },
  reviewer: { role: "접근성 전문가", tools: "Read, Grep, Glob", model: "sonnet", department_id: "qa" },
  writer: { role: "문서 작성 담당", tools: "Read, Grep, Glob, Edit, Write", model: "sonnet", department_id: "operations" },
};

export function Hire({ snap, refresh }: { snap: Snapshot; refresh: () => void }) {
  const [f, setF] = useState<any>({ id: "", name: "", rank: "사원", tools: "Read, Grep, Glob", model: "sonnet", department_id: "development", verify: true });
  const { msg, run } = useAction();
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return (
    <Page title="직원 채용" desc="양식을 내면 .claude/agents/<ID>.md(Claude Code 서브에이전트 정의)를 만들고, 안전한 시험 업무로 실제 호출을 검증합니다. 검증을 통과해야 '호출 확인됨'이 됩니다.">
      <div className="chips">{Object.entries(TEMPLATES).map(([k, t]) => <button key={k} onClick={() => setF({ ...f, ...t })}>{t.role}</button>)}</div>
      <form className="form" onSubmit={(e) => { e.preventDefault(); run(() => api("/api/agents/hire", { method: "POST", json: f }).then((r) => { refresh(); return r; }), "등록됨 — 호출 검증 진행 중(직원 관리에서 결과 확인)"); }}>
        <label>직원 ID<input required pattern="[a-z][a-z0-9-]{2,40}" value={f.id} onChange={set("id")} placeholder="db-specialist" /></label>
        <label>이름<input required value={f.name} onChange={set("name")} /></label>
        <label>직무<input required value={f.role ?? ""} onChange={set("role")} /></label>
        <label>직급<input value={f.rank} onChange={set("rank")} /></label>
        <label>부서<select value={f.department_id} onChange={set("department_id")}>{snap.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
        <label>모델<select value={f.model} onChange={set("model")}><option>haiku</option><option>sonnet</option><option>opus</option><option>inherit</option></select></label>
        <label className="full">설명(한 줄)<input value={f.description ?? ""} onChange={set("description")} /></label>
        <label className="full">허용 도구(쉼표, Read·Grep·Glob·Edit·Write·Bash 중)<input value={f.tools} onChange={set("tools")} /></label>
        <label className="full">담당 업무·전문 분야<textarea value={f.duties ?? ""} onChange={set("duties")} /></label>
        <label className="full">기대 결과·완료 기준<textarea value={f.done_criteria ?? ""} onChange={set("done_criteria")} /></label>
        <label className="full">금지 작업·승인 조건<textarea value={f.forbidden ?? ""} onChange={set("forbidden")} placeholder="파일 삭제·운영 배포·외부 발송·권한 확대 금지" /></label>
        <label>하루 예산(USD, 비우면 제한 없음)<input type="number" step="0.1" value={f.daily_budget_usd ?? ""} onChange={(e) => setF({ ...f, daily_budget_usd: e.target.value ? +e.target.value : null })} /></label>
        <label className="check"><input type="checkbox" checked={f.verify} onChange={set("verify")} />등록 직후 실제 호출 검증</label>
        <button className="primary">채용하기</button>
      </form>
      {msg && <p className="flash">{msg}</p>}
    </Page>
  );
}

// ================================================================ 부서
export function Departments({ snap, refresh }: { snap: Snapshot; refresh: () => void }) {
  const { data, reload } = useApi<any[]>("/api/departments", [snap.last_seq]);
  const [f, setF] = useState({ id: "", name: "", color: "#4b8bfb" });
  const { msg, run } = useAction();
  return (
    <Page title="부서 관리" desc="부서별 직원·업무·협업 현황. 부서를 추가하면 직원 배치 때 사무실에 구역이 생깁니다.">
      <div className="cards">
        {(data ?? []).map((d) => (
          <div key={d.id} className="panel" style={{ borderTop: `3px solid ${d.color}` }}>
            <h3>{d.name}</h3><p className="muted">{d.description}</p>
            <p>직원 {d.members.length}명 · 진행 {d.tasks.active} · 완료 {d.tasks.done} · 실패 {d.tasks.failed}</p>
            <ul className="recent">{d.members.map((m: any) => <li key={m.id}><i className={`dot s-${m.status}`} />{m.name} <small>{STATUS_KO[m.status]}</small></li>)}</ul>
          </div>
        ))}
      </div>
      <form className="form inline" onSubmit={(e) => { e.preventDefault(); run(() => api("/api/departments", { method: "POST", json: f }).then(() => { reload(); refresh(); }), "부서 추가됨"); }}>
        <input required placeholder="부서 ID (예: data)" value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} />
        <input required placeholder="부서 이름" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input type="color" value={f.color} onChange={(e) => setF({ ...f, color: e.target.value })} aria-label="부서 색" />
        <button className="primary">부서 추가</button>
      </form>
      {msg && <p className="flash">{msg}</p>}
    </Page>
  );
}

// ================================================================ 업무
export function Tasks({ openTask }: { openTask: (id: string) => void }) {
  const [status, setStatus] = useState("");
  const { data } = useApi<any[]>(`/api/tasks${status ? `?status=${status}` : ""}`, [status]);
  const byDate: Record<string, any[]> = {};
  (data ?? []).forEach((t) => { (byDate[t.request_date] ??= []).push(t); });
  return (
    <Page title="업무 관리" desc="Google Docs 날짜별 요청에서 만든 업무. 진행률은 하위 작업 완료 비율이 있을 때만 표시합니다.">
      <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="상태"><option value="">모든 상태</option>{Object.entries(TASK_KO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      {Object.entries(byDate).map(([d, ts]) => (
        <div key={d}>
          <h3>{d} 요청</h3>
          <table className="grid">
            <thead><tr><th>Task ID</th><th>요청</th><th>분류</th><th>우선</th><th>프로젝트</th><th>상태</th><th>진행</th><th>문서 반영</th><th>막힌 이유·다음 조치</th></tr></thead>
            <tbody>{ts.map((t) => (
              <tr key={t.id}>
                <td><button className="link" onClick={() => openTask(t.id)}>{t.id}</button>{t.version > 1 && <small>v{t.version}</small>}</td>
                <td className="wrap">{t.title}</td><td>{t.category}</td><td>{t.priority}</td><td>{t.project_id ?? "미등록"}</td>
                <td><span className={`tag t-${t.status}`}>{TASK_KO[t.status]}</span></td>
                <td>{t.progress != null ? `${Math.round(t.progress * 100)}%` : <small>수집 중</small>}</td>
                <td>{t.doc_updates ? `${t.doc_updates}건` : "-"}</td>
                <td className="wrap small">{t.blocked_reason}{t.next_action && <><br />→ {t.next_action}</>}</td>
              </tr>))}</tbody>
          </table>
        </div>
      ))}
      {data && !data.length && <p className="muted">업무가 없습니다. Google Docs 연동 화면에서 DRY RUN 으로 먼저 확인하세요.</p>}
    </Page>
  );
}

export function TaskDetail({ id, onClose, snap }: { id: string; onClose: () => void; snap: Snapshot }) {
  const { data, error } = useApi<any>(`/api/tasks/${id}`, [snap.last_seq]);
  const { msg, run } = useAction();
  const name = (aid: string) => snap.agents.find((a) => a.id === aid)?.name ?? aid;
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label="업무 상세" onClick={onClose}>
      <div className="modal-body" onClick={(e) => e.stopPropagation()}>
        <button className="close" onClick={onClose} aria-label="닫기">×</button>
        {error && <p className="err">{error}</p>}
        {data && (<>
          <h2>{data.id} <span className={`tag t-${data.status}`}>{TASK_KO[data.status]}</span></h2>
          <p className="wrap">{data.title}</p>
          <p className="muted">요청일 {data.request_date} · 분류 {data.category} · 난이도 {data.difficulty ?? "-"} · 위험 {data.risk || "-"} · 프로젝트 {data.project_id ?? "미등록"} · <a href={data.doc_url} target="_blank" rel="noreferrer">원본 문서</a></p>
          {data.blocked_reason && <p className="warn">사유: {data.blocked_reason}</p>}
          <div className="row">
            <button className="ghost sm" onClick={() => run(() => api(`/api/tasks/${id}/process`, { method: "POST" }), "처리 시작(토글이 켜진 단계까지)")}>지금 처리/재시도</button>
            <button className="ghost sm" onClick={() => run(() => api(`/api/tasks/${id}/cancel`, { method: "POST", json: { reason: "관리자 취소" } }), "취소됨")}>취소</button>
            {msg && <span className="flash">{msg}</span>}
          </div>
          {data.detail && <details><summary>문서 상세 설명</summary><pre>{data.detail}</pre></details>}
          <h3>원문 버전</h3>
          <ul className="recent">{data.sources.map((s: any) => <li key={s.id}>v{s.version} {s.current ? "(현재)" : ""} [{s.tab_title}] {s.text} <small>위치 {s.start_index}–{s.end_index}</small></li>)}</ul>
          <h3>하위 작업·담당</h3>
          <table className="grid sm"><thead><tr><th>키</th><th>담당</th><th>목표</th><th>상태</th><th>파일</th></tr></thead>
            <tbody>{data.subtasks.map((s: any) => <tr key={s.id}><td>{s.key}</td><td>{name(s.assignee_id)}</td><td className="wrap">{s.title}</td><td>{TASK_KO[s.status]}</td><td className="small">{(s.files ?? []).join(", ")}</td></tr>)}
              {!data.subtasks.length && <tr><td colSpan={5} className="muted">배정 전</td></tr>}</tbody></table>
          <h3>실제 실행</h3>
          <table className="grid sm"><thead><tr><th>시각</th><th>직원</th><th>목적</th><th>상태</th><th>결과/오류</th></tr></thead>
            <tbody>{data.runs.map((r: any) => <tr key={r.id}><td>{hhmm(r.started_at)}</td><td>{name(r.agent_id)}</td><td>{r.purpose}</td><td>{r.status}</td><td className="wrap small">{r.error || (r.result_json?.summary ?? "")}</td></tr>)}
              {!data.runs.length && <tr><td colSpan={5} className="muted">실행 없음</td></tr>}</tbody></table>
          <h3>QA·보안</h3>
          <ul className="recent">
            {data.qa.map((q: any) => <li key={q.id}><span className={`r-${q.result}`}>{q.result}</span> [{q.source}] {q.name} {q.command && <code>{q.command}</code>} <small>시도 {q.attempt}</small></li>)}
            {data.security.map((s: any) => <li key={s.id}>보안 검토 {s.passed ? "통과" : "실패"} — {s.summary}</li>)}
            {!data.qa.length && !data.security.length && <li className="muted">아직 없음</li>}
          </ul>
          {data.result?.files && (<><h3>변경</h3><p className="small">브랜치 {data.result.branch} {data.result.commit ? `@${data.result.commit.slice(0, 8)}` : "(미커밋)"} · 파일 {data.result.files.join(", ")}</p><details><summary>되돌리기</summary><pre>{data.result.rollback}</pre></details></>)}
          <h3>문서 반영</h3>
          <ul className="recent">{data.doc_updates.map((d: any) => <li key={d.id}>{d.kind} · {d.status} {d.anchored ? "" : d.kind !== "strikethrough" ? "(문서 전체 댓글)" : ""} {d.error}</li>)}{!data.doc_updates.length && <li className="muted">없음</li>}</ul>
          <h3>업무 메시지</h3>
          <ul className="msgs">{data.messages.map((m: any) => <li key={m.id}><b>{name(m.sender_id)}</b> → {m.recipient_id ? name(m.recipient_id) : m.channel} <small>{m.kind} {hhmm(m.created_at)}</small><pre>{m.content.slice(0, 1200)}</pre></li>)}{!data.messages.length && <li className="muted">없음</li>}</ul>
        </>)}
      </div>
    </div>
  );
}

// ================================================================ 대화
export function Chat({ snap }: { snap: Snapshot }) {
  const [ch, setCh] = useState("");
  const { data } = useApi<any>(`/api/messages${ch ? `?channel=${encodeURIComponent(ch)}` : ""}`, [ch, snap.last_seq]);
  const name = (aid: string) => snap.agents.find((a) => a.id === aid)?.name ?? aid;
  const fixed = ["all", ...snap.departments.map((d) => `dept:${d.id}`)];
  const chans = Array.from(new Set([...fixed, ...(data?.channels ?? [])]));
  return (
    <Page title="직원 간 대화" desc="실제 실행에서 오간 작업 패킷·결과·질문만 기록됩니다(꾸민 대화 없음).">
      <div className="chat">
        <div className="chan-list">
          <button className={!ch ? "on" : ""} onClick={() => setCh("")}>전체 보기</button>
          {chans.map((c) => <button key={c} className={ch === c ? "on" : ""} onClick={() => setCh(c)}>{c.startsWith("dept:") ? snap.departments.find((d) => `dept:${d.id}` === c)?.name + " 채널" : c === "all" ? "전체 회의" : c}</button>)}
        </div>
        <ul className="msgs">
          {(data?.messages ?? []).map((m: any) => (
            <li key={m.id}><b>{name(m.sender_id)}</b> → {m.recipient_id ? name(m.recipient_id) : m.channel} <small>{m.kind} · {m.created_at.slice(5, 16)} {m.run_id ? `· 실행 ${m.run_id}` : ""}</small><pre>{m.content.slice(0, 2000)}</pre></li>
          ))}
          {data && !data.messages.length && <li className="muted">이 채널에 기록된 메시지가 없습니다.</li>}
        </ul>
      </div>
    </Page>
  );
}

// ================================================================ 회의
export function Meetings({ snap }: { snap: Snapshot }) {
  const { data, reload } = useApi<any[]>("/api/meetings", [snap.last_seq]);
  const [open, setOpen] = useState<string | null>(null);
  const { data: m } = useApi<any>(open ? `/api/meetings/${open}` : null, [open, snap.last_seq]);
  const [f, setF] = useState<any>({ purpose: "", agenda: "", participants: [] as string[] });
  const { msg, run } = useAction();
  const name = (aid: string) => snap.agents.find((a) => a.id === aid)?.name ?? aid;
  const KIND: Record<string, string> = { opinion: "의견", decision: "결정", disagreement: "미합의", open_item: "미결", followup: "후속" };
  return (
    <Page title="회의 및 협업" desc="회의를 열면 참가 직원이 실제로 의견을 내고, 팀장이 결정·미합의·미결을 근거와 함께 기록합니다.">
      <div className="split">
        <div>
          <ul className="list">{(data ?? []).map((x) => <li key={x.id}><button className={open === x.id ? "on" : ""} onClick={() => setOpen(x.id)}>{x.purpose}<small>{x.status === "open" ? "진행 중" : "종료"} · {x.started_at.slice(5, 16)} · 기록 {x.notes}</small></button></li>)}
            {data && !data.length && <li className="muted">열린 회의가 없습니다.</li>}</ul>
          <form className="form" onSubmit={(e) => { e.preventDefault(); run(() => api("/api/meetings", { method: "POST", json: f }).then(reload), "회의 시작(직원 실행)"); }}>
            <label className="full">회의 목적<input required value={f.purpose} onChange={(e) => setF({ ...f, purpose: e.target.value })} /></label>
            <label className="full">안건<textarea value={f.agenda} onChange={(e) => setF({ ...f, agenda: e.target.value })} /></label>
            <fieldset className="full"><legend>참가 직원(최대 5)</legend>
              {snap.agents.filter((a) => a.employment === "active").map((a) => (
                <label key={a.id} className="check"><input type="checkbox" checked={f.participants.includes(a.id)}
                  onChange={(e) => setF({ ...f, participants: e.target.checked ? [...f.participants, a.id] : f.participants.filter((x: string) => x !== a.id) })} />{a.name}</label>))}
            </fieldset>
            <button className="primary">회의 열기</button>
          </form>
          {msg && <p className="flash">{msg}</p>}
        </div>
        <div className="panel">
          {m ? (<>
            <h3>{m.purpose}</h3><p className="muted">안건: {m.agenda || "-"} · 참가: {m.participants.map(name).join(", ")}</p>
            {m.notes.map((n: any) => (
              <div key={n.id} className={`note k-${n.kind}`}><b>{KIND[n.kind] ?? n.kind}</b> {n.agent_id && <span>{name(n.agent_id)}</span>}
                <EditableNote note={n} /></div>))}
          </>) : <p className="muted">회의를 고르면 회의록이 보입니다.</p>}
        </div>
      </div>
    </Page>
  );
}

function EditableNote({ note }: { note: any }) {
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState(note.content);
  if (!edit) return <span> {note.content} {note.basis && <small>— 근거: {note.basis}</small>} <button className="link sm" onClick={() => setEdit(true)}>고치기</button>{note.edited_by && <small> (수정됨: {note.edited_by})</small>}</span>;
  return <span><input value={v} onChange={(e) => setV(e.target.value)} /><button className="ghost sm" onClick={() => api(`/api/meetings/notes/${note.id}`, { method: "PATCH", json: { content: v } }).then(() => setEdit(false))}>저장</button></span>;
}

// ================================================================ 성과
export function Performance() {
  const [days, setDays] = useState(30);
  const { data } = useApi<any>(`/api/performance?days=${days}`, [days]);
  const LABEL: Record<string, string> = { completion_rate: "완료율", qa_pass_rate: "QA 통과율", rework_rate: "재작업률", error_rate: "오류율", avg_minutes: "평균 처리(분)", collab_count: "협업 수", avg_difficulty: "평균 난이도" };
  const fmt = (k: string, m: any) => m?.value == null ? <small className="muted">평가 자료 부족 (n={m?.sample ?? 0})</small> : k.endsWith("rate") ? `${Math.round(m.value * 100)}% (n=${m.sample})` : `${m.value} (n=${m.sample})`;
  return (
    <Page title="성과 평가" desc="개선·배정 참고용입니다. 표본이 3건 미만이면 점수를 만들지 않습니다. 같은 직무끼리만 비교하세요.">
      <select value={days} onChange={(e) => setDays(+e.target.value)} aria-label="기간"><option value={7}>최근 7일</option><option value={30}>최근 30일</option><option value={90}>최근 90일</option></select>
      {data && (<>
        <table className="grid">
          <thead><tr><th>직원</th><th>직무</th><th>실행</th>{Object.keys(LABEL).map((k) => <th key={k}>{LABEL[k]}</th>)}<th>비용(CLI)</th><th>신뢰도</th><th>개선 권고</th></tr></thead>
          <tbody>{data.agents.map((a: any) => (
            <tr key={a.agent_id}><td>{a.name}</td><td>{a.role}</td><td>{a.runs}</td>
              {Object.keys(LABEL).map((k) => <td key={k}>{a.metrics[k] ? fmt(k, a.metrics[k]) : <small className="muted">자료 없음</small>}</td>)}
              <td>{a.cost_usd != null ? `$${a.cost_usd}` : "-"}</td><td>{a.reliability}</td><td className="small">{a.advice.join(" / ") || "-"}</td></tr>))}</tbody>
        </table>
        <h3>지표 산식</h3>
        <ul className="recent">{Object.entries(data.formulas).map(([k, v]) => <li key={k}><b>{LABEL[k]}</b>: {String(v)}</li>)}</ul>
      </>)}
    </Page>
  );
}

// ================================================================ 사무실 확장
export function OfficeEditor({ snap, refresh }: { snap: Snapshot; refresh: () => void }) {
  const { data: hist, reload } = useApi<any[]>("/api/office/history", [snap.layout.version]);
  const [lay, setLay] = useState<any>(snap.layout);
  useEffect(() => setLay(snap.layout), [snap.layout.version]);
  const { msg, run } = useAction();
  const moveDesk = (agent: string, dx: number, dy: number) => setLay({ ...lay, desks: lay.desks.map((d: any) => d.agent_id === agent ? { ...d, x: d.x + dx, y: d.y + dy } : d) });
  const name = (aid: string) => snap.agents.find((a: Agent) => a.id === aid)?.name ?? aid;
  return (
    <Page title="사무실 확장" desc="구역·책상 배치는 버전으로 저장되고 언제든 이전 버전으로 되돌릴 수 있습니다. 직원이 늘면 빈 자리에 구역을, 층이 차면 새 층을 만듭니다.">
      <div className="row">
        <button className="primary" onClick={() => run(() => api("/api/office/auto", { method: "POST" }).then(refresh), "자동 배치 완료")}>빈 자리 자동 배치</button>
        <button className="ghost" onClick={() => run(() => api("/api/office", { method: "PUT", json: { ...lay, note: "수동 배치" } }).then(() => { refresh(); reload(); }), "저장됨")}>수동 배치 저장</button>
        <button className="ghost" onClick={() => confirm("기본 배치로 초기화할까요? (이전 버전은 보존됩니다)") && run(() => api("/api/office/reset", { method: "POST" }).then(refresh), "초기화됨")}>레이아웃 초기화</button>
        {msg && <span className="flash">{msg}</span>}
      </div>
      <div className="split">
        <div className="panel">
          <h3>층·구역</h3>
          {lay.floors.map((f: any) => <div key={f.floor}><b>{f.floor}층</b> ({f.width}×{f.height})<ul className="recent">{f.zones.map((z: any) => <li key={z.id}>{z.name} <small>({z.x},{z.y}) {z.w}×{z.h}</small></li>)}</ul></div>)}
          <h3>책상(수동 이동)</h3>
          <table className="grid sm"><tbody>{lay.desks.map((d: any) => (
            <tr key={d.agent_id}><td>{name(d.agent_id)}</td><td>{d.floor}층 {d.zone}</td><td>({d.x},{d.y})</td>
              <td><button className="ghost sm" onClick={() => moveDesk(d.agent_id, -1, 0)} aria-label="왼쪽">←</button><button className="ghost sm" onClick={() => moveDesk(d.agent_id, 1, 0)} aria-label="오른쪽">→</button>
                <button className="ghost sm" onClick={() => moveDesk(d.agent_id, 0, -1)} aria-label="위">↑</button><button className="ghost sm" onClick={() => moveDesk(d.agent_id, 0, 1)} aria-label="아래">↓</button></td></tr>))}</tbody></table>
        </div>
        <div className="panel">
          <h3>변경 이력</h3>
          <ul className="recent">{(hist ?? []).map((h) => <li key={h.version}>v{h.version} {h.current && <b>(현재)</b>} {h.note} <small>{h.changed_by} {h.created_at.slice(5, 16)}</small>
            {!h.current && <button className="link sm" onClick={() => run(() => api(`/api/office/restore/${h.version}`, { method: "POST" }).then(refresh), `v${h.version} 복원`)}>복원</button>}</li>)}</ul>
        </div>
      </div>
    </Page>
  );
}

// ================================================================ Google Docs
export function GoogleDocs({ refresh }: { refresh: () => void }) {
  const { data } = useApi<any>("/api/google/status");
  const { data: reports, reload } = useApi<string[]>("/api/reports");
  const [rep, setRep] = useState<string | null>(null);
  const { data: body } = useApi<any>(rep ? `/api/reports/${rep}` : null, [rep]);
  const { msg, run, setMsg } = useAction();
  const [docJson, setDocJson] = useState("");
  const [withAgents, setWithAgents] = useState(false);
  const poll = (job: any) => {
    const t = setInterval(async () => {
      let j: any;
      try { j = await api(`/api/jobs/${job.id}`); } catch (e: any) { clearInterval(t); setMsg(`상태 확인 실패: ${e.message}`); return; }
      if (j.status === "running") return;
      clearInterval(t); reload(); refresh();
      if (j.status === "error") { setMsg(`실패: ${typeof j.result === "string" ? j.result : "오류"}`); return; }
      const r = j.result || {};
      setMsg(`끝남: ${r.status ?? j.status}${Array.isArray(r.summary?.ingest?.new) ? ` · 신규 요청 ${r.summary.ingest.new.length}건` : ""}${r.summary?.doc_changes?.changed ? ` · 달라진 줄 ${r.summary.doc_changes.changed}개(새 요청 ${r.summary.doc_changes.new?.length ?? 0}·보충 ${(r.summary.doc_changes.updated?.length ?? 0) + (r.summary.doc_changes.detail?.length ?? 0)}${r.summary.doc_changes.error ? " · " + r.summary.doc_changes.error : ""})` : ""}${r.summary?.error ? ` · ${r.summary.error}` : ""}`);
      if (r.report) setRep(String(r.report).split(/[\\/]/).pop() || null);
    }, 1500);
  };
  return (
    <Page title="Google Docs 연동" desc="날짜별 요청 섹션을 읽어 업무로 만듭니다. 처음에는 반드시 DRY RUN(읽기·분석만)으로 확인하세요.">
      {data && (
        <div className="panel">
          <p>문서: <a href={data.doc_url} target="_blank" rel="noreferrer">{data.doc_id}</a></p>
          <p>인증: <b className={data.auth.valid ? "ok" : "warn"}>{data.auth.valid ? "정상" : "미완료"}</b> — {data.auth.detail}</p>
          <p className="muted">요청 권한: {data.scopes.join(", ")} · 댓글은 문서 전체 댓글로 남깁니다(Drive API 로는 문장 고정 댓글을 만들 수 없음).</p>
          {!data.auth.valid && <p className="muted">설정: docs/GOOGLE_OAUTH_SETUP.md 를 따라 OAuth 클라이언트 파일을 두고 <code>python -m app.cli auth-google</code> 실행</p>}
        </div>
      )}
      <div className="row">
        <input className="grow" placeholder="(선택) documents.get JSON 파일 경로 — 인증 전 오프라인 확인용" value={docJson} onChange={(e) => setDocJson(e.target.value)} />
        <label className="check"><input type="checkbox" checked={withAgents} onChange={(e) => setWithAgents(e.target.checked)} />팀장에게 배정 계획도 묻기(실제 호출)</label>
        <button className="primary" onClick={() => run(() => api("/api/pipeline/run", { method: "POST", json: { mode: "dry-run", doc_json: docJson || undefined, with_agents: withAgents } }).then(poll), "DRY RUN 실행 중…")}>DRY RUN</button>
        <button className="ghost" onClick={() => confirm("토글이 켜진 단계까지 실제로 실행합니다. 계속할까요?") && run(() => api("/api/pipeline/run", { method: "POST", json: { mode: "run-now", doc_json: docJson || undefined } }).then(poll), "실행 중…")}>지금 실행</button>
        {msg && <span className="flash">{msg}</span>}
      </div>
      <div className="split">
        <ul className="list">{(reports ?? []).map((r) => <li key={r}><button className={rep === r ? "on" : ""} onClick={() => setRep(r)}>{r}</button></li>)}</ul>
        <pre className="report">{body?.body?.split("<details>")[0] ?? "보고서를 고르세요."}</pre>
      </div>
    </Page>
  );
}

// ================================================================ 설정
const TOGGLES: [string, string][] = [
  ["doc_auto_read", "문서 자동 읽기"], ["task_auto_analyze", "업무 자동 분석"], ["task_auto_assign", "업무 자동 배정"],
  ["code_auto_edit", "코드 자동 수정"], ["qa_auto", "QA 자동 실행"], ["security_auto", "보안 검토 자동 실행"],
  ["docs_auto_update", "Google Docs 자동 업데이트"], ["schedule", "예약 실행(문서 자동 확인)"], ["auto_deploy", "자동 배포(이 시스템에서 켤 수 없음)"],
];

const LIMIT_LABELS: Record<string, string> = {
  max_concurrency: "동시에 일하는 직원 수", daily_agent_calls: "하루 직원 호출 한도", max_rework: "QA 실패 시 재작업 횟수",
  max_retries: "실패·막힌 업무 재시도 횟수", agent_timeout_s: "직원 1회 최대 시간(초)", stale_after_s: "응답 없음 판정(초)",
  schedule_interval_min: "문서 확인 간격(분, 최소 5)",
  dev_parallel: "동시에 일하는 개발자(보통 업무)", dev_parallel_max: "복잡한 업무 때 최대 개발자",
};
const hm = (iso?: string | null) => (iso ? iso.slice(5, 16).replace("T", " ") : "—");

export function Settings({ refresh }: { refresh: () => void }) {
  const { data, reload } = useApi<any>("/api/system");
  const { msg, run } = useAction();
  const [limits, setLimits] = useState<any>(null);
  useEffect(() => { if (data && !limits) setLimits(data.limits); }, [data, limits]);
  useEffect(() => { const id = window.setInterval(reload, 30_000); return () => window.clearInterval(id); }, [reload]);
  if (!data) return null;
  const t = data.toggles;
  const sc = data.schedule || {};
  return (
    <Page title="시스템 설정" desc="운영 모드 토글은 하나씩 켤 수 있습니다. 최초 실행은 모두 꺼진 DRY RUN 상태입니다.">
      <div className="split">
        <div className="panel">
          <h3>운영 모드</h3>
          {TOGGLES.map(([k, label]) => (
            <label key={k} className="toggle">
              <input type="checkbox" checked={!!t[k]} disabled={k === "auto_deploy"}
                onChange={(e) => run(() => api("/api/settings/toggles", { method: "PUT", json: { ...t, [k]: e.target.checked } }).then(() => { reload(); refresh(); }), `${label} ${e.target.checked ? "켬" : "끔"}`)} />
              <span>{k === "schedule" ? `예약 실행(${sc.interval_min ?? 10}분마다 문서 확인)` : label}</span>
            </label>))}
          {msg && <p className="flash">{msg}</p>}
          <h3>실행 한도</h3>
          {limits && Object.entries(limits).map(([k, v]) => (
            <label key={k} className="lim" title={k}>{LIMIT_LABELS[k] ?? k}<input type="number" value={v as number} onChange={(e) => setLimits({ ...limits, [k]: +e.target.value })} /></label>))}
          <button className="ghost" onClick={() => run(() => api("/api/settings/limits", { method: "PUT", json: limits }).then(reload), "한도 저장")}>한도 저장</button>
        </div>
        <div className="panel">
          <h3>Claude CLI</h3>
          <p>{data.cli.installed ? data.cli.version : "설치 안 됨"} · {data.cli.ready ? <b className="ok">실행 가능</b> : <b className="warn">{data.cli.detail}</b>}</p>
          <h3>프로젝트</h3>
          <p className="muted">설정 파일 {data.projects_file} {data.projects_file_exists ? "" : "(없음 — config/projects.example.yaml 을 복사해 경로를 직접 적으세요)"}</p>
          <ul className="recent">{data.projects.map((p: any) => <li key={p.id}><b>{p.name}</b> {p.path} <span className={p.connected === "ok" ? "ok" : "warn"}>{p.connected}</span> <small>{p.connect_detail}</small></li>)}
            {!data.projects.length && <li className="muted">등록된 프로젝트 없음 → 코드 수정 업무는 BLOCKED</li>}</ul>
          <h3>문서 자동 확인</h3>
          {sc.enabled
            ? <p>{sc.interval_min}분마다 · 마지막 {hm(sc.last_check)} · 다음 {hm(sc.next_check)} {sc.last_result && <small className={/fail|error/.test(sc.last_result) ? "err" : "muted"}>{sc.last_result === "quiet" ? "바뀐 것 없음" : sc.last_result}</small>}
              {!t.doc_auto_read && <><br /><small className="warn">'문서 자동 읽기'가 꺼져 있어 확인만 하고 업무로 등록하지 않습니다(DRY RUN)</small></>}</p>
            : <p className="muted">꺼짐 — '예약 실행'을 켜면 서버가 {sc.interval_min ?? 10}분마다 문서를 확인합니다. 바뀐 것이 없으면 기록을 남기지 않습니다.</p>}
          <h3>최근 실행</h3>
          <ul className="recent">{data.scheduler_runs.map((r: any) => <li key={r.id}>#{r.id} {r.mode} · {r.status} · {r.started_at.slice(5, 16)} {r.error && <small className="err">{r.error.slice(0, 80)}</small>}</li>)}</ul>
          <h3>감사 로그</h3>
          <ul className="recent">{data.audit.map((a: any) => <li key={a.id}><small>{a.ts.slice(5, 16)}</small> {a.actor} {a.action} {a.target} {a.note}</li>)}</ul>
          <p className="muted">DB: {data.db}</p>
        </div>
      </div>
    </Page>
  );
}
