// 플랫폼 최고관리자: 기관 생성·정지·도메인·계약, 전체 통계, 서버 상태, 로그, 백업, 점검 모드, AI 사용량.
import { useEffect, useRef, useState } from "react";
import { NavLink, Route, Routes, useNavigate, useSearchParams } from "react-router-dom";
import { BarsChart } from "../../components/charts";
import { Card, DataTable, Empty, FormModal, Loading, Modal, Pager, Progress, Stat, Status, Tabs, useAction, useAsync, usePagedList, useToast } from "../../components/ui";
import { api, deviceId, qs, tokens } from "../../lib/api";
import { bytes, dt, num, pct, rel, won } from "../../lib/format";
import { BILLING_STATE } from "../../components/BillingBanner";

const KIND = { company: "기업", school: "학교", academy: "교육기관", public: "공공기관", instructor: "강사" };

function PLogin({ onDone }) {
  const [f, setF] = useState({ login_id: "", password: "" });
  const [err, setErr] = useState(null);
  return (
    <main className="auth-wrap" id="main"><div className="card auth-card">
      <h1>플랫폼 관리</h1>
      {err && <div className="alert bad" role="alert">{err}</div>}
      <form onSubmit={async (e) => { e.preventDefault(); try { const r = await api.post("/api/platform/auth/login", { ...f, device_id: deviceId() }); tokens.setPlatform(r.token); onDone(r.user); } catch (ex) { setErr(ex.message); } }}>
        <label className="field"><span>아이디</span><input className="input" value={f.login_id} onChange={(e) => setF({ ...f, login_id: e.target.value })} required autoComplete="username" /></label>
        <label className="field"><span>비밀번호</span><input className="input" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required autoComplete="current-password" /></label>
        <button className="btn primary block">로그인</button></form>
    </div></main>
  );
}

// 강사의 연회비 무통장입금 신청을 놓치지 않게: 1분마다 '입금 대기' 수를 묻고, 메뉴·탭 제목에 숫자를 띄우고, 새 신청이면 알린다
function usePendingDeposits(on) {
  const toast = useToast();
  const [pend, setPend] = useState(null);
  const last = useRef(null);
  useEffect(() => {
    if (!on) return undefined;
    let alive = true;
    const tick = () => api.get("/api/platform/saas-orders/pending").then((d) => {
      if (!alive) return;
      if (last.current !== null && d.latest_id && d.latest_id !== last.current && d.awaiting_deposit > 0) {
        toast(`새 연회비 입금 신청이 들어왔습니다(입금 대기 ${d.awaiting_deposit}건).`);
        try { if (window.Notification?.permission === "granted") new window.Notification("연회비 입금 신청", { body: `입금 대기 ${d.awaiting_deposit}건 — 통장을 확인해 주세요.` }); } catch { /* */ }
      }
      last.current = d.latest_id || 0;
      setPend(d);
    }).catch(() => {});
    tick();
    const t = setInterval(tick, 60000);
    return () => { alive = false; clearInterval(t); };
  }, [on]); // eslint-disable-line
  const n = pend?.awaiting_deposit || 0;
  useEffect(() => { document.title = `${n ? `(${n}) ` : ""}플랫폼 관리`; }, [n]);
  return pend;
}

export function Platform() {
  const [ok, setOk] = useState(!!tokens.platform());
  const pend = usePendingDeposits(ok);
  if (!ok) return <PLogin onDone={() => setOk(true)} />;
  const waiting = pend?.awaiting_deposit || 0;
  return (
    <div className="admin">
      <aside className="side" aria-label="플랫폼 메뉴">
        <div className="brand" style={{ padding: "6px 8px 14px" }}><span className="dot">P</span>플랫폼 관리</div>
        {[["/platform", "전체 현황"], ["/platform/tenants", "기관"], ["/platform/plans", "요금제"], ["/platform/saas-orders", "연회비 결제"], ["/platform/monitor", "서버 상태"], ["/platform/logs", "로그"], ["/platform/backups", "백업"], ["/platform/ai", "AI 사용량"], ["/platform/integrations", "외부 연동"], ["/platform/audit", "감사 기록"]].map(([to, l]) =>
          <NavLink key={to} to={to === "/platform/saas-orders" && waiting ? `${to}?status=awaiting_deposit` : to} end={to === "/platform"}>{l}
            {to === "/platform/saas-orders" && waiting > 0 && <span className="badge warn" style={{ marginLeft: 6 }} aria-label={`입금 대기 ${waiting}건`}>{waiting}</span>}</NavLink>)}
        <h5>나</h5><a href="#" onClick={(e) => { e.preventDefault(); tokens.setPlatform(null); setOk(false); }}>로그아웃</a>
      </aside>
      <div className="admin-main"><main className="page" id="main">
        <Routes>
          <Route index element={<Overview pend={pend} />} /><Route path="tenants" element={<Tenants />} /><Route path="plans" element={<Plans />} /><Route path="saas-orders" element={<SaasOrders />} /><Route path="monitor" element={<Monitor />} />
          <Route path="logs" element={<Logs />} /><Route path="backups" element={<Backups />} /><Route path="ai" element={<AIUsage />} /><Route path="integrations" element={<Integrations />} /><Route path="audit" element={<AuditAll />} />
        </Routes>
      </main></div>
    </div>
  );
}

