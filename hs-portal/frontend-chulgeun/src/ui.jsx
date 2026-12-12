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

// ── 한 주 체크 '이번 달' 칸(교사 화면) — 그 달 금요일 수만큼 4칸·5칸(2026-12-05) ──
export const wxTxt = (x) => (x === "x" ? "미응답" : x === "f" ? "아직 안 옴" : (x[0] === "s" ? "맑음 " : "흐림 ") + x[1] + "점");

export function WxChip({ x, title }) {
  if (x === "f") return <i className="wx wf" title={title}>예정</i>;
  if (x === "x") return <i className="wx wm" title={title}>미응답</i>;
  const cls = x[0] === "s" ? "ws" : x[1] >= 4 ? "wbad" : "wc";
  return <i className={"wx " + cls} title={title}>{x[0] === "s" ? "☀" : "☁"} {x[1]}</i>;
}

/** weeks: 칸마다 그 주 금요일("12/4") — 있으면 칸에 마우스를 올렸을 때·화면 읽기 프로그램에 날짜를 알려 준다. */
export function Dots({ hist, weeks }) {
  const label = hist.map((x, i) => (weeks?.[i] ? weeks[i] + " " : "") + wxTxt(x)).join(", ");
  return (
    <span className="dots" role="img" aria-label={"이번 달 체크: " + label}>
      {hist.map((x, i) => <WxChip key={i} x={x} title={weeks?.[i] ? `${weeks[i]} 금요일 · ${wxTxt(x)}` : undefined} />)}
    </span>
  );
}

export function Legend({ month, weeks }) {
  return (
    <div className="legend">
      <span><WxChip x={["s", 4]} /> 맑음 · 좋음 점수 (5가 가장 좋음)</span>
      <span><WxChip x={["c", 2]} /> 흐림 · 나쁨 점수 (5가 가장 나쁨)</span>
      <span><WxChip x={["c", 4]} /> 흐림 4점 이상</span>
      <span><WxChip x="f" /> 아직 오지 않은 주</span>
      <span>{month ? `${month} 금요일 ${weeks?.length || ""}번` : "이번 달 금요일"}{weeks?.length ? ` (${weeks.join(" · ")})` : ""}, 왼쪽부터 차례로</span>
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
