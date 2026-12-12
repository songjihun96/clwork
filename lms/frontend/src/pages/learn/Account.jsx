import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, DataTable, Empty, Loading, Page, Pager, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, qs } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, rel } from "../../lib/format";

export function Notifications() {
  const nav = useNavigate();
  const list = usePagedList((f) => api.get(`/api/notifications${qs({ ...f, size: 30 })}`), { unread: false });
  const [run] = useAction();
  const open = (n) => run(async () => { await api.post("/api/notifications/read", { ids: [n.id] }); if (n.link) nav(n.link); else list.reload(); });
  return (
    <Page title="알림" actions={<button className="btn sm" onClick={() => run(async () => { await api.post("/api/notifications/read", { all: true }); list.reload(); }, "모두 읽음 처리했습니다.")}>모두 읽음</button>}>
      <label className="check" style={{ marginBottom: 10 }}><input type="checkbox" checked={list.filters.unread} onChange={(e) => list.setFilters({ unread: e.target.checked })} />안 읽은 알림만</label>
      {list.loading ? <Loading /> : list.data.items.length ? (
        <div className="stack">{list.data.items.map((n) => (
          <button key={n.id} className="card" style={{ textAlign: "left", cursor: "pointer", font: "inherit", color: "inherit", borderLeft: n.read_at ? undefined : "3px solid var(--brand)" }} onClick={() => open(n)}>
            <div className="row between"><b>{!n.read_at && <span className="sr-only">안 읽음 </span>}{n.title}</b><span className="muted small">{rel(n.created_at)}</span></div>
            <div className="muted">{n.body}</div>
          </button>))}</div>) : <Empty title="알림이 없습니다" />}
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
    </Page>
  );
}

export function Account() {
  const [tab, setTab] = useState("profile");
  return (
    <Page title="내 계정">
      <Tabs value={tab} onChange={setTab} tabs={[["profile", "정보"], ["password", "비밀번호"], ["sessions", "로그인 기기"], ["notify", "알림 설정"], ["privacy", "개인정보"]]} />
      {tab === "profile" && <Profile />}
      {tab === "password" && <Password />}
      {tab === "sessions" && <Sessions />}
      {tab === "notify" && <NotifyPrefs />}
      {tab === "privacy" && <Privacy />}
    </Page>
  );
}

function Profile() {
  const { user, refresh } = useAuth();
  const [f, setF] = useState({ name: user.name, email: user.email || "", phone: user.phone || "" });
  const [theme, setTheme] = useState(() => localStorage.getItem("lms_theme") || "auto");
  const [run, busy] = useAction();
  const applyTheme = (t) => {
    setTheme(t);
    localStorage.setItem("lms_theme", t);
    if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  };
  return (
    <div className="grid c2">
      <Card title="기본 정보">
        <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api.patch("/api/auth/me", { ...f, email: f.email || null, phone: f.phone || null }); await refresh(); }, "저장했습니다."); }}>
          <dl className="kv" style={{ marginBottom: 12 }}><dt>아이디</dt><dd>{user.login_id}</dd><dt>소속</dt><dd>{user.department || "-"}</dd><dt>가입</dt><dd>{dt(user.created_at, false)}</dd></dl>
          {["name", "email", "phone"].map((k) => <label key={k} className="field"><span>{{ name: "이름", email: "이메일", phone: "휴대폰" }[k]}</span>
            <input className="input" type={k === "email" ? "email" : "text"} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>)}
          <button className="btn primary" disabled={busy}>저장</button>
        </form>
      </Card>
      <Card title="화면">
        <div className="row">{[["auto", "기기 설정 따름"], ["light", "밝게"], ["dark", "어둡게"]].map(([k, l]) =>
          <button key={k} className={`btn sm ${theme === k ? "primary" : ""}`} aria-pressed={theme === k} onClick={() => applyTheme(k)}>{l}</button>)}</div>
        <p className="small muted" style={{ marginTop: 8 }}>글자 크기는 브라우저 확대(Ctrl + +)로 키울 수 있습니다. 모든 기능은 키보드(Tab·Enter)로 쓸 수 있습니다.</p>
      </Card>
    </div>
  );
}

function Password() {
  const [f, setF] = useState({ current: "", new: "", again: "" });
  const [run, busy] = useAction();
  const [msg, setMsg] = useState(null);
  return (
    <Card title="비밀번호 변경">
      <form style={{ maxWidth: 380 }} onSubmit={(e) => {
        e.preventDefault();
        if (f.new !== f.again) return setMsg("새 비밀번호 두 개가 다릅니다.");
        setMsg(null);
        run(async () => { await api.post("/api/auth/password", { current: f.current, new: f.new }); setF({ current: "", new: "", again: "" }); }, "바꿨습니다. 다른 기기의 로그인은 끊겼습니다.");
      }}>
        {msg && <div className="alert bad">{msg}</div>}
        {[["current", "현재 비밀번호"], ["new", "새 비밀번호"], ["again", "새 비밀번호 확인"]].map(([k, l]) =>
          <label key={k} className="field"><span>{l}</span><input className="input" type="password" autoComplete={k === "current" ? "current-password" : "new-password"}
            value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} required minLength={k === "current" ? 1 : 8} /></label>)}
        <button className="btn primary" disabled={busy}>변경</button>
      </form>
    </Card>
  );
}

