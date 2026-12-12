// 처음 쓰는 사람을 위한 안내 조각(2026-12 첫 이용자 UX).
// 세 사이트(우리동네 직업계고·기록해·준비해)에 같은 구조로 들어간다. 색·글꼴은 각 사이트 guide.css 가 맞춘다.
// 안내를 봤는지·숨겼는지는 이 브라우저에만 저장한다(localStorage, 사용자별·버전별). 서버·DB 는 쓰지 않는다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

const VER = 1;
const keyOf = (svc, uid, name) => `${svc}_guide_v${VER}_${uid ?? "guest"}_${name}`;

export function readFlag(svc, uid, name) {
  try { return localStorage.getItem(keyOf(svc, uid, name)); } catch { return null; }
}
export function writeFlag(svc, uid, name, value) {
  try {
    if (value == null) localStorage.removeItem(keyOf(svc, uid, name));
    else localStorage.setItem(keyOf(svc, uid, name), String(value));
  } catch { /* 저장이 막힌 브라우저면 다음에 다시 보일 뿐이다 */ }
}

export function useGuideFlag(svc, uid, name) {
  const [value, setValue] = useState(() => readFlag(svc, uid, name));
  useEffect(() => {
    setValue(readFlag(svc, uid, name));
    const sync = () => setValue(readFlag(svc, uid, name));
    window.addEventListener("guide:changed", sync);
    return () => window.removeEventListener("guide:changed", sync);
  }, [svc, uid, name]);
  const set = useCallback((v) => {
    writeFlag(svc, uid, name, v);
    setValue(v == null ? null : String(v));
    window.dispatchEvent(new Event("guide:changed"));
  }, [svc, uid, name]);
  return [value, set];
}

/** 이용 안내 화면의 '처음 안내 다시 보기': 저장한 표시를 지우고 첫 안내를 다시 연다. */
export function replayGuide(svc, uid) {
  ["welcome", "checklist_hidden"].forEach((n) => writeFlag(svc, uid, n, null));
  // 첫 안내가 있는 화면(홈)으로 옮겨 가도 한 번은 꼭 뜨게 표시해 둔다
  writeFlag(svc, uid, "replay", "1");
  window.dispatchEvent(new Event("guide:changed"));
}

// ── 흐름 한 줄(가 → 나 → 다) ──
export function Flow({ items, label = "이용 순서" }) {
  return (
    <ol className="g-flow" aria-label={label}>
      {items.map((it, i) => (
        <li key={it.label}>
          {it.to ? <Link to={it.to}><b>{it.label}</b>{it.note ? <small>{it.note}</small> : null}</Link>
            // 같은 화면 안 구역으로 가는 칸(#아이디) — 기록해 홈 '자기소개서 재료'(첫 이용자 UX 2026-12)
            : it.href ? <a href={it.href}><b>{it.label}</b>{it.note ? <small>{it.note}</small> : null}</a>
              : <span><b>{it.label}</b>{it.note ? <small>{it.note}</small> : null}</span>}
          {i < items.length - 1 ? <span className="g-arrow" aria-hidden="true">→</span> : null}
        </li>
      ))}
    </ol>
  );
}

// ── 첫 로그인 안내(카드 몇 장) ──
export function WelcomeGuide({ steps, onClose }) {
  const [i, setI] = useState(0);
  const head = useRef(null);
  const s = steps[i];
  const last = i === steps.length - 1;
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose("skip");
      if (e.key === "ArrowRight" && !last) setI((x) => x + 1);
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, last]);
  useEffect(() => { head.current?.focus(); }, [i]);
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);
  return (
    <div className="g-veil" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose("skip"); }}>
      <div className="g-sheet" role="dialog" aria-modal="true" aria-labelledby="g-sheet-title">
        <div className="g-sheet-top">
          <span className="g-count">{i + 1} / {steps.length}</span>
          <button type="button" className="g-text-btn" onClick={() => onClose("skip")}>건너뛰기</button>
        </div>
        {s.kicker ? <div className="g-kicker">{s.kicker}</div> : null}
        <h2 id="g-sheet-title" tabIndex={-1} ref={head}>{s.title}</h2>
        {s.body ? <p className="g-body">{s.body}</p> : null}
        {s.flow ? <Flow items={s.flow} /> : null}
        {s.points ? (
          <ul className="g-points">
            {s.points.map((p) => <li key={typeof p === "string" ? p : p.b}>{typeof p === "string" ? p : <><b>{p.b}</b> {p.t}</>}</li>)}
          </ul>
        ) : null}
        {s.note ? <p className="g-note">{s.note}</p> : null}
        <div className="g-dots" aria-hidden="true">
          {steps.map((x, k) => <span key={x.title} className={k === i ? "on" : ""} />)}
        </div>
        <div className="g-sheet-actions">
          {i > 0 ? <button type="button" className="g-btn" onClick={() => setI(i - 1)}>이전</button> : <span />}
          <button type="button" className="g-btn g-primary" onClick={() => (last ? onClose("done") : setI(i + 1))}>
            {last ? (s.cta || "시작하기") : "다음"}
          </button>
        </div>
        <p className="g-foot">이 안내는 언제든 [이용 안내]에서 다시 볼 수 있어요.</p>
      </div>
    </div>
  );
}

/** 첫 안내를 띄우는 자리(홈에 둔다).
 *  enabled 가 참이고(처음 쓰는 사람으로 보일 때) 아직 안 봤으면 한 번 뜬다.
 *  [처음 안내 다시 보기]를 누른 뒤에는 enabled 와 상관없이 한 번 뜬다. */
