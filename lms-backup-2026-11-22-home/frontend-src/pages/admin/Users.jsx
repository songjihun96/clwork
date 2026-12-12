// 관리자: 사용자·일괄 등록·부서(조직도)·권한·초대.
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, Confirm, DataTable, Empty, ErrorBox, FormModal, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, hms, minutes, pct, rel, ROLE_NAMES } from "../../lib/format";

function useDepts() {
  return useAsync(() => api.get("/api/admin/departments"), []);
}
function deptOptions(items = []) {
  const kids = {};
  items.forEach((d) => (kids[d.parent_id || 0] = kids[d.parent_id || 0] || []).push(d));
  const out = [];
  const walk = (pid, depth) => (kids[pid] || []).forEach((d) => { out.push([d.id, `${"　".repeat(depth)}${d.name}`]); walk(d.id, depth + 1); });
  walk(0, 0);
  return out;
}

export function Users() {
  const { can } = useAuth();
  const depts = useDepts();
  const list = usePagedList((f) => api.get(`/api/admin/users${qs({ ...f, size: 30 })}`), { q: "", status: "", department_id: "", role: "", inactive_days: "" });
  const [create, setCreate] = useState(false);
  const [bulk, setBulk] = useState(false);
  const [created, setCreated] = useState(null);
  const f = list.filters;
  const [invite, setInvite] = useState(false);
  return (
    <Page title="사용자" actions={can("user.manage") && <><button className="btn" onClick={() => setBulk(true)}>일괄 처리(엑셀·CSV)</button><button className="btn" onClick={() => setCreate(true)}>사용자 직접 등록</button><button className="btn primary" onClick={() => setInvite(true)}>+ 초대 링크 만들기</button></>}>
      <div className="toolbar" role="search">
        <input className="input grow" placeholder="이름·아이디·이메일·사번" value={f.q} onChange={(e) => list.setFilters({ ...f, q: e.target.value })} aria-label="검색" />
        <select className="input" value={f.department_id} onChange={(e) => list.setFilters({ ...f, department_id: e.target.value })} aria-label="부서">
          <option value="">모든 부서</option>{deptOptions(depts.data?.items).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="input" value={f.role} onChange={(e) => list.setFilters({ ...f, role: e.target.value })} aria-label="역할">
          <option value="">모든 역할</option>{Object.entries(ROLE_NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select className="input" value={f.status} onChange={(e) => list.setFilters({ ...f, status: e.target.value })} aria-label="상태">
          <option value="">활성·정지</option><option value="active">정상</option><option value="suspended">정지</option><option value="withdrawn">탈퇴</option></select>
        <select className="input" value={f.inactive_days} onChange={(e) => list.setFilters({ ...f, inactive_days: e.target.value })} aria-label="미접속">
          <option value="">최근 접속 전체</option>{[3, 7, 14, 30].map((d) => <option key={d} value={d}>{d}일 이상 미접속</option>)}</select>
      </div>
      <ErrorBox error={list.error} />
      <DataTable rows={list.data?.items} columns={[
        { key: "name", label: "이름", render: (r) => <Link to={`/admin/users/${r.id}`}>{r.name}</Link> }, { key: "login_id", label: "아이디" },
        { key: "department", label: "부서", render: (r) => r.department || "-" },
        { key: "roles", label: "역할", render: (r) => r.roles.map((x) => <span key={x.id} className="badge" style={{ marginRight: 4 }}>{x.name}</span>) },
        { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "last_active_at", label: "최근 접속", render: (r) => rel(r.last_active_at) }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {create && <FormModal title="사용자 등록" onClose={() => setCreate(false)} initial={{ roles: ["learner"] }}
        onSubmit={async (v) => { const r = await api.post("/api/admin/users", { ...v, email: v.email || null, password: v.password || null }); list.reload(); if (r.temporary_password) setCreated(r); }}
        fields={[{ name: "login_id", label: "아이디", required: true }, { name: "name", label: "이름", required: true }, { name: "email", label: "이메일", type: "email" },
          { name: "phone", label: "휴대폰" }, { name: "department_id", label: "부서", type: "select", number: true, options: deptOptions(depts.data?.items) },
          { name: "employee_no", label: "사번" }, { name: "job_title", label: "직책" },
          { name: "password", label: "비밀번호", type: "password", hint: "비우면 임시 비밀번호를 만들어 한 번 보여 줍니다." }]} />}
      {created && <Modal title="임시 비밀번호" onClose={() => setCreated(null)}><p>{created.name}({created.login_id})의 임시 비밀번호입니다. 지금 한 번만 보여 줍니다.</p>
        <p className="mono" style={{ fontSize: 18 }}>{created.temporary_password}</p></Modal>}
      {bulk && <BulkImport onClose={() => { setBulk(false); list.reload(); }} />}
      {invite && <InviteModal onClose={() => setInvite(false)} />}
    </Page>
  );
}

function BulkImport({ onClose }) {
  const [file, setFile] = useState(null);
  const [mode, setMode] = useState("create");
  const [cur, setCur] = useState("");
  const curs = useAsync(() => api.get("/api/admin/curricula?size=100"), []);
  const [res, setRes] = useState(null);
  const [run, busy] = useAction();
  const send = (dry) => run(async () => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
    fd.append("dry_run", dry ? "true" : "false");
    if (cur) fd.append("curriculum_id", cur);
    setRes(await api.post("/api/admin/users/bulk", fd));
  });
  return (
    <Modal title="사용자 일괄 처리" onClose={onClose} wide footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn" disabled={!file || busy} onClick={() => send(true)}>미리 검사</button>
      <button className="btn primary" disabled={!file || busy || !res?.dry_run || !res.success} onClick={() => send(false)}>검사한 내용으로 실행({res?.success || 0}건)</button></>}>
      <div className="row" style={{ marginBottom: 10 }}>
        <select className="input" style={{ width: "auto" }} value={mode} onChange={(e) => { setMode(e.target.value); setRes(null); }} aria-label="작업">
          <option value="create">대량 등록</option><option value="update">정보 일괄 수정</option><option value="deactivate">대량 비활성화</option></select>
        {mode !== "deactivate" && <select className="input" style={{ width: "auto" }} value={cur} onChange={(e) => setCur(e.target.value)} aria-label="함께 배정할 교육과정">
          <option value="">교육과정 배정 안 함</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>배정: {c.title}</option>)}</select>}
        <input type="file" accept=".csv,.xlsx" onChange={(e) => { setFile(e.target.files[0]); setRes(null); }} aria-label="파일" />
        <button className="btn ghost sm" onClick={() => download("/api/admin/users-template.csv", "users-template.csv")}>양식 내려받기</button>
      </div>
      <p className="small muted">열: 아이디, 이름, 이메일, 전화번호, 부서코드, 사번, 직책, 역할, 비밀번호(비우면 임시 비밀번호). UTF-8·CP949 CSV 또는 XLSX.</p>
      {res && <>
        <div className={`alert ${res.failed ? "warn" : "good"}`}>{res.dry_run ? "검사 결과" : "실행 결과"}: 전체 {res.total} · 성공 {res.success} · 실패 {res.failed}</div>
        <DataTable rows={res.rows.filter((r) => !r.ok)} rowKey="row" columns={[{ key: "row", label: "행", num: true }, { key: "login_id", label: "아이디" },
          { key: "errors", label: "오류", render: (r) => r.errors.join(", ") }]} empty="오류 행이 없습니다" />
        {res.temporary_passwords?.length > 0 && <><h4 style={{ marginTop: 12 }}>임시 비밀번호(한 번만 표시)</h4>
          <DataTable rows={res.temporary_passwords} rowKey="login_id" columns={[{ key: "login_id", label: "아이디" }, { key: "temporary_password", label: "임시 비밀번호", render: (r) => <span className="mono">{r.temporary_password}</span> }]} /></>}
      </>}
    </Modal>
  );
}

export function UserDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data: u, loading, error, reload } = useAsync(() => api.get(`/api/admin/users/${id}`), [id]);
  const roles = useAsync(() => (can("role.manage") ? api.get("/api/admin/roles") : Promise.resolve({ items: [] })), []);
  const depts = useDepts();
  const [tab, setTab] = useState("info");
  const [edit, setEdit] = useState(false);
  const [temp, setTemp] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={u.name} desc={`${u.login_id} · ${u.department || "부서 없음"}`} actions={can("user.manage") && <>
      <button className="btn" onClick={() => setEdit(true)}>정보 수정</button>
      <button className="btn" onClick={() => setConfirm({ text: "모든 기기에서 로그아웃시킬까요?", fn: () => api.post(`/api/admin/users/${id}/force-logout`), ok: "강제 로그아웃했습니다." })}>강제 로그아웃</button>
      <button className="btn" onClick={() => run(async () => setTemp((await api.post(`/api/admin/users/${id}/reset-password`)).temporary_password))}>임시 비밀번호</button>
      {u.status === "active" ? <button className="btn danger" onClick={() => setConfirm({ text: "계정을 정지할까요? 바로 로그아웃되고 로그인할 수 없습니다.", fn: () => api.post(`/api/admin/users/${id}/status`, { status: "suspended" }), ok: "정지했습니다." })}>정지</button>
        : u.status === "suspended" && <button className="btn" onClick={() => run(async () => { await api.post(`/api/admin/users/${id}/status`, { status: "active" }); reload(); }, "복구했습니다.")}>계정 복구</button>}</>}>
      <Tabs value={tab} onChange={setTab} tabs={[["info", "기본"], ["progress", "학습 현황"], ["timeline", "타임라인"], ["history", "시청 이력"], ["security", "기기·세션"]]} />
      {tab === "info" && <div className="grid c2">
        <Card title="정보"><dl className="kv"><dt>상태</dt><dd><Status value={u.status} /></dd><dt>이메일</dt><dd>{u.email || "-"}</dd><dt>휴대폰</dt><dd>{u.phone || "-"}</dd>
          <dt>사번</dt><dd>{u.employee_no || "-"}</dd><dt>직책</dt><dd>{u.job_title || "-"}</dd><dt>가입</dt><dd>{dt(u.created_at)}</dd><dt>최근 로그인</dt><dd>{dt(u.last_login_at)}</dd></dl></Card>
        <Card title="역할">
          {u.roles.map((r) => <div key={r.id} className="row between"><span>{r.name} {r.department_id && <span className="muted small">(부서 #{r.department_id})</span>}</span>
            {can("role.manage") && <button className="btn ghost sm" onClick={() => run(async () => { await api.del(`/api/admin/users/${id}/roles/${r.id}`); reload(); }, "회수했습니다.")}>회수</button>}</div>)}
          {can("role.manage") && <form className="row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.target);
            run(async () => { await api.post(`/api/admin/users/${id}/roles`, { role_key: fd.get("role"), department_id: fd.get("dept") ? Number(fd.get("dept")) : null }); reload(); }, "역할을 부여했습니다."); }}>
            <select name="role" className="input" style={{ width: "auto" }} aria-label="역할">{roles.data?.items.map((r) => <option key={r.id} value={r.key}>{r.name}</option>)}</select>
            <select name="dept" className="input" style={{ width: "auto" }} aria-label="담당 부서"><option value="">(부서 범위 역할) 담당 부서</option>{deptOptions(depts.data?.items).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <button className="btn">부여</button></form>}
        </Card>
        <Card title="수강" className="span2"><DataTable rows={u.enrollments} columns={[{ key: "t", label: "대상", render: (r) => r.curriculum_id ? `교육과정 #${r.curriculum_id}` : `강의 #${r.course_id}` },
          { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "progress", label: "진행", render: (r) => <Progress value={r.progress} /> }, { key: "due_at", label: "마감", render: (r) => dt(r.due_at, false) }]} />
          <div className="row" style={{ marginTop: 10 }}>{["pdf", "xlsx"].map((x) => <button key={x} className="btn sm" onClick={() => run(() => download(`/api/admin/analytics/evidence/${id}?fmt=${x}`, `기록_${u.name}.${x}`))}>교육 이수 기록 {x.toUpperCase()}</button>)}</div></Card>
      </div>}
      {tab === "progress" && <UserProgress id={id} />}
      {tab === "timeline" && <UserTimeline id={id} />}
      {tab === "history" && <UserHistory id={id} />}
      {tab === "security" && <div className="grid c2">
        <Card title="로그인 세션"><DataTable rows={u.sessions} columns={[{ key: "ua", label: "기기", render: (r) => <span className="small">{(r.user_agent || "").slice(0, 60)}</span> }, { key: "ip", label: "IP" }, { key: "last_seen_at", label: "최근", render: (r) => rel(r.last_seen_at) }]} /></Card>
        <Card title="등록 기기"><DataTable rows={u.devices} columns={[{ key: "label", label: "기기", render: (r) => <span className="small">{(r.label || "").slice(0, 60)}</span> }, { key: "last_seen_at", label: "최근", render: (r) => rel(r.last_seen_at) },
          { key: "act", label: "", render: (r) => <span className="row"><button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/users/${id}/devices/${r.id}`, { blocked: !r.blocked }); reload(); })}>{r.blocked ? "차단 해제" : "차단"}</button>
            <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/users/${id}/devices/${r.id}`, { remove: true }); reload(); }, "기기를 해제했습니다.")}>해제</button></span> }]} /></Card></div>}
      {edit && <FormModal title="정보 수정" onClose={() => setEdit(false)} initial={u} onSubmit={async (v) => { await api.patch(`/api/admin/users/${id}`, { name: v.name, email: v.email || null, phone: v.phone || null, department_id: v.department_id, employee_no: v.employee_no, job_title: v.job_title }); reload(); }}
        fields={[{ name: "name", label: "이름", required: true }, { name: "email", label: "이메일", type: "email" }, { name: "phone", label: "휴대폰" },
          { name: "department_id", label: "부서", type: "select", number: true, options: deptOptions(depts.data?.items) }, { name: "employee_no", label: "사번" }, { name: "job_title", label: "직책" }]} />}
      {temp && <Modal title="임시 비밀번호" onClose={() => setTemp(null)}><p>한 번만 보여 줍니다. 사용자에게 안전하게 전달하세요.</p><p className="mono" style={{ fontSize: 18 }}>{temp}</p></Modal>}
      {confirm && <Confirm danger text={confirm.text} onNo={() => setConfirm(null)} onYes={() => { const c = confirm; setConfirm(null); run(async () => { await c.fn(); reload(); }, c.ok); }} />}
    </Page>
  );
}

