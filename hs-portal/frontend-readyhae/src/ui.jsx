// 여러 화면이 함께 쓰는 작은 조각들
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { download, fmtSize } from "./api";
import { PageHelp } from "./guide/Guide";

// ── 알림(토스트) ──
const ToastCtx = createContext(() => {});
export function ToastProvider({ children }) {
  const [msg, setMsg] = useState("");
  const timer = useRef(null);
  const toast = useCallback((m) => {
    setMsg(m);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setMsg(""), 2600);
  }, []);
  return (
    <ToastCtx.Provider value={toast}>
      {children}
      <div aria-live="polite">{msg ? <div className="toast" role="status">{msg}</div> : null}</div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// ── 데이터 불러오기 ──
export function useLoad(fn, deps) {
  const [state, set] = useState({ data: null, error: "", loading: true });
  const run = useCallback(() => {
    let alive = true;
    set((s) => ({ ...s, loading: true, error: "" }));
    Promise.resolve(fn())
      .then((data) => alive && set({ data, error: "", loading: false }))
      .catch((e) => alive && set({ data: null, error: e.message, loading: false }));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => run(), [run]);
  return { ...state, reload: run, setData: (d) => set((s) => ({ ...s, data: typeof d === "function" ? d(s.data) : d })) };
}

export function Loading({ state, children }) {
  if (state.loading && !state.data) return <div className="empty">불러오는 중이에요…</div>;
  if (state.error && !state.data) return <div className="empty">{state.error}</div>;
  return children(state.data);
}

// ── 머리말·조각 ──
export function PageHead({ title, lead, help, children }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}{help ? <PageHelp help={help} /> : null}</h1>
        {lead ? <p className="lead">{lead}</p> : null}
      </div>
      {children ? <div className="row">{children}</div> : null}
    </div>
  );
}

export function Bar({ p }) {
  return <div className={"bar" + (p >= 100 ? " done" : "")}><i style={{ width: Math.min(100, p) + "%" }} /></div>;
}

export function Stat({ k, v, unit }) {
  return <div className="stat"><div className="k">{k}</div><div className="v">{v}{unit ? <small>{unit}</small> : null}</div></div>;
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

export function Chip({ tone = "", children }) {
  return <span className={"chip " + tone}>{children}</span>;
}

// ── 첨부 파일 ──
export function Attachments({ files }) {
  const toast = useToast();
  if (!files || !files.length) return null;
  return (
    <div className="form" style={{ gap: 8 }}>
      <div className="small muted">첨부 파일 {files.length}개</div>
      {files.map((f) => (
        <div className="row" style={{ justifyContent: "space-between" }} key={f.id}>
          <span className="row" style={{ minWidth: 0 }}>
            <span className="file">{f.name}</span>
            <span className="small muted">{fmtSize(f.size)}</span>
          </span>
          <button className="btn sm" type="button"
            onClick={() => download(`/files/${f.id}`, null, f.name).catch((e) => toast(e.message))}>내려받기</button>
        </div>
      ))}
    </div>
  );
}

export const MAX_FILES = 5;
export const MAX_SIZE = 20 * 1048576;
export const FILE_ACCEPT = ".pdf,.hwp,.hwpx,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.jpg,.jpeg,.png,.zip,.txt";

export function checkFiles(list, already = 0) {
  const files = Array.from(list || []).filter((f) => f && f.name);
  if (files.length + already > MAX_FILES) return `첨부 파일은 ${MAX_FILES}개까지 올릴 수 있어요.`;
  if (files.some((f) => f.size > MAX_SIZE)) return "20MB가 넘는 파일은 올릴 수 없어요.";
  return "";
}

export function FileField({ id, label = "첨부 파일" }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label} <span className="muted small">(선택 · 최대 {MAX_FILES}개, 파일당 20MB까지)</span></label>
      <input type="file" id={id} name="files" multiple accept={FILE_ACCEPT} />
    </div>
  );
}

export function DocButton({ path, params, label, sm }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <button className={"btn" + (sm ? " sm" : "")} type="button" disabled={busy}
      onClick={async () => {
        setBusy(true);
        try { await download(path, params, "준비해.docx"); } catch (e) { toast(e.message); }
        setBusy(false);
      }}>
      {busy ? "만드는 중…" : label}
    </button>
  );
}

export function MajorSelect({ id, majors, value, onChange, withAll, allLabel = "전체 학과", suffix }) {
  return (
    <select id={id} style={{ width: "auto" }} value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      {withAll ? <option value="">{allLabel}</option> : null}
      {majors.map((m) => <option key={m.id} value={m.id}>{m.name}{suffix ? suffix(m) : ""}</option>)}
    </select>
  );
}

// ── 아이콘(선 굵기 1.8 한 벌) — 이모지·특수문자 대신 쓴다. 장식이면 aria-hidden ──
const ICONS = {
  lock: "M6.5 10.5h11c.6 0 1 .4 1 1v8c0 .6-.4 1-1 1h-11c-.6 0-1-.4-1-1v-8c0-.6.4-1 1-1zM8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3",
  external: "M14 4h6v6M20 4l-9 9M18 14v4.5c0 .8-.7 1.5-1.5 1.5h-11c-.8 0-1.5-.7-1.5-1.5v-11C4 6.7 4.7 6 5.5 6H10",
  check: "M5 12.5l4.5 4.5L19 7.5",
};
export function Icon({ name, size = 18, label, className = "" }) {
  return (
    <svg className={"ico " + className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden={label ? undefined : "true"}
      role={label ? "img" : undefined} aria-label={label} focusable="false">
      <path d={ICONS[name]} />
    </svg>
  );
}

export function Drawer({ title, sub, onClose, actions, children }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="drawer-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-label={title}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div><h2>{title}</h2>{sub ? <span className="muted small">{sub}</span> : null}</div>
          <div className="row">{actions}<button className="btn sm" type="button" onClick={onClose}>닫기</button></div>
        </div>
        {children}
      </aside>
    </div>
  );
}

export function Tabs({ items, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {items.map(([k, label]) => (
        <button key={k} type="button" role="tab" aria-selected={value === k} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Seg({ items, value, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {items.map(([k, l]) => (
        <button key={k} type="button" aria-pressed={value === k} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}

// 줄바꿈을 살려 보여 주는 글
export function Text({ children, className = "" }) {
  return <div className={className} style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{children}</div>;
}