function Overview({ pend }) {
  const { data, loading } = useAsync(() => api.get("/api/platform/stats"), []);
  const [perm, setPerm] = useState(() => { try { return window.Notification?.permission || "unsupported"; } catch { return "unsupported"; } });
  if (loading) return <Loading />;
  return (
    <>
      <h1>전체 현황</h1>
      {pend?.awaiting_deposit > 0 && (
        <div className="alert warn" role="status"><div>
          <b>연회비 입금 확인을 기다리는 신청 {pend.awaiting_deposit}건</b> ({won(pend.amount)}) — 통장에서 입금을 확인한 뒤 '입금 확인'을 눌러 주세요.
          <div style={{ marginTop: 6 }}><NavLink className="btn sm primary" to="/platform/saas-orders?status=awaiting_deposit">입금 대기 보기</NavLink></div>
        </div></div>)}
      {perm === "default" && (
        <p className="small muted">이 창을 열어 둔 동안 새 입금 신청을 바탕화면 알림으로도 받으려면 <button type="button" className="btn sm" onClick={() => window.Notification.requestPermission().then(setPerm)}>브라우저 알림 켜기</button></p>)}
      <div className="grid c4" style={{ marginBottom: 14 }}><Stat label="기관" value={data.tenants} /><Stat label="활성 사용자" value={num(data.users)} sub={`7일 접속 ${num(data.active_7d)}`} />
        <Stat label="수강" value={num(data.enrollments)} /><Stat label="강의" value={num(data.courses)} /></div>
      <Card title="기관별 수강 완료율(%)"><BarsChart data={data.per_tenant.map((t) => ({ name: t.name, rate: Math.round((t.completion_rate || 0) * 100) }))} x="name" series={[{ key: "rate", label: "완료율" }]} unit="%" /></Card>
      <Card title="기관별"><DataTable rows={data.per_tenant} rowKey="tenant_id" columns={[{ key: "name", label: "기관" }, { key: "status", label: "상태", render: (t) => <Status value={t.status} /> },
        { key: "users", label: "사용자", num: true }, { key: "active_7d", label: "7일 접속", num: true }, { key: "enrollments", label: "수강", num: true },
        { key: "completion_rate", label: "완료율", num: true, render: (t) => pct(t.completion_rate) }, { key: "storage_bytes", label: "저장", num: true, render: (t) => bytes(t.storage_bytes) },
        { key: "ai_tokens_30d", label: "AI 토큰(30일)", num: true, render: (t) => num(t.ai_tokens_30d) }, { key: "revenue", label: "결제", num: true, render: (t) => won(t.revenue) },
        { key: "contract_end", label: "계약 만료", render: (t) => dt(t.contract_end, false) }]} /></Card>
    </>
  );
}