function UserProgress({ id }) {
  const { data, loading } = useAsync(() => api.get(`/api/admin/users/${id}/progress`), [id]);
  if (loading) return <Loading />;
  if (!data.items.length) return <Empty title="수강 기록이 없습니다" />;
  return data.items.map((en) => (
    <Card key={en.enrollment.id} title={en.title} actions={<><Status value={en.enrollment.status} /><span className="small muted">마감 {dt(en.enrollment.due_at, false)}</span></>}>
      <Progress value={en.enrollment.progress} />
      {en.courses.map((c) => (
        <div key={c.course_id} style={{ marginTop: 12 }}>
          <b>{c.title}</b> {c.completed && <span className="badge good">✓ 완료</span>} <span className="small muted">남은 필수 {c.remaining_required.length}</span>
          <DataTable rows={c.lessons} rowKey="lesson_id" columns={[{ key: "title", label: "차시", render: (l) => <>{l.title} {!l.required && <span className="badge">선택</span>} {l.flagged && <span className="badge warn">! 의심 기록</span>}</> },
            { key: "ratio", label: "시청 구간", render: (l) => <Progress value={l.ratio} /> }, { key: "covered", label: "본 구간", render: (l) => `${hms(l.covered_seconds)} / ${hms(l.duration)}` },
            { key: "watched", label: "누적 재생", num: true, render: (l) => minutes(l.watched_seconds) }, { key: "last", label: "최근", render: (l) => rel(l.last_watched_at) },
            { key: "done", label: "완료", render: (l) => (l.completed ? <span className="badge good">✓</span> : "") }]} />
        </div>))}
    </Card>));
}

