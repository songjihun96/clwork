// 시안(01_출근해_웹시안.html)의 작은 조각들을 그대로 옮긴 것.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [msg, setMsg] = useState("");
  const [show, setShow] = useState(false);
  const t = useRef(null);
  const toast = useCallback((text) => {
    setMsg(text);
    setShow(true);
    clearTimeout(t.current);
    t.current = setTimeout(() => setShow(false), 2600);
  }, []);
  return (
    <ToastCtx.Provider value={toast}>
      {children}
      <div className={"toast" + (show ? " show" : "")} role="status" aria-live="polite">{msg}</div>
    </ToastCtx.Provider>
  );
}

export function Head({ title, sub, children }) {
  return (
    <div className="col" style={{ gap: 6 }}>
      <h1>{title}</h1>
      {sub ? <p className="sub">{sub}</p> : null}
      {children}
    </div>
  );
}

/** 불러오기: [data, error, reload, setData] */
export function useLoad(fn, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [n, setN] = useState(0);
  useEffect(() => {
    let alive = true;
    setError("");
    fn().then((d) => alive && setData(d)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n]);
  return [data, error, () => setN((x) => x + 1), setData];
}

export function Loading({ error }) {
  if (error) return <section className="card"><p className="sub" role="alert">{error}</p></section>;
  return <p className="sub">불러오는 중이에요…</p>;
}

// ── 한 주 체크 4주 칸(교사 화면) ─────────────────────────
export const wxTxt = (x) => (x === "x" ? "미응답" : (x[0] === "s" ? "맑음 " : "흐림 ") + x[1] + "점");

export function WxChip({ x }) {
  if (x === "x") return <i className="wx wm">미응답</i>;
  const cls = x[0] === "s" ? "ws" : x[1] >= 4 ? "wbad" : "wc";
  return <i className={"wx " + cls}>{x[0] === "s" ? "☀" : "☁"} {x[1]}</i>;
}

export function Dots({ hist }) {
  return (
    <span className="dots" aria-label={"최근 4주 체크(오래된 순): " + hist.map(wxTxt).join(", ")}>
      {hist.map((x, i) => <WxChip key={i} x={x} />)}
    </span>
  );
}

export function Legend() {
  return (
    <div className="legend">
      <span><WxChip x={["s", 4]} /> 맑음 · 좋음 점수 (5가 가장 좋음)</span>
      <span><WxChip x={["c", 2]} /> 흐림 · 나쁨 점수 (5가 가장 나쁨)</span>
      <span><WxChip x={["c", 4]} /> 흐림 4점 이상</span>
      <span>왼쪽이 4주 전, 오른쪽이 이번 주</span>
    </div>
  );
}

export const ASTATE = ["확인 전", "연락함", "해결"];

export function Badge({ badge }) {
  if (!badge) return null;
  return <span className={"badge " + badge.css}>{badge.name}</span>;
}

// 날짜 글자
const WD = "일월화수목금토";
export function mdDow(iso) {
  if (!iso) return "";
  const d = new Date(iso.length <= 10 ? iso + "T00:00:00" : iso);
  return `${d.getMonth() + 1}/${d.getDate()} (${WD[d.getDay()]})`;
}
export function longDate(iso) {
  const d = new Date(iso + "T00:00:00");
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${WD[d.getDay()]}요일`;
}
export function whenText(iso) {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "+09:00");
  const now = new Date();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff === 0) return "오늘 " + hm;
  if (diff === 1) return "어제";
  return `${d.getMonth() + 1}/${d.getDate()}`;
}
export function shortDate(iso) {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "+09:00");
  return `${d.getMonth() + 1}/${d.getDate()}`;
}
