// 학교 미리보기(2026-11-30) API. 서버는 backend/app/preview.py.
import { getToken, request } from "./api";

const API_BASE = import.meta.env.VITE_API_URL || window.location.origin;

// ── 선배 공용 아이디 토큰: 우동직 로그인과 따로 둔다(탭을 닫으면 사라진다). ──
const SENIOR_KEY = "udj_preview_senior";
export const getSenior = () => {
  try { return JSON.parse(window.sessionStorage.getItem(SENIOR_KEY) || "null"); } catch { return null; }
};
export const setSenior = (v) => window.sessionStorage.setItem(SENIOR_KEY, JSON.stringify(v));
export const clearSenior = () => window.sessionStorage.removeItem(SENIOR_KEY);
const sreq = (path, opts = {}) =>
  request(path, { ...opts, keepTokenOn401: true, headers: { "X-Senior-Token": getSenior()?.token || "" } });

// 같은 사람 하루 한 번 세기용 방문자 표(이름·이메일과 무관한 임의 값).
export function visitorId() {
  try {
    let v = window.localStorage.getItem("udj_visitor");
    if (!v) { v = Math.random().toString(36).slice(2) + Date.now().toString(36); window.localStorage.setItem("udj_visitor", v); }
    return v;
  } catch { return ""; }
}