function Tenants() {
  const list = usePagedList((f) => api.get(`/api/platform/tenants${qs({ ...f, size: 30 })}`), { q: "", status: "" });
  const [form, setForm] = useState(false);
  const [sel, setSel] = useState(null);
  const nav = useNavigate();
  const enter = (t) => { tokens.set(tokens.platform()); localStorage.setItem("lms_tenant", t.slug); nav(`/admin?tenant=${t.slug}`); location.reload(); };
  return (
    <>
      <div className="page-head"><h1>기관</h1><button className="btn primary" onClick={() => setForm(true)}>기관 만들기</button></div>
      <div className="toolbar"><input className="input grow" placeholder="이름·주소" value={list.filters.q} onChange={(e) => list.setFilters({ ...list.filters, q: e.target.value })} aria-label="검색" /></div>
      <DataTable rows={list.data?.items} columns={[{ key: "name", label: "기관" }, { key: "slug", label: "주소", render: (t) => <span className="mono">{t.slug}</span> }, { key: "kind", label: "유형", render: (t) => KIND[t.kind] || t.kind },
        { key: "status", label: "상태", render: (t) => <Status value={t.status} /> },
        { key: "billing_state", label: "연회비", render: (t) => { const [l, tone] = BILLING_STATE[t.billing_state] || ["-", ""]; return t.plan_name ? <span className={`badge ${tone}`} title={t.plan_name}>{l}{t.contract_end ? ` · ${dt(t.contract_end, false)}` : ""}</span> : <span className="small muted">계약</span>; } }, { key: "users", label: "사용자", render: (t) => `${t.users}${t.max_users ? `/${t.max_users}` : ""}` },
        { key: "storage", label: "저장", render: (t) => `${bytes(t.storage_bytes)}${t.storage_quota_mb ? ` / ${t.storage_quota_mb}MB` : ""}` }, { key: "domains", label: "도메인", render: (t) => t.domains.join(", ") || "-" },
        { key: "act", label: "", render: (t) => <span className="row"><button className="btn sm" onClick={() => setSel(t)}>관리</button><button className="btn sm" onClick={() => enter(t)}>기관 화면으로</button></span> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <FormModal title="기관 만들기" wide initial={{ kind: "company", admin_name: "관리자" }} onClose={() => setForm(false)} onSubmit={async (v) => { await api.post("/api/platform/tenants", v); list.reload(); }}
        fields={[{ name: "name", label: "기관명", required: true }, { name: "slug", label: "주소(영문 소문자, 예: company-a)", required: true, hint: "기관을 구분하는 영문 이름. 초대 링크(?tenant=company-a)와 전용 주소(선택)에 쓰이며 나중에 바꾸기 어렵습니다" },
          { name: "kind", label: "유형", type: "select", placeholder: false, options: [["company", "기업"], ["school", "학교"], ["academy", "교육기관"], ["public", "공공기관"], ["instructor", "강사"]] },
          { name: "max_users", label: "사용자 수 한도", type: "number" }, { name: "storage_quota_mb", label: "저장 공간 한도(MB)", type: "number" },
          { name: "contract_start", label: "이용 시작", type: "datetime" }, { name: "contract_end", label: "이용 끝", type: "datetime" },
          { name: "admin_login_id", label: "첫 기관 관리자 아이디", required: true }, { name: "admin_name", label: "관리자 이름" }, { name: "admin_email", label: "관리자 이메일" },
          { name: "admin_password", label: "관리자 비밀번호", type: "password", required: true }]} />}
      {sel && <TenantManage t={sel} onClose={() => { setSel(null); list.reload(); }} />}
    </>
  );
}

function TenantManage({ t, onClose }) {
  const [tab, setTab] = useState("info");
  const contracts = useAsync(() => api.get(`/api/platform/tenants/${t.id}/contracts`), [t.id]);
  const [f, setF] = useState({ name: t.name, status: t.status, max_users: t.max_users, storage_quota_mb: t.storage_quota_mb });
  const [domain, setDomain] = useState("");
  const [cform, setCform] = useState(false);
  const [run] = useAction();
  return (
    <Modal title={t.name} wide onClose={onClose}>
      <Tabs value={tab} onChange={setTab} tabs={[["info", "기본"], ["domains", "도메인"], ["contracts", "계약"]]} />
      {tab === "info" && <>
        <div className="form-grid">
          <label className="field"><span>이름</span><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field"><span>상태</span><select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="active">정상</option><option value="suspended">일시 정지(접속 차단)</option><option value="closed">폐쇄(데이터 보존, 접속 차단)</option></select></label>
          <label className="field"><span>사용자 한도</span><input className="input" type="number" value={f.max_users ?? ""} onChange={(e) => setF({ ...f, max_users: e.target.value ? Number(e.target.value) : null })} /></label>
          <label className="field"><span>저장 한도(MB)</span><input className="input" type="number" value={f.storage_quota_mb ?? ""} onChange={(e) => setF({ ...f, storage_quota_mb: e.target.value ? Number(e.target.value) : null })} /></label>
        </div>
        <p className="small muted">기관 데이터 삭제는 화면에서 하지 않습니다(폐쇄 후 보관 기간이 지나면 운영자가 DB 에서 tenant 단위로 지웁니다 — README '기관 삭제 정책').</p>
        <button className="btn primary" onClick={() => run(async () => { await api.patch(`/api/platform/tenants/${t.id}`, f); onClose(); }, "저장했습니다.")}>저장</button></>}
      {tab === "domains" && <>
        <p>현재: {t.domains.join(", ") || "없음"}</p>
        <form className="row" onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api.post(`/api/platform/tenants/${t.id}/domains`, { domain }); alert(r.dns); onClose(); }); }}>
          <input className="input" style={{ flex: 1 }} placeholder="learn.company.co.kr" value={domain} onChange={(e) => setDomain(e.target.value)} aria-label="도메인" /><button className="btn">추가</button></form>
        {t.domains.map((d) => <div key={d} className="row between">{d}<button className="btn sm" onClick={() => run(async () => { await api.del(`/api/platform/tenants/${t.id}/domains/${d}`); onClose(); })}>삭제</button></div>)}</>}
      {tab === "contracts" && <>
        <button className="btn sm primary" onClick={() => setCform(true)}>계약 등록</button>
        {contracts.loading ? <Loading /> : <DataTable rows={contracts.data.items} columns={[{ key: "title", label: "계약" }, { key: "p", label: "기간", render: (c) => `${dt(c.starts_at, false)} ~ ${dt(c.ends_at, false)}` },
          { key: "seats", label: "인원", num: true }, { key: "amount", label: "금액", num: true, render: (c) => won(c.amount) }, { key: "invoice_status", label: "청구" }]} empty="계약이 없습니다" />}
        {cform && <FormModal title="계약 등록" initial={{ invoice_status: "unbilled", amount: 0 }} onClose={() => setCform(false)} onSubmit={async (v) => { await api.post(`/api/platform/tenants/${t.id}/contracts`, v); contracts.reload(); }}
          fields={[{ name: "title", label: "이름", required: true }, { name: "starts_at", label: "시작", type: "datetime", required: true }, { name: "ends_at", label: "끝", type: "datetime", required: true },
            { name: "seats", label: "사용자 수", type: "number" }, { name: "amount", label: "금액(원)", type: "number" }, { name: "invoice_status", label: "청구 상태", type: "select", placeholder: false, options: [["unbilled", "미청구"], ["billed", "청구"], ["paid", "입금"]] },
            { name: "note", label: "메모", type: "textarea", full: true }]} />}</>}
    </Modal>
  );
}