function UserTimeline({ id }) {
  const list = usePagedList((f) => api.get(`/api/admin/users/${id}/timeline${qs({ ...f, size: 100 })}`));
  if (list.loading) return <Loading />;
  return <Card><ul className="timeline">{list.data.items.map((a) => <li key={a.id}><time>{dt(a.at).slice(5)}</time><span>{a.title}</span></li>)}</ul>
    <Pager page={list.page} size={100} total={list.data.total} onPage={list.setPage} /></Card>;
}

function UserHistory({ id }) {
  const list = usePagedList((f) => api.get(`/api/admin/users/${id}/watch-history${qs({ ...f, size: 30 })}`));
  return <><DataTable rows={list.data?.items} columns={[{ key: "started_at", label: "시작", render: (r) => dt(r.started_at) }, { key: "lesson", label: "차시" }, { key: "device", label: "기기" },
    { key: "played", label: "인정", num: true, render: (r) => hms(r.played_seconds) }, { key: "rej", label: "불인정", num: true, render: (r) => (r.rejected_seconds ? hms(r.rejected_seconds) : "-") },
    { key: "segments", label: "구간", render: (r) => <span className="small">{r.segments.map(([s, e]) => `${hms(s)}~${hms(e)}`).join(", ")}</span> },
    { key: "status", label: "상태", render: (r) => <><Status value={r.status} /> <span className="small muted">{r.flags.join(", ")}</span></> }]} />
    {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}</>;
}

