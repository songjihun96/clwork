// 출근해 백엔드(chulgeun-backend)만 부른다. 계정 확인(우동직·강사잇다)은 백엔드가 한다.
const TOKEN_KEY = "chulgeun_token";

function store() {
  try { return window.localStorage; } catch { return null; }
}
export const getToken = () => store()?.getItem(TOKEN_KEY) || "";
export const setToken = (t) => store()?.setItem(TOKEN_KEY, t);
export const clearToken = () => store()?.removeItem(TOKEN_KEY);

/** 노동법 '내가 물어본 질문'은 서버에 남지 않아 이 기기에만 둔다(Labor.jsx). 로그아웃 때 지운다. */
export const LABOR_KEY_PREFIX = "chulgeun_labor_";
export function clearLaborHistory() {
  const s = store();
  if (!s) return;
  try {
    const keys = [];
    for (let i = 0; i < s.length; i++) { const k = s.key(i); if (k && k.startsWith(LABOR_KEY_PREFIX)) keys.push(k); }
    keys.forEach((k) => s.removeItem(k));
  } catch { /* 막힌 저장소면 그냥 둠 */ }
}

export const LINKS = {
  udj: "https://udjschool.ggm.kr/",
  udjSignup: "https://udjschool.ggm.kr/signup",
  udjFind: "https://udjschool.ggm.kr/find-account",
  gangsa: "https://gangsaitda.ggm.kr/",
};

/** 2·3차 기능 스위치(GET /api/me 의 features). 값이 없으면 꺼진 것으로 본다(메뉴 숨김). */
export const FEATURE_KEYS = ["plan", "labor", "videos", "quote_manage", "resume"];
export const featureOn = (me, key) => !!me?.features?.[key];

/** 이 기기 시각 기준 YYYY-MM-DD */
export function ymd(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

async function raw(path, { method = "GET", body, params, timeoutMs } = {}) {
  const url = new URL("/api" + path, window.location.origin);
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  }
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  // AI 처럼 오래 걸리는 요청은 화면 쪽에서도 끊는다(서버 110초 + 여유, API 약속 2026-12-06).
  const ctrl = timeoutMs ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    res = await fetch(url, { method, headers, body: payload, signal: ctrl?.signal });
  } catch (x) {
    if (x?.name === "AbortError") {
      const err = new Error("시간이 오래 걸려 멈췄어요. 잠시 뒤에 다시 해 주세요.");
      err.status = 0;
      err.code = "timeout";
      throw err;
    }
    throw new Error("서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.");
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    // 오류 본문: {detail: "문장", code?} 가 기본. {detail: {code, message}} 모양도 받아 준다.
    const dObj = data?.detail && typeof data.detail === "object" && !Array.isArray(data.detail) ? data.detail : null;
    const detail = typeof data?.detail === "string" ? data.detail
      : typeof dObj?.message === "string" ? dObj.message
      : Array.isArray(data?.detail) ? "입력한 값을 다시 확인해 주세요." : `요청에 실패했어요 (${res.status})`;
    if (res.status === 401 && token) onUnauthorized();
    const err = new Error(detail);
    err.status = res.status;
    // 본문 code(ai_limit·not_shared·stale 등)를 먼저, 없으면 X-Error-Code 머리글
    // (자기소개서 API 의 auth_expired·not_student·school_required·school_closed·ai_consent_required 등).
    err.code = data?.code || dObj?.code || res.headers.get("X-Error-Code") || "";
    err.data = dObj ? { ...dObj, ...data, code: err.code } : data;   // 오류 본문 전체(예: AI 한도 초과 때 ai_quota) — 화면은 detail 을 그대로 보인다
    throw err;
  }
  return res;
}

export async function request(path, opts) {
  const res = await raw(path, opts);
  try { return await res.json(); } catch { return null; }
}

/** 파일 내려받기(Word·CSV). 토큰을 붙여야 해서 a 링크 대신 fetch 로 받는다. */
export async function download(path, params, fallbackName) {
  const res = await raw(path, { params });
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  // filename*(UTF-8 한글 이름)를 먼저, 없으면 filename(ASCII 대체 이름)
  let name = "";
  const star = cd.match(/filename\*\s*=\s*UTF-8''([^;]+)/i);
  if (star) { try { name = decodeURIComponent(star[1].trim().replace(/^"|"$/g, "")); } catch { name = ""; } }
  if (!name) { const m = cd.match(/filename\s*=\s*"([^"]+)"/i) || cd.match(/filename\s*=\s*([^;]+)/i); name = m ? m[1].trim() : ""; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name || fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

export const api = {
  get: (p, params) => request(p, { params }),
  post: (p, body) => request(p, { method: "POST", body: body ?? {} }),
  put: (p, body) => request(p, { method: "PUT", body }),
  patch: (p, body) => request(p, { method: "PATCH", body }),
  del: (p, params) => request(p, { method: "DELETE", params }),
  /** AI 를 부르는 요청(자기소개서·면접 질문·이력관리 초안). 화면 쪽 시간 제한 115초. */
  ai: (p, body) => request(p, { method: "POST", body: body ?? {}, timeoutMs: 115000 }),
};
