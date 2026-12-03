// UDS AI Guardian 브라우저 SDK (의존성 없음, ES 모듈)
//
// - 키·인증정보가 없다. 같은 출처의 서비스 서버 창구(/api/_guardian/client-errors)로만 보내고,
//   그 서버의 Python SDK 가 서비스 인증으로 중앙 서버에 넘긴다.
// - 보내기 전에 가린다(서버와 같은 규칙: sdk/privacy_vectors.json). 입력값·쿠키·localStorage 값은 모으지 않는다.
// - 이 SDK 의 어떤 오류도 화면 동작에 영향을 주지 않는다(전부 try/catch, 절대 다시 던지지 않음).
// - 과도한 전송 금지: 같은 오류는 합치고(count), 분당·페이지당 상한, 실패하면 localStorage 에 20건까지 두었다가 다음에.

const VERSION = "0.3.0";
const KEYS = "password|passwd|pwd|pw|passcode|token|access_token|refresh_token|id_token|secret|client_secret|" +
  "api[_-]?key|apikey|x-api-key|authorization|auth|session(?:id|_id)?|sid|cookie|set-cookie|csrf|" +
  "xsrf|otp|pin|cvc|cvv|card(?:_?number)?|account(?:_?number)?|rrn|jumin|ssn|phone|mobile|tel|email|" +
  "name|이름|성명|전화|휴대폰|연락처|주민번호|비밀번호|이메일|계좌";