export function Departments() {
  const { data, loading, reload } = useDepts();
  const [form, setForm] = useState(null);
  const [run] = useAction();
  if (loading) return <Page title="부서·조직도"><Loading /></Page>;
  const kids = {};
  data.items.forEach((d) => (kids[d.parent_id || 0] = kids[d.parent_id || 0] || []).push(d));
  const Node = ({ d, depth }) => (
    <li>
      <div className="row between" style={{ padding: "6px 0", borderBottom: "1px solid var(--border)", paddingLeft: depth * 20 }}>
        <span>{d.kind === "team" ? "▸" : "▪"} <b>{d.name}</b> <span className="muted small">{d.code} · {d.members}명{d.manager_ids.length > 0 && ` · 관리자 ${d.manager_ids.length}`}</span></span>
        <span className="row"><button className="btn ghost sm" onClick={() => setForm({ parent_id: d.id, kind: "team" })}>하위 추가</button>
          <button className="btn ghost sm" onClick={() => setForm(d)}>수정</button>
          <button className="btn ghost sm" onClick={() => run(async () => { await api.del(`/api/admin/departments/${d.id}`); reload(); }, "삭제했습니다.")}>삭제</button></span>
      </div>
      {(kids[d.id] || []).length > 0 && <ul style={{ listStyle: "none", padding: 0 }}>{kids[d.id].map((k) => <Node key={k.id} d={k} depth={depth + 1} />)}</ul>}
    </li>);
  return (
    <Page title="부서·조직도" actions={<button className="btn primary" onClick={() => setForm({ kind: "department" })}>부서 추가</button>}>
      <Card>{data.items.length ? <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>{(kids[0] || []).map((d) => <Node key={d.id} d={d} depth={0} />)}</ul> : <Empty title="부서가 없습니다" />}</Card>
      {form && <FormModal title={form.id ? "부서 수정" : "부서 추가"} initial={form} onClose={() => setForm(null)}
        onSubmit={async (v) => { const body = { name: v.name, parent_id: v.parent_id || null, kind: v.kind || "department", code: v.code || null, sort: v.sort || 0 };
          if (form.id) await api.patch(`/api/admin/departments/${form.id}`, body); else await api.post("/api/admin/departments", body); reload(); }}
        fields={[{ name: "name", label: "이름", required: true }, { name: "code", label: "부서코드", hint: "일괄 등록·인사 연동에 씁니다" },
          { name: "parent_id", label: "상위 부서", type: "select", number: true, options: deptOptions(data.items).filter(([v]) => v !== form.id) },
          { name: "kind", label: "종류", type: "select", placeholder: false, options: [["department", "부서"], ["team", "팀"]] }, { name: "sort", label: "정렬 순서", type: "number" }]} />}
    </Page>
  );
}