/** 로그인이 필요한 파일 내려받기(자료 요청 파일·신청자 엑셀). */
async function downloadAuthed(path, fallbackName) {
  const res = await fetch(new URL(path, API_BASE), { headers: { Authorization: `Bearer ${getToken() || ""}` } });
  if (!res.ok) {
    let msg = "내려받지 못했어요.";
    try { msg = (await res.json()).detail || msg; } catch { /* 본문 없음 */ }
    throw new Error(msg);
  }
  const cd = res.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const fd = (obj, files = {}) => {
  const f = new FormData();
  Object.entries(obj).forEach(([k, v]) => { if (v !== undefined && v !== null) f.append(k, v); });
  Object.entries(files).forEach(([k, list]) => (Array.isArray(list) ? list : [list]).filter(Boolean).forEach((x) => f.append(k, x)));
  return f;
};

export const pv = {
  // ── 중학생 화면 ──
  bundle: (id) => request(`/api/preview/schools/${id}`),
  press: (id, page = 1, per = 5) => request(`/api/preview/schools/${id}/press`, { params: { page, per } }),
  hit: (id, kind, source) => request(`/api/preview/schools/${id}/hit`, { method: "POST", body: { kind, source, visitor: visitorId() } }),
  report: (storyId) => request(`/api/preview/stories/${storyId}/report`, { method: "POST" }),
  // 관심 현황(명세서 1-2장): 학과·콘텐츠를 연 사람(같은 사람 하루 1번), 관심 행동(즐겨찾기·자료·신청·문의)
  view: (id, ref) => request(`/api/preview/schools/${id}/view`, { method: "POST", body: { ref, visitor: visitorId() } }).catch(() => {}),
  act: (id) => request(`/api/preview/schools/${id}/hit`, { method: "POST", body: { kind: "act", visitor: visitorId() } }).catch(() => {}),
  // 학교 전용 주소(명세서 1-3장)
  resolveSlug: (slug) => request(`/api/preview/s/${encodeURIComponent(slug)}`),
  myInquiries: (id) => request(`/api/preview/schools/${id}/my-inquiries`),
  ask: (id, body) => request(`/api/preview/schools/${id}/inquiries`, { method: "POST", body }),
  downloadReqFile: (fileId, name) => downloadAuthed(`/api/preview/inquiry-files/${fileId}/download`, name),
  noticeView: (noticeId) => request(`/api/preview/notices/${noticeId}/view`, { method: "POST" }).catch(() => {}),
  libraryUrl: (libId) => `${API_BASE}/api/preview/library/${libId}/download`,
  apply: (eventId, body) => request(`/api/preview/sessions/${eventId}/apply`, { method: "POST", body }),
  myApps: (id) => request(`/api/preview/schools/${id}/my-apps`),
  cancelApp: (appId) => request(`/api/preview/apps/${appId}`, { method: "DELETE" }),
  guestCancelInfo: (token) => request(`/api/preview/cancel/${token}`),
  guestCancel: (token) => request(`/api/preview/cancel/${token}`, { method: "POST" }),

  // ── 재학생·졸업생(공용 아이디) ──
  seniorLogin: (login_id, password) => request("/api/preview/senior/login", { method: "POST", body: { login_id, password }, keepTokenOn401: true }),
  seniorMe: () => sreq("/api/preview/senior/me"),
  seniorWrite: (body) => sreq("/api/preview/senior/stories", { method: "POST", body }),
  seniorList: () => sreq("/api/preview/senior/stories"),
  seniorOpen: (id, password) => sreq(`/api/preview/senior/stories/${id}/open`, { method: "POST", body: { password } }),
  seniorEdit: (id, body) => sreq(`/api/preview/senior/stories/${id}`, { method: "PUT", body }),
  seniorDelete: (id, password) => sreq(`/api/preview/senior/stories/${id}`, { method: "DELETE", body: { password } }),

  // ── 선생님 초대 링크 ──
  inviteInfo: (token) => request(`/api/preview/invite/${token}`),
  inviteSet: (token, password) => request(`/api/preview/invite/${token}`, { method: "POST", body: { password } }),

  // ── 선생님 관리(학교 관리 > 학교 미리보기) ──
  summary: () => request("/api/preview/admin/summary"),
  interest: (year) => request("/api/preview/admin/interest", { params: year ? { year } : {} }),
  yearReport: (year) => request("/api/preview/admin/report", { params: year ? { year } : {} }),
  reportMail: (on) => request("/api/preview/admin/report-mail", { method: "PUT", body: { on } }),
  inbox: () => request("/api/preview/admin/inquiries"),
  openSensitive: (id) => request(`/api/preview/admin/inquiries/${id}/open`, { method: "POST" }),
  inquiryViews: (id) => request(`/api/preview/admin/inquiries/${id}/views`),
  answer: (id, { answer, libIds = [], links = "", files = [], addToLibrary = false, libraryCategory = "입학 안내" }) =>
    request(`/api/preview/admin/inquiries/${id}/answer`, {
      method: "POST",
      formData: fd({ answer, lib_ids: libIds.join(","), links, add_to_library: addToLibrary ? "true" : "false", library_category: libraryCategory }, { files }),
    }),
  setFaq: (id, is_faq, pinned = false) => request(`/api/preview/admin/inquiries/${id}/faq`, { method: "PUT", body: { is_faq, pinned } }),
  deleteInquiry: (id) => request(`/api/preview/admin/inquiries/${id}`, { method: "DELETE" }),

  depts: () => request("/api/preview/admin/depts"),
  saveDept: (name, body) => request(`/api/preview/admin/depts/${encodeURIComponent(name)}`, { method: "PUT", body }),
  addDept: (name) => request("/api/preview/admin/depts", { method: "POST", body: { name } }),
  deptOrder: (names) => request("/api/preview/admin/dept-order", { method: "PUT", body: { names } }),
  deleteDept: (name) => request(`/api/preview/admin/depts/${encodeURIComponent(name)}`, { method: "DELETE" }),

  career: (year) => request("/api/preview/admin/career", { params: { year } }),
  saveCareer: (year, body) => request(`/api/preview/admin/career/${year}`, { method: "PUT", body }),
  careerPublic: (department = "") => request("/api/preview/admin/career/visibility", { method: "PUT", body: { department } }),

  stories: () => request("/api/preview/admin/stories"),
  seniorPassword: () => request("/api/preview/admin/senior-account/password", { method: "POST" }),
  seniorAccount: (body) => request("/api/preview/admin/senior-account", { method: "PUT", body }),
  storyAction: (id, body) => request(`/api/preview/admin/stories/${id}`, { method: "PUT", body }),
  storyResetPw: (id) => request(`/api/preview/admin/stories/${id}/reset-password`, { method: "POST" }),
  storyDelete: (id) => request(`/api/preview/admin/stories/${id}`, { method: "DELETE" }),

  sessions: () => request("/api/preview/admin/sessions"),
  addSession: (body) => request("/api/preview/admin/sessions", { method: "POST", body }),
  editSession: (id, body) => request(`/api/preview/admin/sessions/${id}`, { method: "PUT", body }),
  closeSession: (id, closed) => request(`/api/preview/admin/sessions/${id}/closed`, { method: "PUT", body: { closed } }),
  deleteSession: (id) => request(`/api/preview/admin/sessions/${id}`, { method: "DELETE" }),
  sessionApps: (id) => request(`/api/preview/admin/sessions/${id}/apps`),
  sessionCsv: (id) => downloadAuthed(`/api/preview/admin/sessions/${id}/apps.csv`, "신청자.csv"),
  sessionImage: (file, consent) => request("/api/preview/admin/sessions/image", { method: "POST", formData: fd({ consent: consent ? "true" : "false" }, { file }) }),

  library: () => request("/api/preview/admin/library"),
  addLibrary: ({ title, category, description, file }) =>
    request("/api/preview/admin/library", { method: "POST", formData: fd({ title, category, description }, { file }) }),
  editLibrary: (id, { title, category, description, file }) =>
    request(`/api/preview/admin/library/${id}`, { method: "PUT", formData: fd({ title, category, description }, { file }) }),
  deleteLibrary: (id) => request(`/api/preview/admin/library/${id}`, { method: "DELETE" }),
  // 학교 공지사항(2026-12-03)
  notices: () => request("/api/preview/admin/notices"),
  addNotice: (body) => request("/api/preview/admin/notices", { method: "POST", body }),
  editNotice: (id, body) => request(`/api/preview/admin/notices/${id}`, { method: "PUT", body }),
  deleteNotice: (id) => request(`/api/preview/admin/notices/${id}`, { method: "DELETE" }),

  videos: () => request("/api/preview/admin/videos"),
  saveVideo: (body) => request("/api/preview/admin/videos", { method: "PUT", body }),
  deleteVideo: (department, slot) => request("/api/preview/admin/videos", { method: "DELETE", params: { department, slot } }),

  accounts: () => request("/api/preview/admin/accounts"),
  invite: (body) => request("/api/preview/admin/accounts", { method: "POST", body }),
  grantAccount: (body) => request("/api/preview/admin/accounts/grant", { method: "POST", body }),
  editAccount: (id, body) => request(`/api/preview/admin/accounts/${id}`, { method: "PUT", body }),
  resetAccount: (id) => request(`/api/preview/admin/accounts/${id}/reset`, { method: "POST" }),
  activeAccount: (id, on) => request(`/api/preview/admin/accounts/${id}/active`, { method: "PUT", body: { on } }),

  // ── 운영자 ──
  opGet: (schoolId) => request(`/api/admin/schools/${schoolId}/preview`),
  opSet: (schoolId, body) => request(`/api/admin/schools/${schoolId}/preview`, { method: "PUT", body }),
};

// 화면 공통 ─────────────────────────────────────────────
export const OUT_LABELS = ["취업", "진학", "군대·부사관", "기타"];
// UDJ 색: 주황(강조) · 진한 갈색 · 초록 · 회색
export const OUT_COLORS = ["var(--color-accent)", "var(--ink-soft)", "var(--color-success)", "var(--line)"];

/** 비율(%) 합이 100이 되게 반올림 보정(시연 pctOf 와 같은 방식: 큰 나머지부터 1씩). */
/** 칸마다 %. 학교가 정한 '적은 인원 숨김' 기준보다 작은 칸은 서버가 null 로 보낸다 →
 *  그 칸은 % 도 null('소수'), 나머지 칸은 총원(total) 기준 % 라 합이 100 이 안 될 수 있다. */
export function pctOf(n, total) {
  if (n.some((x) => x == null)) {
    const t = total || n.reduce((a, b) => a + (b || 0), 0);
    return n.map((x) => (x == null ? null : t ? Math.round((x * 100) / t) : 0));
  }
  const t = n.reduce((a, b) => a + b, 0);
  if (!t) return n.map(() => 0);
  const raw = n.map((x) => (x * 100) / t);
  const fl = raw.map(Math.floor);
  let left = 100 - fl.reduce((a, b) => a + b, 0);
  raw.map((x, i) => [x - fl[i], i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left > 0) { fl[i]++; left--; } });
  return fl;
}