// JS 의 \b 는 한글을 단어 글자로 보지 않으므로 앞뒤 경계를 직접 쓴다
const RULES = [
  [/eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}/g, "[토큰]"],
  [/\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}/gi, "$1 [가림]"],
  [/([a-z][a-z0-9+.-]*:\/\/[^:/\s@]+:)[^@\s]+@/gi, "$1[가림]@"],
  [new RegExp(`(["']?(?<![A-Za-z0-9_가-힣])(?:${KEYS})(?![A-Za-z0-9_가-힣])["']?\\s*[:=]\\s*)("[^"]*"|'[^']*'|[^\\s&,;)}\\]]+)`, "gi"), "$1[가림]"],
  [/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, "[이메일]"],
  [/(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)/g, "[주민번호]"],
  [/(?<![\d-])01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?![\d-])/g, "[전화번호]"],
  [/(?<![\d-])0(?:2|[3-6][1-5]|70)[-.\s)]\d{3,4}[-.\s]\d{4}(?![\d-])/g, "[전화번호]"],
  [/(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)/g, "CARD"],
  [/(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])/g, "IP"],
  [/(https?:\/\/[^\s?#"']+)\?[^\s#"']*/g, "$1?[쿼리 가림]"],
  [/\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b/g, "[토큰]"],
];

function luhn(d) {
  let sum = 0, alt = false;
  for (let i = d.length - 1; i >= 0; i--) {
    let n = d.charCodeAt(i) - 48;
    if (alt) { n *= 2; if (n > 9) n -= 9; }
    sum += n; alt = !alt;
  }
  return sum % 10 === 0;
}

export function scrub(text, limit) {
  if (text === undefined || text === null) return "";
  let t = String(text).slice(0, 100000);
  for (const [rx, rep] of RULES) {
    if (rep === "CARD") t = t.replace(rx, (m) => (luhn(m.replace(/\D/g, "")) ? "[카드번호]" : m));
    else if (rep === "IP") t = t.replace(rx, (m) => (m === "127.0.0.1" || m === "0.0.0.0" ? m : "[IP]"));
    else t = t.replace(rx, rep);
  }
  return limit ? t.slice(0, limit) : t;
}

const PATH_ID = [
  [/\/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=\/|$)/g, "/{uuid}"],
  [/\/\d+(?=\/|$)/g, "/{id}"],
  [/\/[0-9a-fA-F]{16,}(?=\/|$)/g, "/{hex}"],
  [/\/[A-Za-z0-9_-]{24,}(?=\/|$)/g, "/{token}"],
];

export function normalizePath(path) {
  if (!path) return "";
  let p = String(path).split("?")[0].split("#")[0];
  const i = p.indexOf("://");
  if (i >= 0) { const rest = p.slice(i + 3); const j = rest.indexOf("/"); p = j >= 0 ? rest.slice(j) : "/"; }
  for (const [rx, rep] of PATH_ID) p = p.replace(rx, rep);
  return scrub(p).slice(0, 300);
}

const state = {
  on: false, endpoint: "/api/_guardian/client-errors", release: "", queue: new Map(), sentThisPage: 0,
  minute: 0, inMinute: 0, maxPerMinute: 10, maxPerPage: 50, flushMs: 3000, timer: null, root: null,
};
const STORE = "guardian_pending";

function key(e) {
  return [e.kind, e.error_type, (e.message || "").slice(0, 200), e.location, e.request_method, e.request_path,
    e.http_status, e.page].join("|");
}

export function capture(kind, fields = {}) {
  try {
    if (!state.on) return;
    const now = Date.now(), m = Math.floor(now / 60000);
    if (state.minute !== m) { state.minute = m; state.inMinute = 0; }
    const e = {
      kind, error_type: scrub(fields.error_type || "", 120), message: scrub(fields.message || "", 2000),
      stacktrace: scrub(fields.stacktrace || "", 8000), location: scrub(fields.location || "", 300),
      page: normalizePath(fields.page || (typeof location !== "undefined" ? location.pathname : "")),
      release: state.release,
    };
    if (fields.request_method) e.request_method = String(fields.request_method).toUpperCase().slice(0, 10);
    if (fields.request_path) e.request_path = normalizePath(fields.request_path);
    if (Number.isInteger(fields.http_status)) e.http_status = fields.http_status;
    if (Number.isFinite(fields.processing_ms)) e.processing_ms = Math.max(0, Math.round(fields.processing_ms));
    for (const k of ["boundary", "component", "resource"]) if (fields[k]) e[k] = scrub(String(fields[k]), 200);
    const k = key(e);
    const have = state.queue.get(k);
    if (have) { have.count = Math.min(100, (have.count || 1) + 1); return; }
    if (state.inMinute >= state.maxPerMinute || state.sentThisPage >= state.maxPerPage) return;
    state.inMinute++; state.sentThisPage++;
    e.count = 1;
    state.queue.set(k, e);
    if (!state.timer) state.timer = setTimeout(flush, state.flushMs);
  } catch { /* 화면에 영향 주지 않음 */ }
}

function loadPending() {
  try { const v = JSON.parse(localStorage.getItem(STORE) || "[]"); localStorage.removeItem(STORE); return Array.isArray(v) ? v : []; } catch { return []; }
}

function savePending(events) {
  try {
    const old = JSON.parse(localStorage.getItem(STORE) || "[]");
    const all = (Array.isArray(old) ? old : []).concat(events).slice(-20);
    const s = JSON.stringify(all);
    if (s.length < 30000) localStorage.setItem(STORE, s);
  } catch { /* 저장 못 해도 그만 */ }
}

export async function flush(useBeacon = false) {
  try {
    if (state.timer) { clearTimeout(state.timer); state.timer = null; }
    const events = [...state.queue.values()].concat(loadPending()).slice(0, 10);
    state.queue.clear();
    if (!events.length) return true;
    const body = JSON.stringify({ sdk: `guardian-browser/${VERSION}`, events });
    if (useBeacon && navigator.sendBeacon) {
      const ok = navigator.sendBeacon(state.endpoint, new Blob([body], { type: "application/json" }));
      if (!ok) savePending(events);
      return ok;
    }
    const res = await fetch(state.endpoint, { method: "POST", body, keepalive: true, credentials: "omit",
      headers: { "Content-Type": "application/json" } });
    if (res.status === 429 || res.status >= 500) { savePending(events); return false; }
    return true;
  } catch {
    return false; // 연결 실패: 화면은 그대로. (keepalive fetch 실패는 다음 페이지에서 다시 보내지 않음 — 중복보다 손실을 택함)
  }
}

export function reportApiFailure({ method, path, status, ms, message } = {}) {
  capture("api_failure", { error_type: "ApiError", request_method: method || "GET", request_path: path,
    http_status: Number.isInteger(status) ? status : 0, processing_ms: ms, message: message || "" });
}

function onError(ev) {
  try {
    const t = ev.target;
    if (t && t !== window && (t.tagName === "SCRIPT" || t.tagName === "LINK")) {
      const src = t.src || t.href || "";
      capture("page_load_failure", { error_type: "ResourceLoadError", message: `${t.tagName} 불러오기 실패`,
        resource: normalizePath(src) });
      return;
    }
    if (t && t !== window && t.tagName) return; // 이미지 등은 무시
    const err = ev.error;
    capture("js_error", { error_type: (err && err.name) || "Error", message: (err && err.message) || ev.message || "",
      stacktrace: (err && err.stack) || "", location: `${normalizePath(ev.filename || "")}:${ev.lineno || 0}` });
  } catch { /* 무시 */ }
}

function onRejection(ev) {
  try {
    const r = ev.reason;
    capture("unhandled_rejection", { error_type: (r && r.name) || "UnhandledRejection",
      message: (r && r.message) || (typeof r === "string" ? r : ""), stacktrace: (r && r.stack) || "" });
  } catch { /* 무시 */ }
}

export function init(opts = {}) {
  try {
    if (state.on || opts.enabled === false || typeof window === "undefined") return;
    Object.assign(state, {
      on: true, endpoint: opts.endpoint || state.endpoint, release: String(opts.release || "").slice(0, 64),
      maxPerMinute: opts.maxPerMinute || state.maxPerMinute, maxPerPage: opts.maxPerPage || state.maxPerPage,
      flushMs: opts.flushMs || state.flushMs,
    });
    window.addEventListener("error", onError, true);
    window.addEventListener("unhandledrejection", onRejection);
    window.addEventListener("pagehide", () => { flush(true); });
    const rootId = opts.rootId || "root";
    const check = () => {
      try {
        const el = document.getElementById(rootId);
        if (el && el.childElementCount === 0) capture("render_blank", { error_type: "BlankScreen",
          message: "화면이 비어 있음(로딩 뒤 8초)" });
      } catch { /* 무시 */ }
    };
    if (document.readyState === "complete") setTimeout(check, 8000);
    else window.addEventListener("load", () => setTimeout(check, 8000), { once: true });
    if (localStorage.getItem(STORE)) setTimeout(flush, 2000);
  } catch { /* 무시 */ }
}

// React ErrorBoundary. React 를 받아서 만든다(이 SDK 가 React 에 묶이지 않게).
// fallback 을 주지 않으면 null 을 그린다 = 지금처럼(경계가 없을 때 React 가 화면을 비우는 것과 같음).
export function createErrorBoundary(React) {
  return class GuardianErrorBoundary extends React.Component {
    constructor(props) { super(props); this.state = { failed: false }; }
    static getDerivedStateFromError() { return { failed: true }; }
    componentDidCatch(error, info) {
      capture("render_error", { error_type: (error && error.name) || "Error", message: (error && error.message) || "",
        stacktrace: `${(error && error.stack) || ""}\n--- component stack ---${(info && info.componentStack) || ""}`,
        boundary: this.props.boundary || "root", component: this.props.name || "" });
      flush();
    }
    render() {
      if (this.state.failed) return this.props.fallback === undefined ? null : this.props.fallback;
      return this.props.children;
    }
  };
}

export const _test = { state, loadPending, savePending };