function Sessions() {
  const s = useAsync(() => api.get("/api/auth/sessions"), []);
  const d = useAsync(() => api.get("/api/auth/devices"), []);
  const [run] = useAction();
  return (
    <div className="stack">
      <Card title="로그인 중인 기기">
        {s.loading ? <Loading /> : <DataTable rows={s.data.items} columns={[{ key: "ua", label: "기기", render: (r) => <span className="small">{r.current && <span className="badge brand">이 기기</span>} {(r.user_agent || "").slice(0, 70)}</span> },
          { key: "ip", label: "IP" }, { key: "last_seen_at", label: "최근", render: (r) => rel(r.last_seen_at) },
          { key: "act", label: "", render: (r) => !r.current && <button className="btn sm" onClick={() => run(async () => { await api.del(`/api/auth/sessions/${r.id}`); s.reload(); }, "로그아웃시켰습니다.")}>로그아웃</button> }]} />}
      </Card>
      <Card title="등록된 기기">{d.loading ? <Loading /> : <DataTable rows={d.data.items} columns={[{ key: "label", label: "기기", render: (r) => <span className="small">{(r.label || "").slice(0, 80)}</span> },
        { key: "last_seen_at", label: "최근 사용", render: (r) => dt(r.last_seen_at) }, { key: "blocked", label: "상태", render: (r) => (r.blocked ? <span className="badge bad">차단</span> : "정상") }]} />}
        <p className="small muted">기관이 기기 수를 제한하면 새 기기에서 로그인할 수 없습니다. 기기 해제는 관리자에게 요청하세요.</p></Card>
    </div>
  );
}

function NotifyPrefs() {
  const { data, loading, reload } = useAsync(() => api.get("/api/notifications/preferences"), []);
  const [run] = useAction();
  if (loading) return <Loading />;
  const set = (k, v) => run(async () => { await api.put("/api/notifications/preferences", { [k]: v }); reload(); }, "저장했습니다.");
  return (
    <Card title="알림 받기">
      <p className="small muted">웹 알림함은 서비스 안내라 끌 수 없습니다. 아래 채널은 수신 거부할 수 있습니다.</p>
      {[["email", "이메일"], ["sms", "문자"], ["kakao", "카카오 알림톡"], ["push", "앱 푸시"]].map(([k, l]) =>
        <label key={k} className="check" style={{ display: "flex", margin: "8px 0" }}><input type="checkbox" checked={data[k]} onChange={(e) => set(k, e.target.checked)} />{l}</label>)}
      <PushButton />
    </Card>
  );
}

function PushButton() {
  const { tenant } = useAuth();
  const [msg, setMsg] = useState(null);
  const sub = async () => {
    try {
      if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw new Error("이 브라우저는 푸시 알림을 지원하지 않습니다.");
      const perm = await Notification.requestPermission();
      if (perm !== "granted") throw new Error("알림 권한이 허용되지 않았습니다.");
      const reg = await navigator.serviceWorker.ready;
      const key = tenant?.vapid_public_key;
      if (!key) throw new Error("서버에 푸시 키가 설정되지 않아(연결 대기) 아직 받을 수 없습니다.");
      const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
      const j = s.toJSON();
      await api.post("/api/notifications/push-subscriptions", { endpoint: j.endpoint, keys: j.keys });
      setMsg("이 기기에서 푸시 알림을 받습니다.");
    } catch (e) {
      setMsg(e.message);
    }
  };
  return <div style={{ marginTop: 10 }}><button className="btn sm" onClick={sub}>이 기기에서 푸시 받기</button>{msg && <p className="small muted">{msg}</p>}</div>;
}

function Privacy() {
  const { logout } = useAuth();
  const nav = useNavigate();
  const [run] = useAction();
  const [pw, setPw] = useState("");
  const exportData = () => run(async () => {
    const data = await api.get("/api/auth/privacy/export");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    a.download = "my-data.json";
    a.click();
  });
  return (
    <div className="grid c2">
      <Card title="내 정보 내려받기"><p className="small muted">계정 정보와 학습 기록을 JSON 파일로 받습니다.</p><button className="btn" onClick={exportData}>내려받기</button></Card>
      <Card title="삭제 요청 · 탈퇴">
        <p className="small muted">삭제 요청은 관리자가 확인한 뒤 개인 식별 정보를 지웁니다. 탈퇴하면 바로 로그인할 수 없고, 학습 통계는 기관 정책 기간 동안 익명으로 남습니다.</p>
        <div className="row"><button className="btn" onClick={() => run(() => api.post("/api/auth/privacy/delete-request", {}), "삭제 요청을 접수했습니다.")}>개인정보 삭제 요청</button></div>
        <hr />
        <form className="row" onSubmit={(e) => { e.preventDefault(); if (!confirm("정말 탈퇴할까요? 되돌릴 수 없습니다.")) return; run(async () => { await api.post("/api/auth/withdraw", { password: pw }); await logout(); nav("/login"); }); }}>
          <input className="input" type="password" placeholder="비밀번호 확인" value={pw} onChange={(e) => setPw(e.target.value)} aria-label="비밀번호 확인" required style={{ width: 200 }} />
          <button className="btn danger">탈퇴</button></form>
      </Card>
    </div>
  );
}