export function Roles() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/roles"), []);
  const [form, setForm] = useState(null);
  if (loading) return <Page title="권한"><Loading /></Page>;
  const perms = Object.entries(data.permissions);
  return (
    <Page title="권한" desc="역할은 권한 묶음입니다. 코드는 역할 이름이 아니라 권한으로 판단합니다." actions={<button className="btn primary" onClick={() => setForm({ scope: "tenant", permissions: [] })}>역할 추가</button>}>
      <div className="table-wrap"><table className="t">
        <thead><tr><th>권한</th>{data.items.map((r) => <th key={r.id} className="num"><button className="sort" onClick={() => setForm(r)}>{r.name}</button><div className="small muted">{{ tenant: "기관 전체", department: "담당 부서", own_courses: "담당 강의" }[r.scope]} · {r.members}명</div></th>)}</tr></thead>
        <tbody>{perms.map(([k, label]) => <tr key={k}><td>{label} <span className="mono muted">{k}</span></td>{data.items.map((r) => <td key={r.id} className="num">{r.permissions.includes(k) ? "✓" : ""}</td>)}</tr>)}</tbody>
      </table></div>
      {form && <FormModal title={form.id ? `${form.name} 수정` : "역할 추가"} initial={form} onClose={() => setForm(null)} wide
        onSubmit={async (v) => { const body = { key: v.key, name: v.name, scope: v.scope, permissions: v.permissions || [] };
          if (form.id) await api.patch(`/api/admin/roles/${form.id}`, body); else await api.post("/api/admin/roles", body); reload(); }}
        fields={[{ name: "key", label: "키(영문)", required: true, disabled: !!form.id }, { name: "name", label: "이름", required: true },
          { name: "scope", label: "적용 범위", type: "select", placeholder: false, disabled: form.system, options: [["tenant", "기관 전체"], ["department", "담당 부서(하위 포함)"], ["own_courses", "담당 강의"]] }]}>
        {(v, setV) => <fieldset style={{ border: 0, padding: 0 }}><legend className="small muted">권한</legend><div className="grid c2">{perms.map(([k, label]) =>
          <label key={k} className="check"><input type="checkbox" checked={(v.permissions || []).includes(k)} onChange={(e) => setV({ ...v, permissions: e.target.checked ? [...(v.permissions || []), k] : v.permissions.filter((x) => x !== k) })} />{label}</label>)}</div></fieldset>}
      </FormModal>}
    </Page>
  );
}

