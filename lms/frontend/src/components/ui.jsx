// 공통 화면 부품. 화면마다 따로 디자인하지 않고 여기 것만 쓴다.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { STATUS, toIso, toLocalInput } from "../lib/format";

// ── 데이터 불러오기 ─────────────────────────────────────────
export function useAsync(fn, deps = []) {
  const [state, set] = useState({ data: null, error: null, loading: true });
  const alive = useRef(true);
  const run = useCallback(async () => {
    set((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await fn();
      if (alive.current) set({ data, error: null, loading: false });
      return data;
    } catch (e) {
      if (alive.current) set({ data: null, error: e, loading: false });
      return null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { alive.current = true; run(); return () => { alive.current = false; }; }, [run]);
  return { ...state, reload: run, setData: (d) => set((s) => ({ ...s, data: typeof d === "function" ? d(s.data) : d })) };
}

// ── 알림 토스트 ─────────────────────────────────────────────
const ToastCtx = createContext(() => {});
export function ToastHost({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((msg, kind = "") => {
    const id = Math.random();
    setItems((x) => [...x, { id, msg, kind }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), 3800);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toast-host" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// 버튼 클릭 → 서버 호출 → 성공/실패 알림을 한 번에
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = useCallback(async (fn, okMsg) => {
    setBusy(true);
    try {
      const r = await fn();
      if (okMsg) toast(okMsg);
      return r;
    } catch (e) {
      toast(e.message || "처리하지 못했습니다.", "bad");
      return undefined;
    } finally {
      setBusy(false);
    }
  }, [toast]);
  return [run, busy];
}

// ── 표시 부품 ───────────────────────────────────────────────
const MARK = { good: "✓", warn: "!", bad: "×", info: "•" };
export function Status({ value, label }) {
  const [text, kind] = STATUS[value] || [label || value || "-", ""];
  return <span className={`badge ${kind}`}>{kind && <span aria-hidden="true">{MARK[kind]}</span>}{label || text}</span>;
}
export const Badge = ({ kind = "", children }) => <span className={`badge ${kind}`}>{children}</span>;

export function Progress({ value = 0, label, good }) {
  const v = Math.max(0, Math.min(1, value || 0));
  return (
    <div className="progress-row">
      <div className={`progress ${good || v >= 1 ? "good" : ""}`} role="progressbar" aria-valuenow={Math.round(v * 100)}
           aria-valuemin={0} aria-valuemax={100} aria-label={label || "진행률"}>
        <i style={{ width: `${v * 100}%` }} />
      </div>
      <b>{Math.round(v * 100)}%</b>
    </div>
  );
}

export function Stat({ label, value, sub }) {
  return <div className="card stat"><span className="label">{label}</span><span className="value">{value}</span>{sub && <span className="sub">{sub}</span>}</div>;
}

export const Empty = ({ title = "아직 없습니다", children }) => <div className="empty"><b>{title}</b>{children}</div>;
export const Loading = ({ text = "불러오는 중" }) => <div className="loading"><span className="spinner" aria-hidden="true" />{text}</div>;
export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  return <div className="alert bad" role="alert"><span>{error.message}</span>{onRetry && <button className="btn sm" onClick={onRetry}>다시 시도</button>}</div>;
}

export function Page({ title, desc, actions, children }) {
  useEffect(() => { if (title) document.title = title; }, [title]);
  return (
    <main className="page" id="main">
      {(title || actions) && (
        <div className="page-head">
          <div>{title && <h1>{title}</h1>}{desc && <p>{desc}</p>}</div>
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {children}
    </main>
  );
}

export function Card({ title, actions, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && <div className="card-head">{title && <h3>{title}</h3>}{actions && <div className="row">{actions}</div>}</div>}
      {children}
    </section>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, label]) => (
        <button key={k} role="tab" aria-selected={value === k} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.querySelector("input,select,textarea,button")?.focus();
    const esc = (e) => e.key === "Escape" && onClose?.();
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("keydown", esc); prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={`modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <header><h2>{title}</h2><button className="btn ghost icon-btn" onClick={onClose} aria-label="닫기">✕</button></header>
        <div className="body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </div>
    </div>
  );
}

export function Confirm({ text, onYes, onNo, danger, yes = "확인" }) {
  return (
    <Modal title="확인" onClose={onNo} footer={<><button className="btn" onClick={onNo}>취소</button>
      <button className={`btn ${danger ? "danger" : "primary"}`} onClick={onYes}>{yes}</button></>}>
      <p>{text}</p>
    </Modal>
  );
}

// ── 입력 ────────────────────────────────────────────────────
export function Field({ label, hint, error, children, full }) {
  return <label className={`field ${full ? "full" : ""}`}><span>{label}</span>{children}{hint && <span className="hint">{hint}</span>}{error && <span className="err">{error}</span>}</label>;
}

// 필드 정의로 폼을 그린다: [{name, label, type, options, hint, full, required}]
export function FormFields({ fields, value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  return (
    <div className="form-grid">
      {fields.map((f) => {
        if (f.show && !f.show(value)) return null;
        const v = value[f.name];
        const common = { id: `f-${f.name}`, className: "input", required: f.required, disabled: f.disabled };
        let input;
        if (f.type === "textarea") input = <textarea {...common} rows={f.rows || 4} value={v ?? ""} onChange={(e) => set(f.name, e.target.value)} />;
        else if (f.type === "select") input = (
          <select {...common} value={v ?? ""} onChange={(e) => set(f.name, f.number ? (e.target.value === "" ? null : Number(e.target.value)) : e.target.value)}>
            {f.placeholder !== false && <option value="">{f.placeholder || "선택"}</option>}
            {(f.options || []).map((o) => Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>)}
          </select>);
        else if (f.type === "checkbox") return (
          <label key={f.name} className={`check field ${f.full ? "full" : ""}`} style={{ flexDirection: "row" }}>
            <input type="checkbox" checked={!!v} onChange={(e) => set(f.name, e.target.checked)} />{f.label}
            {f.hint && <span className="hint">({f.hint})</span>}
          </label>);
        else if (f.type === "datetime") input = <input {...common} type="datetime-local" value={toLocalInput(v)} onChange={(e) => set(f.name, toIso(e.target.value))} />;
        else if (f.type === "number") input = <input {...common} type="number" step={f.step || "any"} min={f.min} max={f.max} value={v ?? ""}
                                                    onChange={(e) => set(f.name, e.target.value === "" ? null : Number(e.target.value))} />;
        else if (f.type === "list") input = <input {...common} value={(v || []).join(", ")} placeholder={f.placeholder}
                                                  onChange={(e) => set(f.name, e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} />;
        else input = <input {...common} type={f.type || "text"} value={v ?? ""} placeholder={f.placeholder} onChange={(e) => set(f.name, e.target.value)} />;
        return <Field key={f.name} label={f.label + (f.required ? " *" : "")} hint={f.hint} full={f.full}>{input}</Field>;
      })}
    </div>
  );
}

export function FormModal({ title, fields, initial, onSubmit, onClose, submitLabel = "저장", wide, children }) {
  const [value, setValue] = useState(initial || {});
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e?.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await onSubmit(value);
      onClose();
    } catch (ex) {
      setErr(ex);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose} wide={wide}
           footer={<><button className="btn" onClick={onClose}>취소</button><button className="btn primary" disabled={busy} onClick={submit}>{busy ? "저장 중…" : submitLabel}</button></>}>
      <form onSubmit={submit}>
        {err && <div className="alert bad" role="alert">{err.message}{err.details && Array.isArray(err.details) &&
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{err.details.map((d, i) => <li key={i}>{d.field}: {d.message}</li>)}</ul>}</div>}
        <FormFields fields={fields} value={value} onChange={setValue} />
        {children && children(value, setValue)}
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}

// ── 표 ──────────────────────────────────────────────────────
// columns: [{key, label, render(row), num, sortable}]
export function DataTable({ columns, rows, empty = "표시할 항목이 없습니다", onRowClick, rowKey = "id", caption }) {
  if (!rows) return <Loading />;
  if (!rows.length) return <div className="table-wrap"><Empty title={empty} /></div>;
  return (
    <div className="table-wrap">
      <table className="t responsive">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead><tr>{columns.map((c) => <th key={c.key} className={c.num ? "num" : ""} scope="col">{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r[rowKey] ?? i} onClick={onRowClick ? () => onRowClick(r) : undefined} style={onRowClick ? { cursor: "pointer" } : undefined}
                tabIndex={onRowClick ? 0 : undefined} onKeyDown={onRowClick ? (e) => e.key === "Enter" && onRowClick(r) : undefined}>
              {columns.map((c) => <td key={c.key} data-label={c.label} className={c.num ? "num" : ""}>{c.render ? c.render(r) : (r[c.key] ?? "-")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, size, total, onPage }) {
  const pages = Math.max(1, Math.ceil((total || 0) / (size || 20)));
  return (
    <div className="pager">
      <span className="muted small">총 {total ?? 0}건 · {page}/{pages}쪽</span>
      <div className="row">
        <button className="btn sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>이전</button>
        <button className="btn sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>다음</button>
      </div>
    </div>
  );
}

// 목록 + 검색 + 페이지 상태를 한 번에
export function usePagedList(fetcher, initialFilters = {}, deps = []) {
  const [filters, setFilters] = useState(initialFilters);
  const [page, setPage] = useState(1);
  const res = useAsync(() => fetcher({ ...filters, page }), [JSON.stringify(filters), page, ...deps]);
  return { ...res, filters, setFilters: (f) => { setPage(1); setFilters(f); }, page, setPage };
}