function Monitor() {
  const { data, loading, reload } = useAsync(() => api.get("/api/platform/monitor"), []);
  const [run] = useAction();
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [reload]);
  if (loading && !data) return <Loading />;
  const m = data;
  return (
    <>
      <div className="page-head"><h1>서버 상태</h1>
        <button className={`btn ${m.maintenance.on ? "primary" : ""}`} onClick={() => run(async () => { await api.put("/api/platform/maintenance", { on: !m.maintenance.on, message: m.maintenance.on ? "" : prompt("점검 안내 문구", "시스템 점검 중입니다.") }); reload(); })}>
          {m.maintenance.on ? "점검 모드 끄기" : "점검 모드 켜기"}</button></div>
      {m.alerts.map((a, i) => <div key={i} className="alert bad" role="alert">! {a}</div>)}
      {m.maintenance.on && <div className="alert warn">점검 모드: 기관 사용자의 요청은 503 으로 막힙니다. ({m.maintenance.message})</div>}
      <div className="grid c4" style={{ marginBottom: 14 }}>
        <Card title="CPU"><Progress value={m.cpu_percent / 100} label="CPU" /><span className="small muted">{m.cpu_count}코어{m.load_avg && ` · load ${m.load_avg.map((x) => x.toFixed(2)).join(" ")}`}</span></Card>
        <Card title="메모리"><Progress value={m.memory.percent / 100} label="메모리" /><span className="small muted">{bytes(m.memory.used)} / {bytes(m.memory.total)}</span></Card>
        <Card title="디스크"><Progress value={m.disk.percent / 100} label="디스크" /><span className="small muted">남은 {bytes(m.disk.free)}</span></Card>
        <Card title="데이터베이스">{m.database.ok ? <span className="badge good">✓ 정상 {m.database.latency_ms}ms</span> : <span className="badge bad">× 연결 실패</span>}<div className="small muted">{m.database.dialect} · 연결 {m.database.pool.checked_out ?? "-"}/{m.database.pool.size ?? "-"}</div></Card>
      </div>
      <div className="grid c2">
        <Card title="API(최근 5분 / 1시간)"><dl className="kv"><dt>요청</dt><dd>{m.api.requests} / {m.api_1h.requests}</dd><dt>오류율(5xx)</dt><dd>{pct(m.api.error_rate, 2)} / {pct(m.api_1h.error_rate, 2)}</dd>
          <dt>응답 p50·p95</dt><dd>{m.api.p50_ms}ms · {m.api.p95_ms}ms</dd><dt>가동</dt><dd>{Math.round(m.api.uptime_seconds / 60)}분</dd></dl>
          <DataTable rows={m.api_1h.slowest} rowKey="path" columns={[{ key: "path", label: "느린 경로", render: (r) => <span className="mono small">{r.path}</span> }, { key: "avg_ms", label: "평균 ms", num: true }, { key: "count", label: "건수", num: true }]} /></Card>
        <Card title="영상·작업 큐"><dl className="kv"><dt>원본 영상</dt><dd>{bytes(m.storage.original_bytes)}</dd><dt>변환 영상</dt><dd>{bytes(m.storage.transcoded_bytes)}</dd>
          <dt>업로드 진행</dt><dd>{m.uploads_open}건</dd><dt>변환 중</dt><dd>{m.videos_processing}건</dd><dt>저장소</dt><dd>{m.storage.backend}</dd></dl>
          <DataTable rows={Object.entries(m.queue).map(([k, v]) => ({ id: k, ...v }))} columns={[{ key: "id", label: "작업" }, ...["queued", "running", "done", "failed", "dead"].map((s) => ({ key: s, label: s, num: true, render: (r) => r[s] || 0 }))]} /></Card>
      </div>
      <Card title="스케줄러" className="mt"><DataTable rows={m.scheduler} rowKey="started_at" columns={[{ key: "task", label: "작업" }, { key: "started_at", label: "실행", render: (r) => rel(r.started_at) },
        { key: "ok", label: "결과", render: (r) => (r.ok == null ? "실행 중" : r.ok ? "✓ 성공" : <span className="badge bad">× 실패</span>) }, { key: "detail", label: "내용", render: (r) => <span className="small">{r.detail}</span> }]} /></Card>
    </>
  );
}