export function GuideHost({ svc, uid, steps, enabled }) {
  const [seen, setSeen] = useGuideFlag(svc, uid, "welcome");
  const [replay, setReplay] = useGuideFlag(svc, uid, "replay");
  if (uid == null || !steps?.length) return null;
  if (!replay && (seen || !enabled)) return null;
  return <WelcomeGuide steps={steps} onClose={(how) => { setSeen(how); setReplay(null); }} />;
}

// ── 시작하기 목록(이미 있는 데이터로 자동 체크) ──
export function StartChecklist({ svc, uid, title = "처음 시작하기", items, doneText = "모두 마쳤어요!" }) {
  const [hidden, setHidden] = useGuideFlag(svc, uid, "checklist_hidden");
  const n = items.filter((x) => x.done).length;
  const all = n === items.length;
  // 다 마친 사람(반복 이용자)에게는 다시 보이지 않는다
  if (hidden || all) return null;
  const nextIdx = items.findIndex((x) => !x.done);
  return (
    <section className="g-check" aria-label={title}>
      <div className="g-check-head">
        <div>
          <h2>{title}</h2>
          <p>{all ? doneText : `${items.length}단계 중 ${n}단계를 마쳤어요. 아래 순서대로 해 보세요.`}</p>
        </div>
        <button type="button" className="g-text-btn" onClick={() => setHidden("1")}>숨기기</button>
      </div>
      <div className="g-progress" role="progressbar" aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={n}>
        <span style={{ width: `${Math.round((n / items.length) * 100)}%` }} />
      </div>
      <ol className="g-check-list">
        {items.map((x, k) => (
          <li key={x.key} className={x.done ? "done" : k === nextIdx ? "now" : ""}>
            <span className="g-mark" aria-hidden="true">{x.done ? "✓" : k + 1}</span>
            <div className="g-check-text">
              <b>{x.label}{x.done ? <span className="g-sr"> (완료)</span> : k === nextIdx ? <em className="g-now">지금 할 일</em> : null}</b>
              {x.hint ? <small>{x.hint}</small> : null}
            </div>
            {!x.done && x.to ? <Link className="g-go" to={x.to}>{x.cta || "하러 가기"}</Link> : null}
            {!x.done && !x.to && x.onClick ? <button type="button" className="g-go" onClick={x.onClick}>{x.cta || "하러 가기"}</button> : null}
          </li>
        ))}
      </ol>
      <p className="g-check-foot">숨긴 목록은 [이용 안내]에서 다시 켤 수 있어요.</p>
    </section>
  );
}

// ── 화면 도움말 [?] ──
export function PageHelp({ help, label = "이 화면 도움말" }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const out = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", esc); };
  }, [open]);
  if (!help) return null;
  return (
    <span className="g-help" ref={box}>
      <button type="button" className="g-help-btn" aria-expanded={open} aria-label={label} title={label}
        onClick={() => setOpen((o) => !o)}>?</button>
      {open ? (
        <div className="g-help-pop" role="note">
          <b>{help.title || "이 화면에서 하는 일"}</b>
          <ul>{help.lines.map((l) => <li key={l}>{l}</li>)}</ul>
          {help.next ? <Link className="g-help-next" to={help.next.to} onClick={() => setOpen(false)}>{help.next.label} →</Link> : null}
        </div>
      ) : null}
    </span>
  );
}

// ── 빈 화면 안내(왜 비었는지 + 누를 버튼 하나) ──
export function EmptyGuide({ title, desc, action, secondary }) {
  return (
    <div className="g-empty">
      <b>{title}</b>
      {desc ? <p>{desc}</p> : null}
      {action || secondary ? (
        <div className="g-empty-actions">
          {action ? (action.to ? <Link className="g-btn g-primary" to={action.to}>{action.label}</Link>
            : <button type="button" className="g-btn g-primary" onClick={action.onClick}>{action.label}</button>) : null}
          {secondary ? (secondary.to ? <Link className="g-btn" to={secondary.to}>{secondary.label}</Link>
            : <button type="button" className="g-btn" onClick={secondary.onClick}>{secondary.label}</button>) : null}
        </div>
      ) : null}
    </div>
  );
}

// ── 완료 뒤 다음 할 일(사라지지 않는 상자) ──
export function NextStep({ tone = "good", title, desc, actions = [] }) {
  return (
    <div className={`g-next g-next-${tone}`} role="status">
      <div>
        <b>{title}</b>
        {desc ? <p>{desc}</p> : null}
      </div>
      {actions.length ? (
        <div className="g-next-actions">
          {actions.map((a) => (a.to
            ? <Link key={a.label} className={"g-btn" + (a.primary ? " g-primary" : "")} to={a.to}>{a.label}</Link>
            : a.href ? <a key={a.label} className={"g-btn" + (a.primary ? " g-primary" : "")} href={a.href} target="_blank" rel="noopener noreferrer">{a.label}<span className="g-sr">(새 창)</span></a>
              : <button key={a.label} type="button" className={"g-btn" + (a.primary ? " g-primary" : "")} onClick={a.onClick}>{a.label}</button>))}
        </div>
      ) : null}
    </div>
  );
}

// ── 이용 안내 화면의 묶음 ──
export function GuideSection({ title, children, id }) {
  return (
    <section className="g-section" id={id}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function MenuGuide({ rows }) {
  return (
    <dl className="g-menu">
      {rows.map((r) => (
        <div key={r.label}>
          <dt>{r.to ? <Link to={r.to}>{r.label}</Link> : r.label}</dt>
          <dd>{r.desc}</dd>
        </div>
      ))}
    </dl>
  );
}

export function FaqList({ items }) {
  return (
    <div className="g-faq">
      {items.map((q) => (
        <details key={q.q}>
          <summary>{q.q}</summary>
          <p>{q.a}</p>
          {q.to ? <Link to={q.to.to}>{q.to.label} →</Link> : null}
        </details>
      ))}
    </div>
  );
}
