// 준비해 백엔드(readyhae-backend)만 부른다. 계정은 UDJ 계정이지만 확인은 백엔드가 한다.
const TOKEN_KEY = "readyhae_token";

function store() {
  try { return window.localStorage; } catch { return null; }
}
export const getToken = () => store()?.getItem(TOKEN_KEY) || "";
export const setToken = (t) => store()?.setItem(TOKEN_KEY, t);
export const clearToken = () => store()?.removeItem(TOKEN_KEY);

export const LINKS = {
  diary: "https://diary.ggm.kr/",
  // 기록해 외부활동/학습일지 바로 쓰기. 로그인 전이면 기록해가 로그인 뒤 이 화면으로 돌려보낸다.
  diaryActivity: "https://diary.ggm.kr/journals/new?kind=activity",
  consult: "https://www.itsmystage.com/49",
  udj: "https://udjschool.ggm.kr/",
  qnet: "https://www.q-net.or.kr",
  hifive: "https://www.hifive.go.kr",
};

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

export async function request(path, { method = "GET", body, params, form } = {}) {
  const url = new URL("/api" + path, window.location.origin);
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  }
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(url, { method, headers, body: payload });
  } catch {
    throw new Error("서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.");
  }
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  if (!res.ok) {
    const detail = typeof data?.detail === "string" ? data.detail
      : Array.isArray(data?.detail) ? "입력한 값을 다시 확인해 주세요." : `요청에 실패했어요 (${res.status})`;
    if (res.status === 401 && token) onUnauthorized();
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  get: (p, params) => request(p, { params }),
  post: (p, body) => request(p, { method: "POST", body }),
  put: (p, body) => request(p, { method: "PUT", body }),
  patch: (p, body) => request(p, { method: "PATCH", body }),
  del: (p) => request(p, { method: "DELETE" }),
  form: (p, form, method = "POST") => request(p, { method, form }),
};

// 파일 내려받기(첨부·Word). 서버가 정한 파일 이름을 쓴다.
export async function download(path, params, fallback = "파일") {
  const url = new URL("/api" + path, window.location.origin);
  for (const [k, v] of Object.entries(params || {})) if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  const res = await fetch(url, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) {
    const d = await res.json().catch(() => null);
    throw new Error(d?.detail || "파일을 받지 못했어요.");
  }
  const disp = res.headers.get("content-disposition") || "";
  let name = fallback;
  const star = disp.match(/filename\*=UTF-8''([^;]+)/i);
  const plain = disp.match(/filename="?([^";]+)"?/i);
  if (star) name = decodeURIComponent(star[1]);
  else if (plain) name = decodeURIComponent(plain[1]);
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

// ── 날짜·숫자 ──
export function today() {
  const d = new Date();
  return ymd(d);
}
export function ymd(d) {
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}
export function fmtDate(s) {
  if (!s) return "";
  const p = String(s).slice(0, 10).split("-");
  return Number(p[1]) + "월 " + Number(p[2]) + "일";
}
export function fmtFull(s) {
  if (!s) return "";
  const p = String(s).slice(0, 10).split("-");
  return `${p[0]}.${p[1]}.${p[2]}`;
}
export function fmtSize(b) {
  return b >= 1048576 ? (b / 1048576).toFixed(1) + "MB" : Math.max(1, Math.round(b / 1024)) + "KB";
}
export function normPhone(v) {
  const d = String(v || "").replace(/\D/g, "");
  if (!/^01[016789]\d{7,8}$/.test(d)) return null;
  return d.length === 11 ? `${d.slice(0, 3)}-${d.slice(3, 7)}-${d.slice(7)}` : `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}`;
}
export const validEmail = (v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(v || ""));
export const validUrl = (u) => /^https?:\/\/\S+$/i.test(u || "");