// 초대 링크 만들기(어디서든 연다: 왼쪽 메뉴 맨 위 버튼·사용자 화면·초대 화면)
export function InviteModal({ onClose, onMade }) {
  const depts = useDepts();
  const curs = useAsync(() => api.get("/api/admin/curricula?size=100").catch(() => ({ items: [] })), []);
  const [made, setMade] = useState(null);
  const [copied, setCopied] = useState(false);
  if (made) {
    const copy = async () => { try { await navigator.clipboard.writeText(made.link); setCopied(true); } catch { /* 직접 복사 */ } };
    return (
      <Modal title="초대 링크가 만들어졌습니다" onClose={onClose} footer={<button className="btn primary" onClick={onClose}>닫기</button>}>
        <p>이 링크를 문자·메신저·메일로 보내세요. 누르면 이 기관이 선택된 가입 화면이 열립니다.</p>
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input className="input mono" readOnly value={made.link} onFocus={(e) => e.target.select()} aria-label="초대 링크" />
          <button className="btn primary" onClick={copy}>{copied ? "✓ 복사됨" : "복사"}</button>
        </div>
        <p className="small muted" style={{ marginTop: 8 }}>초대 코드: <span className="mono">{made.code}</span> (링크 대신 코드만 알려 줘도 회원가입 화면에서 넣을 수 있습니다)</p>
      </Modal>
    );
  }
  return (
    <FormModal title="초대 링크 만들기" submitLabel="링크 만들기" onClose={onClose}
      initial={{ role_key: "learner", max_uses: 100, expires_days: 30, curriculum_ids: [] }}
      onSubmit={async (v) => { const r = await api.post("/api/admin/invitations", { ...v, email: v.email || null, curriculum_ids: v.curriculum_ids || [] }); setMade(r); onMade?.(r); throw Object.assign(new Error(""), { keepOpen: true }); }}
      fields={[{ name: "role_key", label: "어떤 사람으로 초대하나요?", type: "select", placeholder: false, options: Object.entries(ROLE_NAMES) },
        { name: "max_uses", label: "몇 명까지 가입할 수 있나요?", type: "number", min: 1, hint: "링크를 여러 사람에게 돌리면 넉넉히" },
        { name: "expires_days", label: "며칠 동안 쓸 수 있나요?", type: "number", min: 1 },
        { name: "department_id", label: "부서(선택)", type: "select", number: true, options: deptOptions(depts.data?.items) },
        { name: "email", label: "특정 한 사람만(이메일, 선택)", type: "email", full: true },
        { name: "send_email", label: "그 사람에게 초대 메일도 보내기", type: "checkbox", show: (v) => !!v.email }]}>
      {(v, setV) => (curs.data?.items || []).length > 0 && <div className="field full"><span>가입하면 바로 배정할 교육과정(선택)</span>
        <div className="check-group">{curs.data.items.map((c) => (
          <label key={c.id} className="check"><input type="checkbox" checked={(v.curriculum_ids || []).includes(c.id)}
            onChange={(e) => setV({ ...v, curriculum_ids: e.target.checked ? [...(v.curriculum_ids || []), c.id] : (v.curriculum_ids || []).filter((x) => x !== c.id) })} /> {c.title}</label>))}</div></div>}
    </FormModal>
  );
}

