// 서버와 이야기하는 곳. 토큰·기관·기기 번호를 붙이고 오류를 한 모양으로 바꾼다.
//
// 기관 찾기: 운영에서는 주소(company-a.example.com, 자체 도메인)로 서버가 안다.
// 개발에서는 ?tenant=slug 로 한 번 들어오면 기억해 두고 X-Tenant 헤더로 보낸다.

const TOKEN_KEY = "lms_token";
const PLATFORM_KEY = "lms_platform_token";

export function tenantSlug() {
  const q = new URLSearchParams(location.search).get("tenant");
  if (q) {
    try { localStorage.setItem("lms_tenant", q); } catch { /* 개인 정보 보호 모드 */ }
    return q;
  }
  try { return localStorage.getItem("lms_tenant") || ""; } catch { return ""; }
}

// 공용 포털에서 기관을 고르거나 바꿀 때. 빈 값이면 기관 선택을 지운다(→ 포털 첫 화면).
export function setTenantSlug(slug) {
  try { slug ? localStorage.setItem("lms_tenant", slug) : localStorage.removeItem("lms_tenant"); } catch { /* */ }
}

export function deviceId() {
  try {
    let d = localStorage.getItem("lms_device");
    if (!d) {
      d = (crypto.randomUUID && crypto.randomUUID()) || String(Math.random()).slice(2);
      localStorage.setItem("lms_device", d);
    }
    return d;
  } catch { return "unknown"; }
}

export const tokens = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* */ } },
  platform: () => { try { return localStorage.getItem(PLATFORM_KEY); } catch { return null; } },
  setPlatform: (t) => { try { t ? localStorage.setItem(PLATFORM_KEY, t) : localStorage.removeItem(PLATFORM_KEY); } catch { /* */ } },
};

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status; this.code = code; this.details = details;
  }
}

let onAuthLost = () => {};
export function setAuthLostHandler(fn) { onAuthLost = fn; }

function headers(extra = {}, platform = false) {
  const h = { ...extra };
  const t = platform ? tokens.platform() : tokens.get();
  if (t) h.Authorization = `Bearer ${t}`;
  const slug = tenantSlug();
  if (slug && !platform) h["X-Tenant"] = slug;
  h["X-Device-Id"] = deviceId();
  return h;
}

export async function request(method, url, body, opts = {}) {
  const isForm = body instanceof FormData;
  const init = {
    method,
    headers: headers(isForm || body === undefined ? {} : { "Content-Type": "application/json" }, opts.platform || url.startsWith("/api/platform")),
    body: body === undefined ? undefined : (isForm || body instanceof Blob || body instanceof ArrayBuffer ? body : JSON.stringify(body)),
    keepalive: opts.keepalive,
    signal: opts.signal,
  };
  if (body instanceof Blob || body instanceof ArrayBuffer) init.headers["Content-Type"] = "application/octet-stream";
  let res;
  try {
    res = await fetch(url, init);
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError(0, "network", "서버에 연결할 수 없습니다. 인터넷 연결을 확인해 주세요.");
  }
  if (opts.raw) return res;
  const type = res.headers.get("content-type") || "";
  const data = type.includes("json") ? await res.json().catch(() => null) : await res.text();
  if (!res.ok) {
    const err = (data && data.error) || {};
    const e = new ApiError(res.status, err.code || "error", err.message || `요청 실패(${res.status})`, err.details);
    if (res.status === 401 && !url.includes("/auth/login")) onAuthLost(e, opts.platform || url.startsWith("/api/platform"));
    throw e;
  }
  return data;
}

export const api = {
  get: (u, o) => request("GET", u, undefined, o),
  post: (u, b, o) => request("POST", u, b ?? {}, o),
  put: (u, b, o) => request("PUT", u, b ?? {}, o),
  patch: (u, b, o) => request("PATCH", u, b ?? {}, o),
  del: (u, o) => request("DELETE", u, undefined, o),
};

export function qs(params) {
  const p = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

// <img>, <a download> 처럼 헤더를 붙일 수 없는 주소에는 기관을 쿼리로 붙인다.
export function withTenant(url) {
  if (!url) return url;
  const slug = tenantSlug();
  if (!slug || url.includes("tenant=")) return url;
  return url + (url.includes("?") ? "&" : "?") + `tenant=${encodeURIComponent(slug)}`;
}

// 인증이 필요한 파일 내려받기(성적표·보고서 등)
export async function download(url, fallbackName = "download") {
  const res = await request("GET", url, undefined, { raw: true });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new ApiError(res.status, j?.error?.code, j?.error?.message || "내려받지 못했습니다.");
  }
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}

// 화면 오류를 서버 로그로(개인정보는 넣지 않는다)
export function reportClientError(message, context = {}, source = "frontend") {
  try {
    fetch("/api/logs/client", {
      method: "POST", headers: { "Content-Type": "application/json", "X-Tenant": tenantSlug() },
      body: JSON.stringify({ level: "error", source, message: String(message).slice(0, 900), context }), keepalive: true,
    });
  } catch { /* 무시 */ }
}
