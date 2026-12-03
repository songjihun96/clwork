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

// 다른 화면 안에 끼워 넣을 때(예: 강의 화면의 '시험·과제' 탭) — 제목·문서 제목 없이 버튼과 내용만
export const EmbedContext = createContext(false);
export function Embedded({ children }) { return <EmbedContext.Provider value={true}>{children}</EmbedContext.Provider>; }

export function Page({ title, desc, actions, children }) {
  const embedded = useContext(EmbedContext);
  useEffect(() => { if (title && !embedded) document.title = title; }, [title, embedded]);
  if (embedded) {
    return (
      <section className="embedded">
        {(title || actions) && <div className="card-head"><h3>{title}</h3>{actions && <div className="row">{actions}</div>}</div>}
        {children}
      </section>
    );
  }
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

// 여러 값 입력: 한 줄에 하나, '+ 추가'로 늘리고 ✕로 지운다(쉼표로 나눠 쓰지 않게).
export function ListEditor({ value, onChange, placeholder, addLabel = "추가", number, disabled, label }) {
  const items = Array.isArray(value) && value.length ? value.map((x) => String(x)) : [""];
  const out = (arr) => {
    const clean = arr.map((x) => x.trim()).filter(Boolean);
    onChange(number ? clean.map(Number).filter((n) => !Number.isNaN(n)) : clean);
  };
  // 빈 줄도 화면에는 남겨 둬야 입력할 수 있으므로 화면용 상태를 따로 둔다
  const [rows, setRows] = useState(items);
  useEffect(() => {
    const now = (Array.isArray(value) ? value : []).map(String);
    if (now.join("|") !== rows.map((x) => x.trim()).filter(Boolean).join("|")) setRows(now.length ? now : [""]);
  }, [value]); // eslint-disable-line
  const update = (next) => { setRows(next.length ? next : [""]); out(next); };
  return (
    <div className="list-editor">
      {rows.map((r, i) => (
        <div key={i} className="list-row">
          <input className="input" value={r} placeholder={placeholder} disabled={disabled} inputMode={number ? "numeric" : undefined}
            aria-label={`${label || "항목"} ${i + 1}`}
            onChange={(e) => update(rows.map((x, j) => (j === i ? e.target.value : x)))}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); update([...rows, ""]); } }} />
          <button type="button" className="btn ghost sm" disabled={disabled || (rows.length === 1 && !r)} aria-label={`${i + 1}번째 지우기`}
            onClick={() => update(rows.filter((_, j) => j !== i))}>✕</button>
        </div>
      ))}
      <button type="button" className="btn sm" disabled={disabled} onClick={() => setRows([...rows, ""])}>+ {addLabel}</button>
    </div>
  );
}

// 정해진 것 중 여러 개 고르기(체크 상자)
function CheckGroup({ value, onChange, options }) {
  const cur = new Set((value || []).map(String));
  return (
    <div className="check-group">
      {options.map((o) => { const [k, l] = Array.isArray(o) ? o : [o, o]; return (
        <label key={k} className="check"><input type="checkbox" checked={cur.has(String(k))}
          onChange={(e) => { const n = new Set(cur); if (e.target.checked) n.add(String(k)); else n.delete(String(k)); onChange(options.map((x) => (Array.isArray(x) ? x[0] : x)).filter((x) => n.has(String(x)))); }} /> {l}</label>); })}
    </div>
  );
}