function Logs() {
  const list = usePagedList((f) => api.get(`/api/platform/logs${qs({ ...f, size: 50 })}`), { level: "", source: "" });
  return (
    <>
      <h1>로그</h1>
      {list.data && <p className="small muted">최근 24시간: {list.data.last24h.map((x) => `${x.source}/${x.level} ${x.count}`).join(" · ") || "없음"}</p>}
      <div className="toolbar"><select className="input" value={list.filters.level} onChange={(e) => list.setFilters({ ...list.filters, level: e.target.value })} aria-label="수준"><option value="">모든 수준</option><option value="error">오류</option><option value="warning">경고</option><option value="info">정보</option></select>
        <select className="input" value={list.filters.source} onChange={(e) => list.setFilters({ ...list.filters, source: e.target.value })} aria-label="출처"><option value="">모든 출처</option>{["frontend", "player", "job", "ai", "notify", "payment", "auth", "backup", "scheduler"].map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
      <DataTable rows={list.data?.items} columns={[{ key: "created_at", label: "시각", render: (l) => dt(l.created_at) }, { key: "tenant_id", label: "기관" }, { key: "level", label: "수준" }, { key: "source", label: "출처" }, { key: "message", label: "내용" },
        { key: "context", label: "상세", render: (l) => <span className="small mono">{JSON.stringify(l.context).slice(0, 140)}</span> }]} />
      {list.data && <Pager page={list.page} size={50} total={list.data.total} onPage={list.setPage} />}
    </>
  );
}

function Backups() {
  const { data, loading, reload } = useAsync(() => api.get("/api/platform/backups"), []);
  const [run, busy] = useAction();
  return (
    <>
      <div className="page-head"><h1>백업</h1><div className="row">
        <button className="btn" disabled={busy} onClick={() => run(async () => { const r = await api.post("/api/platform/backups/restore-test"); reload(); if (r.status !== "ok") throw new Error(r.error || r.detail); }, "복구 시험 통과")}>복구 시험</button>
        <button className="btn primary" disabled={busy} onClick={() => run(async () => { const r = await api.post("/api/platform/backups"); reload(); if (r.status !== "ok") throw new Error(r.error); }, "백업했습니다.")}>지금 백업</button></div></div>
      {loading ? <Loading /> : <><p className="small muted">자동 백업: 하루 한 번(워커 스케줄러) · 보관 {data.keep}개 · 위치 {data.dir}. 영상·파일은 객체 저장소의 버전 관리·복제로 보호하세요.</p>
        <DataTable rows={data.items} columns={[{ key: "created_at", label: "시각", render: (b) => dt(b.created_at) }, { key: "kind", label: "종류" }, { key: "status", label: "결과", render: (b) => <Status value={b.status === "ok" ? "done" : "failed"} /> },
          { key: "size", label: "크기", num: true, render: (b) => bytes(b.size) }, { key: "detail", label: "내용", render: (b) => <span className="small">{b.detail || b.path}</span> }]} empty="백업 기록이 없습니다" /></>}
    </>
  );
}

function AIUsage() {
  const { data, loading } = useAsync(() => api.get("/api/platform/ai-usage?days=30"), []);
  if (loading) return <Loading />;
  return (
    <>
      <h1>AI 사용량(30일)</h1>
      <Card title="제공자">{Object.entries(data.providers).filter(([k]) => k !== "default").map(([k, v]) => <div key={k} className="row between"><b>{k}</b>{v.configured ? <span className="badge good">✓ {v.model}</span> : <span className="badge warn">연결 대기</span>}</div>)}</Card>
      <Card><DataTable rows={data.rows} rowKey="model" columns={[{ key: "tenant_id", label: "기관" }, { key: "provider", label: "제공자" }, { key: "model", label: "모델" }, { key: "requests", label: "요청", num: true },
        { key: "errors", label: "오류", num: true }, { key: "tok", label: "토큰", num: true, render: (r) => num(r.input_tokens + r.output_tokens) }, { key: "cost_usd", label: "추정 비용", num: true, render: (r) => `$${r.cost_usd}` }]} empty="사용 기록이 없습니다" /></Card>
    </>
  );
}

function AuditAll() {
  const list = usePagedList((f) => api.get(`/api/platform/audit-logs${qs({ ...f, size: 50 })}`));
  return (
    <>
      <h1>감사 기록(전체)</h1>
      <DataTable rows={list.data?.items} columns={[{ key: "created_at", label: "시각", render: (a) => dt(a.created_at) }, { key: "tenant_id", label: "기관" }, { key: "actor_name", label: "누가" },
        { key: "action", label: "행위", render: (a) => <span className="mono">{a.action}</span> }, { key: "summary", label: "내용" }, { key: "ip", label: "IP" }]} />
      {list.data && <Pager page={list.page} size={50} total={list.data.total} onPage={list.setPage} />}
    </>
  );
}


// 서버 연동 설정 상태(환경변수 이름·모델·인프라 포함). 기관 관리자 화면에는 '사용 가능/준비 안 됨'만 나간다.
function Integrations() {
  const { data, loading } = useAsync(() => api.get("/api/platform/integrations"), []);
  return (
    <>
      <div className="page-head"><div><h1>외부 연동</h1><p>서버 환경변수로 켜는 연동입니다. 기관 관리자에게는 이 표 대신 '사용 가능 / 준비 안 됨'만 보입니다.</p></div></div>
      {loading ? <Loading /> : <DataTable rows={data.items} rowKey="name" columns={[{ key: "name", label: "서비스" },
        { key: "status", label: "상태", render: (r) => (r.status === "connected" ? <span className="badge good">✓ 연결됨</span> : <span className="badge warn">! 연결 대기</span>) },
        { key: "tested", label: "시험", render: (r) => (r.tested === false ? <span className="badge warn">적합성 시험 안 함</span> : "") },
        { key: "requires", label: "필요한 것 / 메모", render: (r) => <span className="small">{r.requires || r.note || ""}</span> }]} />}
    </>
  );
}


// 연회비 요금제·부가 기능. 가격을 바꾸면 그다음 주문부터 적용된다(이미 낸 기간은 그대로).
function Plans() {
  const { data, loading, reload } = useAsync(() => api.get("/api/platform/plans"), []);
  const [edit, setEdit] = useState(null);
  const [addon, setAddon] = useState(null);
  if (loading || !data) return <Loading />;
  const planFields = (isNew) => [
    ...(isNew ? [{ name: "key", label: "코드(영문, 예: basic)", required: true }] : []),
    { name: "name", label: "이름", required: true }, { name: "annual_price", label: "연회비(원)", type: "number", required: true },
    { name: "storage_mb", label: "저장공간(MB)", type: "number", required: true, hint: "1GB = 1024MB" }, { name: "max_users", label: "회원 수 한도(비우면 제한 없음)", type: "number" },
    { name: "trial_days", label: "무료 체험(일, 0이면 없음)", type: "number" }, { name: "trial_max_users", label: "체험 중 회원 한도", type: "number" },
    { name: "trial_storage_mb", label: "체험 중 저장공간(MB)", type: "number" }, { name: "sort", label: "정렬", type: "number" },
    { name: "active", label: "가입 화면에 보이기", type: "checkbox" }, { name: "description", label: "설명", type: "textarea", full: true }];
  const addonFields = (isNew) => [
    ...(isNew ? [{ name: "key", label: "코드(영문, 예: storage-50g)", required: true },
      { name: "kind", label: "종류", type: "select", placeholder: false, options: [["storage", "저장공간 묶음"], ["feature", "기능(예: 사이트 꾸미기)"]] },
      { name: "feature", label: "기능 이름(기능일 때, 예: site_builder)" }] : []),
    { name: "name", label: "이름", required: true }, { name: "annual_price", label: "1년 가격(원, 1개)", type: "number", required: true },
    { name: "storage_mb", label: "저장공간(MB, 1개당)", type: "number" }, { name: "max_quantity", label: "최대 수량", type: "number" },
    { name: "sort", label: "정렬", type: "number" }, { name: "active", label: "판매", type: "checkbox" }, { name: "description", label: "설명", type: "textarea", full: true }];
  const save = (url, isNew) => async (v) => {
    const body = { ...v };
    ["id", "tenants", "features", "created_at", "updated_at"].forEach((k) => delete body[k]);
    if (!isNew) ["key", "kind", "feature"].forEach((k) => delete body[k]);
    await (isNew ? api.post(url, body) : api.patch(url, body));
    reload();
  };
  return (
    <>
      <div className="page-head"><div><h1>요금제</h1><p>강사가 /start 에서 직접 가입할 때 쓰는 연회비와 부가 기능입니다. 기간이 끝나면 {data.grace_days}일 유예 뒤 관리 기능과 새 판매가 잠깁니다.</p></div>
        <div className="row"><button className="btn" onClick={() => setAddon({ kind: "storage", active: true, max_quantity: 10, storage_mb: 51200, sort: 0 })}>부가 기능 추가</button>
          <button className="btn primary" onClick={() => setEdit({ active: true, trial_days: 14, sort: 0 })}>요금제 추가</button></div></div>
      <Card title="연회비"><DataTable rows={data.plans} columns={[{ key: "name", label: "이름" }, { key: "key", label: "코드", render: (r) => <span className="mono">{r.key}</span> },
        { key: "annual_price", label: "연회비", num: true, render: (r) => won(r.annual_price) }, { key: "storage_mb", label: "저장공간", num: true, render: (r) => bytes(r.storage_mb * 1048576) },
        { key: "max_users", label: "회원", num: true, render: (r) => r.max_users || "제한 없음" }, { key: "trial_days", label: "체험", render: (r) => (r.trial_days ? `${r.trial_days}일` : "없음") },
        { key: "tenants", label: "쓰는 기관", num: true }, { key: "active", label: "", render: (r) => (r.active ? <span className="badge good">판매</span> : <span className="badge">숨김</span>) },
        { key: "act", label: "", render: (r) => <button className="btn sm" onClick={() => setEdit(r)}>고치기</button> }]} /></Card>
      <Card title="부가 기능" className="mt"><DataTable rows={data.addons} columns={[{ key: "name", label: "이름" }, { key: "kind", label: "종류", render: (r) => (r.kind === "storage" ? "저장공간" : `기능 · ${r.feature}`) },
        { key: "annual_price", label: "1년 가격", num: true, render: (r) => won(r.annual_price) }, { key: "storage_mb", label: "용량", num: true, render: (r) => (r.storage_mb ? bytes(r.storage_mb * 1048576) : "-") },
        { key: "max_quantity", label: "최대", num: true }, { key: "active", label: "", render: (r) => (r.active ? <span className="badge good">판매</span> : <span className="badge">숨김</span>) },
        { key: "act", label: "", render: (r) => <button className="btn sm" onClick={() => setAddon(r)}>고치기</button> }]} empty="부가 기능이 없습니다" /></Card>
      <SaasBankCard />
      {edit && <FormModal title={edit.id ? `요금제 고치기: ${edit.name}` : "요금제 추가"} wide initial={edit} onClose={() => setEdit(null)}
        onSubmit={save(edit.id ? `/api/platform/plans/${edit.id}` : "/api/platform/plans", !edit.id)} fields={planFields(!edit.id)} />}
      {addon && <FormModal title={addon.id ? `부가 기능 고치기: ${addon.name}` : "부가 기능 추가"} wide initial={addon} onClose={() => setAddon(null)}
        onSubmit={save(addon.id ? `/api/platform/addons/${addon.id}` : "/api/platform/addons", !addon.id)} fields={addonFields(!addon.id)} />}
    </>
  );
}

// 강사가 연회비를 무통장입금할 운영자 계좌
function SaasBankCard() {
  const { data, reload } = useAsync(() => api.get("/api/platform/saas-bank"), []);
  const [f, setF] = useState(null);
  const [run, busy] = useAction();
  useEffect(() => { if (data) setF(data); }, [data]);
  if (!f) return null;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return (
    <Card title="무통장입금 계좌(연회비)" className="mt" actions={<button className="btn sm primary" disabled={busy}
      onClick={() => run(async () => { await api.put("/api/platform/saas-bank", { ...f, deposit_days: Number(f.deposit_days) || 7 }); reload(); }, "저장했습니다.")}>저장</button>}>
      <p className="small muted">켜면 강사가 연회비·부가 기능을 이 계좌로 입금 신청할 수 있습니다. 통장에서 입금을 확인한 뒤 '연회비 결제'에서 '입금 확인'을 눌러야 이용 기간이 열립니다.</p>
      <div className="form-grid">
        <label className="check full"><input type="checkbox" checked={!!f.enabled} onChange={set("enabled")} /> 무통장입금 받기</label>
        <label className="field"><span>은행</span><input className="input" value={f.bank_name || ""} onChange={set("bank_name")} placeholder="예: 국민은행" maxLength={40} /></label>
        <label className="field"><span>계좌번호</span><input className="input mono" value={f.account_no || ""} onChange={(e) => setF({ ...f, account_no: e.target.value.replace(/[^0-9-]/g, "") })} placeholder="숫자와 - 만" maxLength={40} /></label>
        <label className="field"><span>예금주</span><input className="input" value={f.holder || ""} onChange={set("holder")} maxLength={60} /></label>
        <label className="field"><span>입금 기한(일)</span><input className="input" type="number" min={1} max={30} value={f.deposit_days ?? 7} onChange={set("deposit_days")} /></label>
      </div>
    </Card>
  );
}

// 연회비 환불: 강사 이용약관의 규정(7일 안 전액 / 그 뒤 남은 기간 금액 − 10%)으로 계산한 금액을 먼저 채운다
function SaasRefund({ o, onClose, onDone }) {
  const [q, setQ] = useState(null);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [run, busy] = useAction();
  useEffect(() => { api.get(`/api/platform/saas-orders/${o.id}/refund-quote`).then((r) => { setQ(r); setAmount(String(r.amount)); }).catch((e) => setQ({ error: e.message })); }, [o.id]);
  const n = Number(amount);
  const bad = !q || q.error || !reason.trim() || !Number.isInteger(n) || n < 0 || n > o.amount;
  return (
    <Modal title="연회비 환불" onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>닫기</button>
        <button className="btn danger" disabled={busy || bad} onClick={() => run(async () => {
          if (!confirm(`${o.tenant_name}에 ${won(n)}을 환불하고, 이 결제로 생긴 이용 기간·부가 기능을 지금 끝냅니다. 되돌릴 수 없습니다. 진행할까요?`)) return;
          await api.post(`/api/platform/saas-orders/${o.id}/refund`, { amount: n, reason: reason.trim() }); onDone();
        }, "환불했습니다.")}>환불하기</button></>}>
      <p><b>{o.tenant_name}</b> · {o.title} · 결제 {won(o.amount)} ({dt(o.paid_at, false)})</p>
      {!q ? <Loading /> : q.error ? <div className="alert bad" role="alert">{q.error}</div> : (
        <div className="alert info"><div>
          규정 금액 <b>{won(q.amount)}</b> — {q.why}
          {q.rule === "prorated" && <div className="small">사용 {q.used_days}일 / 전체 {q.total_days}일 · 남은 기간 금액 {won(q.remaining_amount)} − 위약금 {won(q.fee)}</div>}
        </div></div>)}
      <div className="form-grid">
        <label className="field"><span>환불 금액(원)</span><input className="input" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9]/g, ""))} />
          <span className="hint">0원이면 결제사 취소 없이 기간만 끝냅니다(토스 화면에서 따로 환불한 경우).</span></label>
        <label className="field"><span>사유 *</span><input className="input" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder="예: 강사 요청(결제 후 3일)" /></label>
      </div>
      <p className="small muted">{o.kind === "plan" ? "환불하면 이 결제로 생긴 이용 기간이 지금 끝나고(14일 유예 뒤 잠김), 그 기간의 부가 기능도 함께 끝납니다." : "환불하면 이 부가 기능이 지금 끝납니다. 연회비 기간은 그대로입니다."} 기관 관리자에게 알림이 갑니다.</p>
    </Modal>
  );
}