export function Invitations() {
  const list = usePagedList((f) => api.get(`/api/admin/invitations${qs({ ...f, size: 30 })}`));
  const [form, setForm] = useState(false);
  const [copied, setCopied] = useState(null);
  const [run] = useAction();
  return (
    <Page title="초대" desc="초대 링크를 만들어 보내면, 받은 사람이 이 기관 소속으로 가입합니다." actions={<button className="btn primary" onClick={() => setForm(true)}>+ 초대 링크 만들기</button>}>
      <DataTable rows={list.data?.items} columns={[{ key: "code", label: "코드", render: (r) => <span className="mono">{r.code}</span> }, { key: "email", label: "대상", render: (r) => r.email || "누구나" },
        { key: "role_key", label: "역할", render: (r) => ROLE_NAMES[r.role_key] || r.role_key }, { key: "uses", label: "사용", render: (r) => `${r.uses}/${r.max_uses}` },
        { key: "expires_at", label: "만료", render: (r) => dt(r.expires_at) }, { key: "s", label: "상태", render: (r) => (r.revoked ? <span className="badge">취소</span> : r.expires_at && new Date(r.expires_at) < new Date() ? <span className="badge">만료</span> : <span className="badge good">사용 가능</span>) },
        { key: "act", label: "", render: (r) => !r.revoked && <span className="row"><button className="btn sm" onClick={() => { navigator.clipboard?.writeText(r.link).then(() => setCopied(r.id)).catch(() => prompt("이 링크를 복사하세요", r.link)); }}>{copied === r.id ? "✓ 복사됨" : "링크 복사"}</button>
          <button className="btn sm" onClick={() => run(async () => { await api.del(`/api/admin/invitations/${r.id}`); list.reload(); }, "취소했습니다.")}>취소</button></span> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <InviteModal onClose={() => { setForm(false); list.reload(); }} />}
    </Page>
  );
}