// 문제의 보기·정답을 한 곳에서: 객관식은 보기마다 줄 + 정답 표시, OX 는 O/X, 단답은 허용 답 목록.
// value 는 문제 전체({ qtype, options, answer })이고, 보기 번호(0부터)로 정답을 저장한다.
export function AnswerEditor({ value, onChange }) {
  const t = value.qtype;
  const opts = value.options?.length ? value.options : ["", ""];
  const ans = (value.answer || []).map(String);
  if (t === "single" || t === "multi") {
    const setOpts = (next, nextAns = ans) => onChange({ options: next, answer: nextAns.filter((a) => Number(a) < next.length) });
    const toggle = (i) => {
      const k = String(i);
      if (t === "single") onChange({ options: opts, answer: [k] });
      else onChange({ options: opts, answer: ans.includes(k) ? ans.filter((a) => a !== k) : [...ans, k].sort() });
    };
    const remove = (i) => {
      const next = opts.filter((_, j) => j !== i);
      const nextAns = ans.filter((a) => Number(a) !== i).map((a) => String(Number(a) > i ? Number(a) - 1 : Number(a)));
      setOpts(next.length ? next : [""], nextAns);
    };
    return (
      <div className="list-editor">
        <span className="hint">{t === "single" ? "정답 하나에 ● 표시" : "정답 모두에 ☑ 표시"}</span>
        {opts.map((o, i) => (
          <div key={i} className={`list-row ${ans.includes(String(i)) ? "correct" : ""}`}>
            <label className="check" title="정답" style={{ flex: "none" }}>
              <input type={t === "single" ? "radio" : "checkbox"} name="answer-pick" checked={ans.includes(String(i))} onChange={() => toggle(i)} aria-label={`${i + 1}번 보기를 정답으로`} />
              <span className="mono small">{i + 1}</span></label>
            <input className="input" value={o} placeholder={`보기 ${i + 1}`} aria-label={`보기 ${i + 1}`}
              onChange={(e) => setOpts(opts.map((x, j) => (j === i ? e.target.value : x)))} />
            <button type="button" className="btn ghost sm" disabled={opts.length <= 2} onClick={() => remove(i)} aria-label={`${i + 1}번 보기 지우기`}>✕</button>
          </div>
        ))}
        <button type="button" className="btn sm" onClick={() => setOpts([...opts, ""])}>+ 보기 추가</button>
      </div>
    );
  }
  if (t === "ox") {
    const cur = ans[0];
    return (
      <div className="row">
        {[["true", "O (맞다)"], ["false", "X (틀리다)"]].map(([k, l]) => (
          <label key={k} className={`btn ${cur === k ? "primary" : ""}`} style={{ cursor: "pointer" }}>
            <input type="radio" name="ox" hidden checked={cur === k} onChange={() => onChange({ answer: [k] })} />{l}</label>
        ))}
      </div>
    );
  }
  if (t === "short") return <ListEditor value={value.answer} onChange={(a) => onChange({ answer: a })} addLabel="허용 답 추가" placeholder="정답으로 인정할 답" label="허용 답" />;
  return null;
}

// 객관식 보기에 빈 줄이 섞여 저장되지 않게(정답 번호도 함께 당긴다)
export function cleanQuestion(v) {
  if (!["single", "multi"].includes(v.qtype)) return { ...v, options: v.options || [], answer: v.answer || [] };
  const map = {};
  const options = [];
  (v.options || []).forEach((o, i) => { if (String(o).trim()) { map[i] = options.length; options.push(String(o).trim()); } });
  const answer = (v.answer || []).filter((a) => map[Number(a)] !== undefined).map((a) => String(map[Number(a)]));
  return { ...v, options, answer };
}

// 필드 정의로 폼을 그린다: [{name, label, type, options, hint, full, required}]
//  type "list": 여러 값(줄마다 하나, + 추가). choices 를 주면 체크 상자로 고른다.
//  type "answer": 문제 보기·정답 편집기(값 전체의 qtype·options·answer 를 다룬다)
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
        else if (f.type === "list") input = f.choices
          ? <CheckGroup value={v} options={f.choices} onChange={(x) => set(f.name, x)} />
          : <ListEditor value={v} placeholder={f.placeholder} number={f.number} addLabel={f.addLabel} label={f.label} disabled={f.disabled} onChange={(x) => set(f.name, x)} />;
        else if (f.type === "answer") return (
          <div key={f.name} className={`field ${f.full ? "full" : ""}`}><span>{f.label}</span>
            <AnswerEditor value={value} onChange={(patch) => onChange({ ...value, ...patch })} /></div>);
        else input = <input {...common} type={f.type || "text"} value={v ?? ""} placeholder={f.placeholder} onChange={(e) => set(f.name, e.target.value)} />;
        if (f.type === "list") return <div key={f.name} className={`field ${f.full ? "full" : ""}`}><span>{f.label}</span>{input}{f.hint && <span className="hint">{f.hint}</span>}</div>;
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
      if (!ex?.keepOpen) setErr(ex);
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