function SaasOrders() {
  const [sp] = useSearchParams();
  const list = usePagedList((f) => api.get(`/api/platform/saas-orders${qs({ ...f, size: 50 })}`), { status: sp.get("status") || "" });
  const [refund, setRefund] = useState(null);
  const [run, busy] = useAction();
  return (
    <>
      <div className="page-head"><div><h1>연회비 결제</h1><p>기관(강사)이 운영자에게 낸 연회비·부가 기능 결제입니다. 환불은 각 줄의 '환불'에서 합니다(결제사 취소와 기간 정리가 함께 됩니다).</p></div></div>
      {list.data && <p className="small muted">최근 1년 결제 합계(환불 뺀 금액) {won(list.data.paid_365d)}</p>}
      <div className="toolbar"><select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
        <option value="">모든 상태</option><option value="awaiting_deposit">입금 대기</option><option value="paid">결제 완료</option><option value="pending">대기</option><option value="failed">실패</option><option value="refunded">환불</option></select></div>
      <DataTable rows={list.data?.items} columns={[{ key: "created_at", label: "주문일", render: (o) => dt(o.created_at) }, { key: "tenant_name", label: "기관", render: (o) => <>{o.tenant_name} <span className="mono small muted">{o.tenant_slug}</span></> },
        { key: "title", label: "내용" }, { key: "amount", label: "금액", num: true, render: (o) => won(o.amount) },
        { key: "period", label: "기간", render: (o) => (o.period_start ? `${dt(o.period_start, false)} ~ ${dt(o.period_end, false)}` : "-") },
        { key: "provider", label: "결제", render: (o) => (o.provider === "mock" ? "모의" : o.provider === "bank"
          ? <>무통장{o.deposit && <span className="small muted" style={{ display: "block" }}>입금자 {o.deposit.depositor} · 기한 {dt(o.deposit.due_at, false)}</span>}</> : o.method || o.provider) }, { key: "status", label: "상태", render: (o) => <Status value={o.status} /> },
        { key: "note", label: "메모", render: (o) => <span className="small">{o.failure_reason || o.note || ""}</span> },
        { key: "act", label: "", render: (o) => (
          <span className="row">
            {o.status === "paid" && <button className="btn sm" onClick={() => setRefund(o)}>환불</button>}
            {o.provider === "bank" && (o.status === "awaiting_deposit" || (o.status === "canceled" && o.failure_reason === "입금 기한 지남")) &&
              <button className="btn sm primary" disabled={busy} onClick={() => confirm(`${o.tenant_name}의 ${won(o.amount)} 입금(입금자 ${o.deposit?.depositor || "-"})을 통장에서 확인했나요? 확인하면 이용 기간이 바로 열립니다.`)
                && run(async () => { await api.post(`/api/platform/saas-orders/${o.id}/confirm-deposit`); list.reload(); }, "입금을 확인했습니다.")}>입금 확인</button>}
            {o.status === "awaiting_deposit" && <button className="btn sm" disabled={busy} onClick={() => confirm("이 무통장입금 신청을 취소할까요?")
              && run(async () => { await api.post(`/api/platform/saas-orders/${o.id}/cancel`); list.reload(); }, "취소했습니다.")}>취소</button>}
          </span>) }]} empty="결제가 없습니다" />
      {refund && <SaasRefund o={refund} onClose={() => setRefund(null)} onDone={() => { setRefund(null); list.reload?.(); }} />}
      {list.data && <Pager page={list.page} size={50} total={list.data.total} onPage={list.setPage} />}
    </>
  );
}