export const GRADE_LABEL = { 1: "1학년", 2: "2학년", 3: "3학년", grad: "졸업생" };
export const whoLabel = (s) =>
  `${s.grade === "grad" ? `${s.year}년 졸업` : `${s.year}년 ${s.grade}학년`} · ${s.department}${s.gender ? ` · ${s.gender}학생` : ""}`;
export const fmtSize = (n) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
export const dot = (d) => (d ? String(d).replace(/-/g, ".") : "");
export const SESSION_STATE = {
  open: { label: "신청 중", cls: "badge-done" },
  full: { label: "정원 마감", cls: "badge-important" },
  closed: { label: "신청 마감", cls: "badge-muted" },
  past: { label: "지난 설명회", cls: "badge-muted" },
};

/** 카카오톡 공유: 휴대폰은 기본 공유 창(카카오톡 고르기), PC 는 링크 복사. */
export async function shareLink(url, title) {
  try {
    if (navigator.share) { await navigator.share({ title, url }); return "공유 창을 열었어요."; }
  } catch { /* 취소 */ return ""; }
  try { await navigator.clipboard.writeText(url); return "링크를 복사했어요. 카카오톡 대화방에 붙여 넣으세요."; }
  catch { return `복사가 막혀 있어요: ${url}`; }
}
