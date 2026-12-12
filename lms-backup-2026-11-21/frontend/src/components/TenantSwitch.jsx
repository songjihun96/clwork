// 여러 기관 계정: '기관 가입하기'(초대 코드·누구나 가입 기관) + 이어진 기관 사이 전환
import { useEffect, useRef, useState } from "react";
import { api, deviceId, setTenantSlug, tokens } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Modal, useAction } from "./ui";

function goTo(r) {
  setTenantSlug(r.tenant.slug);
  tokens.set(r.token);
  try { localStorage.setItem("lms_last_tenant", r.tenant.slug); } catch { /* */ }
  location.href = "/";
}

export function JoinTenantModal({ onClose }) {
  const [mode, setMode] = useState("code");
  const [code, setCode] = useState("");
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [pick, setPick] = useState(null);
  const [run, busy] = useAction();
  const seq = useRef(0);
  useEffect(() => {
    if (mode !== "search" || !q.trim()) { setRes(null); return undefined; }
    const my = ++seq.current;
    const t = setTimeout(() => api.get(`/api/portal/tenants?q=${encodeURIComponent(q.trim())}`)
      .then((r) => { if (my === seq.current) setRes(r); }).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q, mode]);
  const submit = () => run(async () => goTo(await api.post("/api/auth/join-tenant", mode === "code" ? { invitation_code: code.trim() } : { tenant: pick.slug })));
  const ready = mode === "code" ? !!code.trim() : pick && pick.signup_mode === "open";
  return (
    <Modal title="기관 가입하기" onClose={onClose} footer={<><button className="btn" onClick={onClose}>취소</button>
      <button className="btn primary" disabled={!ready || busy} onClick={submit}>{busy ? "가입 중…" : "가입하고 이동"}</button></>}>
      <p className="muted" style={{ marginTop: 0 }}>지금 쓰는 아이디·이름·연락처·비밀번호 그대로 그 기관 계정이 만들어집니다. 다시 입력할 것은 없습니다.
        가입한 뒤에는 위쪽 기관 이름을 눌러 언제든 오갈 수 있습니다(학습 기록은 기관마다 따로 쌓입니다).</p>
      <div className="row" role="tablist" style={{ marginBottom: 10 }}>
        <button className={`btn sm ${mode === "code" ? "primary" : ""}`} role="tab" aria-selected={mode === "code"} onClick={() => setMode("code")}>초대 코드가 있어요</button>
        <button className={`btn sm ${mode === "search" ? "primary" : ""}`} role="tab" aria-selected={mode === "search"} onClick={() => setMode("search")}>기관 찾기</button>
      </div>
      {mode === "code" ? (
        <label className="field"><span>초대 코드(초대 링크 끝의 code= 뒤 글자)</span>
          <input className="input mono" value={code} onChange={(e) => setCode(e.target.value)} autoFocus placeholder="예: MP890yeGvyBDJQ" /></label>
      ) : (
        <>
          <input className="input" type="search" placeholder="기관 이름" value={q} onChange={(e) => { setQ(e.target.value); setPick(null); }} autoFocus aria-label="기관 이름" />
          {res && res.items.length === 0 && <p className="small muted">찾는 기관이 없습니다. 기관에서 초대 코드를 받아 '초대 코드가 있어요'로 가입하세요.</p>}
          {res && res.items.length > 0 && <ul className="portal-list">{res.items.map((t) => (
            <li key={t.slug}><button type="button" className={`portal-item ${pick?.slug === t.slug ? "picked" : ""}`} onClick={() => setPick(t)}>
              <span className="grow">{t.name}</span>
              <span className={`badge ${t.signup_mode === "open" ? "good" : "info"}`}>{t.signup_mode === "open" ? "바로 가입" : t.signup_mode === "invite" ? "초대 코드 필요" : "가입 받지 않음"}</span>
            </button></li>))}</ul>}
          {pick && pick.signup_mode !== "open" && <p className="small muted">{pick.name}은(는) 초대받은 사람만 가입할 수 있습니다. 기관 담당자에게 초대 코드를 받으세요.</p>}
        </>
      )}
    </Modal>
  );
}

// 위쪽 기관 이름 버튼: 이어진 기관으로 바꾸기 · 기관 가입하기
export function TenantSwitcher() {
  const { tenant, user } = useAuth();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(null);
  const [join, setJoin] = useState(false);
  const [err, setErr] = useState(null);
  const box = useRef(null);
  useEffect(() => {
    if (!open || items) return;
    api.get("/api/auth/my-tenants").then((r) => setItems(r.items)).catch(() => setItems([]));
  }, [open, items]);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  if (!user || user.is_platform_admin) return null;
  const switchTo = async (slug) => {
    try { goTo(await api.post("/api/auth/switch-tenant", { tenant: slug, device_id: deviceId() })); } catch (e) { setErr(e.message); }
  };
  return (
    <div className="tenant-switch" ref={box}>
      <button className="btn ghost sm" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} title="기관 바꾸기·가입">
        {tenant?.name} <span aria-hidden="true">▾</span></button>
      {open && (
        <div className="tenant-menu" role="menu">
          <div className="small muted" style={{ padding: "4px 10px" }}>내 기관</div>
          {!items ? <div className="small muted" style={{ padding: "6px 10px" }}>불러오는 중…</div> : items.map((t) => (
            <button key={t.slug} role="menuitem" className={t.current ? "on" : ""} disabled={t.current} onClick={() => switchTo(t.slug)}>
              {t.current ? "✓ " : ""}{t.name}</button>
          ))}
          {err && <div className="small" style={{ color: "var(--bad)", padding: "4px 10px" }}>{err}</div>}
          <hr />
          <button role="menuitem" onClick={() => { setOpen(false); setJoin(true); }}>+ 기관 가입하기</button>
        </div>
      )}
      {join && <JoinTenantModal onClose={() => setJoin(false)} />}
    </div>
  );
}
