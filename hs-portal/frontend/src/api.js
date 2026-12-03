const TOKEN_KEY = "hsportal_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

// 배포 방식에 따라 API 주소를 정한다.
// - nginx 리버스 프록시로 /api 를 백엔드에 넘기는 경우(권장): 설정 불필요.
//   같은 도메인이므로 window.location.origin 을 그대로 쓴다.
// - 프론트와 API가 다른 도메인인 경우: 빌드 때 VITE_API_URL 을 주면 그리로 보낸다.
//   예) VITE_API_URL=https://api.udt.example.com
const API_BASE = import.meta.env.VITE_API_URL || window.location.origin;

// 게시판 지역 확인표(2026-11-29). 현재 위치로 확인한 시·도를 서버가 서명해 준 값 — 좌표는 없다.
// 탭을 닫으면 사라지고(sessionStorage), 서버가 정한 시간이 지나면 다시 위치를 확인한다.
const BOARD_REGION_KEY = "udj_board_region";
export const getBoardRegion = () => {
  try {
    const r = JSON.parse(window.sessionStorage.getItem(BOARD_REGION_KEY) || "null");
    if (!r || !r.token || new Date(r.expires_at) <= new Date()) return null;
    return r;
  } catch { return null; }
};
export const setBoardRegion = (r) => window.sessionStorage.setItem(BOARD_REGION_KEY, JSON.stringify(r));
export const clearBoardRegion = () => window.sessionStorage.removeItem(BOARD_REGION_KEY);

// 입력 검증 오류(FastAPI·pydantic)는 영어로 온다. 자주 나는 것만 한국어로 바꿔 보여 준다(첫 이용자 UX 2026-12).
// 서버가 직접 쓴 한국어 문구('Value error, …')는 앞머리만 떼고 그대로 둔다.
const FIELD_KO = {
  email: "이메일", password: "비밀번호", new_password: "새 비밀번호", name: "이름", phone: "휴대폰 번호",
  guardian_phone: "보호자 휴대폰 번호", guest_name: "이름", school_name: "학교 이름", title: "제목",
  content: "내용", body: "내용", message: "내용", question: "궁금한 점", memo: "메모",
};
const MSG_KO = [
  [/^field required$/i, () => "꼭 입력해야 해요."],
  [/not a valid email address/i, () => "이메일 형식이 맞지 않아요. 예: name@example.com"],
  [/^string should have at least (\d+) characters?/i, (m) => `${m[1]}글자 이상 입력해 주세요.`],
  [/^string should have at most (\d+) characters?/i, (m) => `${m[1]}글자까지 입력할 수 있어요.`],
  [/^ensure this value has at least (\d+) characters?/i, (m) => `${m[1]}글자 이상 입력해 주세요.`],
  [/^ensure this value has at most (\d+) characters?/i, (m) => `${m[1]}글자까지 입력할 수 있어요.`],
  [/^input should be a valid (integer|number)/i, () => "숫자로 입력해 주세요."],
  [/^input should be greater than or equal to (\S+)/i, (m) => `${m[1]} 이상으로 입력해 주세요.`],
  [/^input should be less than or equal to (\S+)/i, (m) => `${m[1]} 이하로 입력해 주세요.`],
  [/^input should be a valid (date|datetime)/i, () => "날짜 형식이 맞지 않아요."],
  [/^input should be a valid (string|boolean)/i, () => "입력한 값의 형식이 맞지 않아요."],
  [/^string should match pattern/i, () => "입력한 값의 형식이 맞지 않아요."],
];
export function validationMessage(detail) {
  const out = detail.map((d) => {
    const raw = String(d?.msg || "").replace(/^value error,\s*/i, "");
    const hit = MSG_KO.find(([re]) => re.test(raw));
    if (!hit) return raw;
    const field = FIELD_KO[(d.loc || [])[(d.loc || []).length - 1]];
    const ko = hit[1](raw.match(hit[0]));
    return field ? `${field}: ${ko}` : ko;
  });
  return [...new Set(out.filter(Boolean))].join(" ") || "입력한 값을 다시 확인해 주세요.";
}

export async function request(path, { method = "GET", body, formData, params, keepTokenOn401 = false, headers: extraHeaders } = {}) {
  const url = new URL(path, API_BASE);
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== "" && v !== null && v !== undefined) url.searchParams.set(k, v);
    });
  }

  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (path.startsWith("/api/board/")) {
    const rg = getBoardRegion();
    if (rg) headers["X-Board-Region"] = rg.token;
  }
  // FormData는 브라우저가 Content-Type(경계 포함)을 자동 설정하므로 직접 지정하지 않는다.
  if (body && !formData) headers["Content-Type"] = "application/json";
  if (extraHeaders) Object.assign(headers, extraHeaders);

  const res = await fetch(url, {
    method,
    headers,
    body: formData ? formData : body ? JSON.stringify(body) : undefined,
  });

  // 401은 보통 토큰 만료를 뜻하지만, 비밀번호 검증이 목적인 요청(탈퇴 등)의
  // 401은 '비밀번호 틀림'이라 로그아웃시키면 안 된다.
  if (res.status === 401 && !keepTokenOn401) clearToken();

  const text = await res.text();
  const data = text ? JSON.parse(text) : null;

  if (!res.ok) {
    const detail = data?.detail;
    // FastAPI 검증 오류는 배열로 온다.
    const message = Array.isArray(detail)
      ? validationMessage(detail)
      : detail || "요청을 처리하지 못했습니다.";
    throw new Error(message);
  }
  return data;
}

/** 진행률을 알려주는 파일 업로드.
 *
 * fetch 로는 못 한다 — 요청 본문이 얼마나 나갔는지 알려주는 자리가 없다.
 * XHR 의 upload.onprogress 만 그걸 준다. 응답 처리(오류 문구·401)는 위
 * request() 와 같은 규칙을 따른다.
 */
function uploadWithProgress(path, file, onProgress) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", new URL(path, API_BASE));
    const token = getToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);

    xhr.upload.onprogress = (e) => {
      if (!onProgress) return;
      // 서버가 길이를 못 셀 때가 있다. 그때는 퍼센트 대신 보낸 양만 준다.
      onProgress({
        loaded: e.loaded,
        total: e.lengthComputable ? e.total : null,
        percent: e.lengthComputable ? (e.loaded / e.total) * 100 : null,
      });
    };
    // 다 보낸 뒤 서버가 파일을 저장하고 길이를 재는 동안이 있다.
    // 100% 에서 잠깐 멈춘 것처럼 보이므로 화면에 따로 알려 준다.
    xhr.upload.onload = () => onProgress && onProgress({ percent: 100, processing: true });

    xhr.onload = () => {
      if (xhr.status === 401) clearToken();
      let data = null;
      try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch { /* 본문 없음 */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(data);
      const detail = data?.detail;
      const message = Array.isArray(detail)
        ? validationMessage(detail)
        : detail || "업로드하지 못했습니다.";
      reject(new Error(message));
    };
    xhr.onerror = () => reject(new Error("네트워크 오류로 업로드하지 못했습니다."));
    xhr.onabort = () => reject(new Error("업로드를 취소했습니다."));
    xhr.send(fd);
  });
}

export const api = {
  meta: () => request("/api/meta"),

  quizQuestions: () => request("/api/quiz/questions"),
  quizResult: (answers, lat, lng, location_label, commute_time, seed) =>
    request("/api/quiz/result", {
      method: "POST",
      // seed 는 이번 회차에 어떤 문항이 나왔는지를 가리킨다.
      // 문항이 매번 달라지므로, 채점도 그 문항으로 해야 맞는다.
      body: { answers, lat, lng, location_label, commute_time, seed },
    }),
  geoConfig: () => request("/api/geo-config"),
  geocode: (address) => request("/api/geocode", { params: { address } }),

  login: (email, password) =>
    request("/api/auth/login", { method: "POST", body: { email, password } }),
  signup: (body) => request("/api/auth/signup", { method: "POST", body }),
  // 휴대폰 본인확인
  verifyConfig: () => request("/api/verify-config"),
  sendPhoneCode: (body) => request("/api/phone/send-code", { method: "POST", body }),
  verifyPhoneCode: (body) => request("/api/phone/verify-code", { method: "POST", body }),
  resetPasswordByPhone: (body) =>
    request("/api/auth/reset-password-by-phone", { method: "POST", body }),
  // 만 14세 미만 법정대리인 동의
  guardianConsentInfo: (token) => request(`/api/guardian-consent/${token}`),
  guardianConsentSubmit: (token) =>
    request(`/api/guardian-consent/${token}`, { method: "POST" }),
  auditLogs: (params) => request("/api/admin/audit-logs", { params }),
  // 학교 계정 → 개발자에게 보내기 (2026-11-21)
  myDevInquiries: () => request("/api/dev-inquiries/mine"),
  createDevInquiry: (body) => request("/api/dev-inquiries", { method: "POST", body }),
  // 누구나 '문의하기'(2026-11-29). 로그인했으면 이름·연락처를 미리 채운다.
  contactForm: () => request("/api/contact/form"),
  sendContact: (body) => request("/api/contact", { method: "POST", body }),
  adminDevInquiries: (status) => request("/api/admin/dev-inquiries", { params: status ? { status } : {} }),
  replyDevInquiry: (id, reply) => request(`/api/admin/dev-inquiries/${id}/reply`, { method: "POST", body: { reply } }),
  setDevInquiryStatus: (id, status) => request(`/api/admin/dev-inquiries/${id}`, { method: "PATCH", body: { status } }),
  saveDevInquirySettings: (emails) => request("/api/admin/dev-inquiry-settings", { method: "PUT", body: { emails } }),
  me: () => request("/api/auth/me"),

  findId: (body) => request("/api/auth/find-id", { method: "POST", body }),
  forgotPassword: (email) =>
    request("/api/auth/forgot-password", { method: "POST", body: { email } }),
  resetPassword: (email, code, new_password) =>
    request("/api/auth/reset-password", { method: "POST", body: { email, code, new_password } }),
  changePassword: (current_password, new_password, phone_verification_token) =>
    request("/api/auth/change-password", {
      method: "POST",
      body: { current_password, new_password, phone_verification_token },
    }),
  adminResetPassword: (id, new_password) =>
    request(`/api/admin/users/${id}/reset-password`, { method: "POST", body: { new_password } }),

  schools: (params) => request("/api/schools", { params }),
  schoolsForMap: (params) => request("/api/schools/map", { params }),
  school: (id) => request(`/api/schools/${id}`),
  countSchoolView: (id) => request(`/api/schools/${id}/view`, { method: "POST" }),
  compare: (ids) => request("/api/schools/compare/list", { params: { ids: ids.join(",") } }),

  favorites: () => request("/api/favorites"),
  addFavorite: (school_id, memo = "") =>
    request("/api/favorites", { method: "POST", body: { school_id, memo } }),
  updateFavoriteMemo: (school_id, memo) =>
    request(`/api/favorites/${school_id}`, { method: "PATCH", body: { school_id, memo } }),
  removeFavorite: (school_id) => request(`/api/favorites/${school_id}`, { method: "DELETE" }),
  favoriteCalendar: () => request("/api/favorites/calendar"),

  // 학교 안내 자료 받기(동의한 학생에게 학교가 이메일로 자료를 보낸다)
  materialSubscription: (school_id) => request(`/api/schools/${school_id}/materials/subscription`),
  subscribeMaterials: (school_id) =>
    request(`/api/schools/${school_id}/materials/subscription`, { method: "POST", body: { consent: true } }),
  unsubscribeMaterials: (school_id) =>
    request(`/api/schools/${school_id}/materials/subscription`, { method: "DELETE" }),
  schoolMaterials: () => request("/api/school-admin/materials"),
  testSchoolMaterial: (body) => request("/api/school-admin/materials/test", { method: "POST", body }),
  sendSchoolMaterial: (body) => request("/api/school-admin/materials/send", { method: "POST", body }),


  inquiryPrivacy: () => request("/api/privacy/inquiry"),
  createInquiry: (school_id, body) =>
    request(`/api/schools/${school_id}/inquiries`, { method: "POST", body }),
  myInquiries: (status) => request("/api/school-admin/inquiries", { params: { status } }),
  answerInquiry: (id, answer, files = []) => {
    const fd = new FormData();
    fd.append("answer", answer);
    for (const f of files) fd.append("files", f);
    return request(`/api/school-admin/inquiries/${id}/answer`, { method: "POST", formData: fd });
  },
  deleteInquiry: (id) =>
    request(`/api/school-admin/inquiries/${id}`, { method: "DELETE" }),

  myProfile: () => request("/api/school-admin/profile"),
  saveProfile: (body) => request("/api/school-admin/profile", { method: "PUT", body }),
  myStats: () => request("/api/school-admin/stats"),
  myEvents: () => request("/api/school-admin/events"),
  addEvent: (body) => request("/api/school-admin/events", { method: "POST", body }),
  updateEvent: (id, body) => request(`/api/school-admin/events/${id}`, { method: "PUT", body }),
  deleteEvent: (id) => request(`/api/school-admin/events/${id}`, { method: "DELETE" }),
  myOrders: () => request("/api/school-admin/orders"),
  requestPlan: (plan, months, note = "", tax = {}) =>
    request("/api/school-admin/orders", {
      method: "POST",
      body: { plan, months, note, tax_email: tax.email || "", tax_manager: tax.manager || "" },
    }),

  adminStats: () => request("/api/admin/stats"),
  // 현황 CSV 내려받기 (Authorization 헤더가 필요해 blob으로 처리)
  downloadAdminStats: async () => {
    const res = await fetch(new URL("/api/admin/stats/export", API_BASE), {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) throw new Error("내려받기에 실패했습니다.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `udj-sales-report-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  adminOrders: (status) => request("/api/admin/orders", { params: { status } }),
  approveOrder: (id) => request(`/api/admin/orders/${id}/approve`, { method: "POST" }),
  rejectOrder: (id, reason) =>
    request(`/api/admin/orders/${id}/reject`, { method: "POST", params: { reason } }),
  adminUsers: (params) => request("/api/admin/users", { params }),
  toggleUser: (id, active) =>
    request(`/api/admin/users/${id}/active`, { method: "PATCH", params: { active } }),
  // 기간 정지(2026-11-24): { days } | { until: "YYYY-MM-DD" } | { indefinite: true }, reason
  suspendUser: (id, body) => request(`/api/admin/users/${id}/suspend`, { method: "POST", body }),
  unsuspendUser: (id) => request(`/api/admin/users/${id}/suspend`, { method: "DELETE" }),
  createSchoolAccount: (body) =>
    request("/api/admin/school-accounts", { method: "POST", body }),
  updateSchool: (id, body) => request(`/api/admin/schools/${id}`, { method: "PATCH", body }),
  createSchool: (body) => request("/api/admin/schools", { method: "POST", body }),
  deleteSchool: (id) => request(`/api/admin/schools/${id}`, { method: "DELETE" }),
  resetSchoolProfile: (id) =>
    request(`/api/admin/schools/${id}/reset-profile`, { method: "POST" }),
  resetSchoolPlan: (id) =>
    request(`/api/admin/schools/${id}/reset-plan`, { method: "POST" }),

  articles: (limit = 8) => request("/api/articles", { params: { limit } }),
  allEvents: (params) => request("/api/events", { params }),

  schoolArticles: (schoolId, limit = 6) =>
    request(`/api/schools/${schoolId}/articles`, { params: { limit } }),
  searchArticles: (q) => request("/api/articles/search", { params: { q } }),
  adminArticles: (params) => request("/api/admin/articles", { params }),
  previewJobLogs: () => request("/api/admin/preview/job-logs", { params: { limit: 50 } }),
  crawlArticles: () => request("/api/admin/articles/crawl", { method: "POST" }),
  rematchArticles: () => request("/api/admin/articles/rematch", { method: "POST" }),
  dedupeArticles: () => request("/api/admin/articles/dedupe", { method: "POST" }),
  addManualArticle: (body) =>
    request("/api/admin/articles/manual", { method: "POST", body }),
  deleteArticle: (id) =>
    request(`/api/admin/articles/${id}`, { method: "DELETE" }),

  homeRanking: (period = "month", limit = 10) =>
    request("/api/home/ranking", { params: { period, limit } }),
  homeCategories: () => request("/api/home/categories"),
  sigungu: (region) => request("/api/sigungu", { params: { region } }),

  adminPlanPrices: () => request("/api/admin/plan-prices"),
  // 입금 계좌 설정
  adminBankInfo: () => request("/api/admin/bank-info"),
  saveBankInfo: (body) => request("/api/admin/bank-info", { method: "PUT", body }),
  schoolBankInfo: () => request("/api/school-admin/bank-info"),
  // 주문 상태
  markOrderPaid: (id) => request(`/api/admin/orders/${id}/paid`, { method: "POST" }),
  expireOrder: (id) => request(`/api/admin/orders/${id}/expire`, { method: "POST" }),
  // 견적서 / 거래명세서 (새 탭으로 열기)
  openOrderDoc: async (id, kind = "quote", asAdmin = false) => {
    const base = asAdmin ? "/api/admin/orders" : "/api/school-admin/orders";
    const url = new URL(`${base}/${id}/quote?kind=${kind}`, API_BASE);
    const res = await fetch(url, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error("문서를 불러오지 못했습니다.");
    const html = await res.text();
    const win = window.open("", "_blank");
    if (!win) throw new Error("팝업이 차단되었습니다. 팝업 허용 후 다시 시도해주세요.");
    win.document.write(html);
    win.document.close();
  },
  perkCatalog: () => request("/api/admin/perk-catalog"),
  setPlanPerks: (plan, keys) =>
    request(`/api/admin/plan-perks/${plan}`, { method: "PATCH", body: { keys } }),
  resetPlanPerks: (plan) =>
    request(`/api/admin/plan-perks/${plan}`, { method: "PATCH", body: { reset: true } }),
  // per: "month"(월 결제) 또는 "year"(1년치를 한 번에)
  setPlanPrice: (plan, price, per = "month") =>
    request(`/api/admin/plan-prices/${plan}`, { method: "PATCH", params: { price, per } }),
  toggleSchoolVisibility: (id, visible) =>
    request(`/api/admin/schools/${id}/visibility`, { method: "PATCH", params: { visible } }),
  toggleCategoryVisibility: (category, visible) =>
    request("/api/admin/schools-visibility-by-category", { method: "PATCH", params: { category, visible } }),
  deptFieldFilter: () => request("/api/admin/dept-field-filter"),
  setDeptFieldFilter: (enabled) =>
    request("/api/admin/dept-field-filter", { method: "PATCH", params: { enabled } }),
  rebuildDeptFields: () =>
    request("/api/admin/dept-field-filter/rebuild", { method: "POST" }),
  // 개인 구독(자기소개서 이용권) 결제 관리
  // 무상 플랜 지급
  schoolPlanStatus: (schoolId) => request(`/api/admin/schools/${schoolId}/plan-status`),
  grantPlan: (schoolId, params) =>
    request(`/api/admin/schools/${schoolId}/grant-plan`, { method: "POST", params }),
  revokePlan: (schoolId, reason) =>
    request(`/api/admin/schools/${schoolId}/revoke-plan`, { method: "POST", params: { reason } }),
  planGrants: () => request("/api/admin/plan-grants"),
  // 유료 플랜이 걸린 학교를 만료가 가까운 순서로. days=30 이면 30일 안쪽만.
  planExpiry: (days = 0) => request("/api/admin/plan-expiry", { params: { days } }),

  categoryVisibility: () => request("/api/admin/category-visibility"),
  pausePlan: (id, paused) =>
    request(`/api/admin/schools/${id}/plan-pause`, { method: "PATCH", params: { paused } }),
  // 공지 · 알림
  notices: (params) => request("/api/notices", { params }),
  notice: (id) => request(`/api/notices/${id}`),
  floatingButton: () => request("/api/floating-button"),
  adminFloatingButton: () => request("/api/admin/floating-button"),
  saveFloatingButton: (body) => request("/api/admin/floating-button", { method: "PUT", body }),
  readNotice: (id) => request(`/api/notices/${id}/read`, { method: "POST" }),
  adminNotices: (kind) => request("/api/admin/notices", { params: { kind } }),
  updateAdminNotice: (id, body) => request(`/api/admin/notices/${id}`, { method: "PUT", body }),
  publishAdminNotice: (id) => request(`/api/admin/notices/${id}/publish`, { method: "POST" }),
  unpublishAdminNotice: (id) => request(`/api/admin/notices/${id}/unpublish`, { method: "POST" }),
  previewAdminNotice: (body) => request("/api/admin/notices/preview", { method: "POST", body }),
  previewAdminNoticeSaved: (id) => request(`/api/admin/notices/${id}/preview`),
  adminNoticeLogs: (id) => request(`/api/admin/notices/${id}/logs`),
  retryFailedNotice: (id) => request(`/api/admin/notices/${id}/retry-failed`, { method: "POST" }),
  retryNotificationLog: (id) => request(`/api/admin/notification-logs/${id}/retry`, { method: "POST" }),
  schoolNoticeSettings: () => request("/api/school/notification-settings"),
  saveSchoolNoticeSettings: (body) => request("/api/school/notification-settings", { method: "PUT", body }),
  adminSchoolContact: (id) => request(`/api/admin/schools/${id}/contact`),
  saveAdminSchoolContact: (id, body) => request(`/api/admin/schools/${id}/contact`, { method: "PUT", body }),
  setSchoolLevel: (id, school_level) =>
    request(`/api/admin/schools/${id}/school-level`, { method: "PUT", body: { school_level } }),
  adminSchoolAccounts: (params) => request("/api/admin/school-accounts", { params }),
  uploadNoticeImage: async (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/notices/image", { method: "POST", formData: fd });
  },
  // ---------- 온라인 직업계고설명회 ----------
  briefing: () => request("/api/briefing"),
  adminBriefing: () => request("/api/admin/briefing"),
  saveBriefing: (body) => request("/api/admin/briefing", { method: "PUT", body }),
  uploadBriefingCover: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/briefing/cover", { method: "POST", formData: fd });
  },
  lecturer: () => request("/api/lecturer"),
  saveLecturer: (body) => request("/api/admin/lecturer", { method: "PUT", body }),
  uploadLecturerPhoto: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/lecturer/photo", { method: "POST", formData: fd });
  },

  // ---------- 유료 서비스 신청 ----------
  applicationRegions: () => request("/api/applications/regions"),
  applicationInfo: (kind) => request("/api/applications/info", { params: { kind } }),
  submitApplication: (body) => request("/api/applications", { method: "POST", body }),
  adminApplications: (params) => request("/api/admin/applications", { params }),
  // 신청 목록 CSV. 그냥 <a href> 로 걸면 브라우저가 Authorization 헤더를
  // 안 붙여서 401 이 난다(그렇게 되어 있어 안 열렸다). 현황 리포트와 같은
  // 방식으로 받아서 파일로 떨군다.
  downloadApplicationsCsv: async (kind) => {
    const path = `/api/admin/applications.csv${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`;
    const res = await fetch(new URL(path, API_BASE), {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) throw new Error("내려받기에 실패했습니다.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `applications-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  updateApplication: (id, body) =>
    request(`/api/admin/applications/${id}`, { method: "PATCH", body }),
  deleteApplication: (id) =>
    request(`/api/admin/applications/${id}`, { method: "DELETE" }),
  // ---------- 진로 챗봇 (진로 테스트 추천 학과) ----------
  careerGuide: (group) => request("/api/career-guide", { params: { group } }),
  careerChat: (group, messages) =>
    request("/api/career-chat", { method: "POST", body: { group, messages } }),
  adminCareerGuide: () => request("/api/admin/career-guide"),
  saveCareerGuide: (group, jobs) =>
    request("/api/admin/career-guide", { method: "PUT", body: { group, jobs } }),

  // ---------- 합격생 영상 (산 사람만 시청) ----------
  graduateVideo: () => request("/api/graduate-video"),
  adminGraduateVideo: () => request("/api/admin/graduate-video"),
  saveGraduateVideo: (body) =>
    request("/api/admin/graduate-video", { method: "PUT", body }),
  uploadGraduateVideoCover: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/graduate-video/cover", { method: "POST", formData: fd });
  },

  applicationSettings: () => request("/api/admin/application-settings"),
  saveApplicationSettings: (body) =>
    request("/api/admin/application-settings", { method: "PUT", body }),

  // ---------- 롱폼·숏츠 영상 ----------
  videosVisibility: () => request("/api/videos/visibility"),
  navVisibility: () => request("/api/nav-visibility"),

  // 전국·지역 익명 게시판(2026-11-29, backend/app/board.py)
  boardBoards: () => request("/api/board/boards"),
  boardLocate: (lat, lng) => request("/api/board/locate", { method: "POST", body: { lat, lng } }),
  boardHome: () => request("/api/board/home"),
  boardRanking: (period) => request("/api/board/ranking", { params: { period } }),
  boardPosts: (params) => request("/api/board/posts", { params }),
  boardPost: (id) => request(`/api/board/posts/${id}`),
  createBoardPost: (body) => request("/api/board/posts", { method: "POST", body }),
  editBoardPost: (id, body) => request(`/api/board/posts/${id}`, { method: "PUT", body }),
  deleteBoardPost: (id) => request(`/api/board/posts/${id}`, { method: "DELETE" }),
  likeBoardPost: (id) => request(`/api/board/posts/${id}/like`, { method: "POST" }),
  scrapBoardPost: (id) => request(`/api/board/posts/${id}/scrap`, { method: "POST" }),
  addBoardComment: (id, body, parentId) =>
    request(`/api/board/posts/${id}/comments`, { method: "POST", body: { body, parent_id: parentId || null } }),
  likeBoardComment: (id) => request(`/api/board/comments/${id}/like`, { method: "POST" }),
  deleteBoardComment: (id) => request(`/api/board/comments/${id}`, { method: "DELETE" }),
  reportBoard: (body) => request("/api/board/report", { method: "POST", body }),
  blockBoard: (body) => request("/api/board/block", { method: "POST", body }),
  clearBoardBlocks: () => request("/api/board/blocks", { method: "DELETE" }),
  boardAlerts: () => request("/api/board/alerts"),
  readBoardAlerts: () => request("/api/board/alerts/read", { method: "POST" }),
  adminBoardBoards: () => request("/api/admin/board/boards"),
  adminBoardPosts: (params) => request("/api/admin/board/posts", { params }),
  adminBoardPost: (id) => request(`/api/admin/board/posts/${id}`),
  adminBoardDeletePost: (id) => request(`/api/admin/board/posts/${id}`, { method: "DELETE" }),
  adminBoardRestorePost: (id) => request(`/api/admin/board/posts/${id}/restore`, { method: "POST" }),
  adminBoardDeleteComment: (id) => request(`/api/admin/board/comments/${id}`, { method: "DELETE" }),
  adminBoardRestoreComment: (id) => request(`/api/admin/board/comments/${id}/restore`, { method: "POST" }),
  adminBoardSettings: (body) => request("/api/admin/board/settings", { method: "PUT", body }),
  adminNavVisibility: () => request("/api/admin/nav-visibility"),
  saveNavVisibility: (body) =>
    request("/api/admin/nav-visibility", { method: "PUT", body }),
  matchThresholds: () => request("/api/admin/videos-thresholds"),
  setMatchThresholds: (confirm) =>
    request("/api/admin/videos-thresholds", { method: "PUT", body: { confirm } }),
  setVideosVisibility: (pub) =>
    request("/api/admin/videos-visibility", { method: "PUT", body: { public: pub } }),
  videos: (kind) => request("/api/videos", { params: { kind } }),
  video: (id) => request(`/api/videos/${id}`),
  countVideoView: (id) => request(`/api/videos/${id}/view`, { method: "POST" }),

  adminVideos: (kind) => request("/api/admin/videos", { params: { kind } }),
  adminVideo: (id) => request(`/api/admin/videos/${id}`),
  createVideo: (body) => request("/api/admin/videos", { method: "POST", body }),
  updateVideo: (id, body) => request(`/api/admin/videos/${id}`, { method: "PATCH", body }),
  deleteVideo: (id, withShorts = false) =>
    request(`/api/admin/videos/${id}`,
      { method: "DELETE", params: withShorts ? { with_shorts: true } : {} }),
  deleteVideoFile: (id) => request(`/api/admin/videos/${id}/file`, { method: "DELETE" }),
  // 설명회 특강 카드와 영상 챕터
  lectures: () => request("/api/lectures"),
  videoChapters: (id) => request(`/api/admin/videos/${id}/chapters`),
  saveVideoChapters: (id, chapters) =>
    request(`/api/admin/videos/${id}/chapters`, { method: "PUT", body: { chapters } }),
  uploadVideoThumbnail: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/videos/thumbnail", { method: "POST", formData: fd });
  },
  // 영상은 수백 MB~기가라 "올리는 중…" 만 띄우면 멈춘 것과 구별이 안 된다.
  // fetch 는 업로드 진행률을 알려주지 않아서 이 요청만 XHR 을 쓴다.
  uploadVideoFile: (id, file, onProgress) => uploadWithProgress(
    `/api/admin/videos/${id}/file`, file, onProgress),
  sttStatus: () => request("/api/admin/stt-status"),
  matchShorts: (id) => request(`/api/admin/videos/${id}/match`, { method: "POST" }),
  matchAll: (id) => request(`/api/admin/videos/${id}/match-all`, { method: "POST" }),
  matchProgress: (id) => request(`/api/admin/videos/${id}/match-progress`),
  editMatch: (id, body) => request(`/api/admin/matches/${id}`, { method: "PUT", body }),
  confirmMatch: (id) => request(`/api/admin/matches/${id}/confirm`, { method: "POST" }),

  // ---------- 학교 홍보 인터뷰 (재생은 회원만) ----------
  interviews: (school_id, region) => request("/api/interviews", { params: { school_id, region } }),
  interview: (id) => request(`/api/interviews/${id}`),
  adminInterviews: () => request("/api/admin/interviews"),
  createInterview: (body) => request("/api/admin/interviews", { method: "POST", body }),
  updateInterview: (id, body) => request(`/api/admin/interviews/${id}`, { method: "PUT", body }),
  deleteInterview: (id) => request(`/api/admin/interviews/${id}`, { method: "DELETE" }),
  uploadInterviewThumbnail: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/admin/interviews/thumbnail", { method: "POST", formData: fd });
  },

  // ---------- 방문자 수 ----------
  visit: (visitor_id) => request("/api/visit", { method: "POST", body: { visitor_id } }),
  visitStats: () => request("/api/visit-stats"),
  adminVisitStats: () => request("/api/admin/visit-stats"),
  saveVisitBase: (base) => request("/api/admin/visit-stats", { method: "PUT", body: { base } }),

  // ---------- 학교 계정 발급 신청 ----------
  schoolRequestPrivacy: () => request("/api/privacy/school-account-request"),
  createSchoolRequest: (body) =>
    request("/api/school-account-requests", { method: "POST", body }),
  adminSchoolRequests: (status, level) =>
    request("/api/admin/school-account-requests", { params: { status, level } }),
  updateSchoolRequest: (id, body) =>
    request(`/api/admin/school-account-requests/${id}`, { method: "PATCH", body }),
  approveSchoolRequest: (id) =>
    request(`/api/admin/school-account-requests/${id}/approve`, { method: "POST" }),
  linkSchoolRequest: (id, school_id) =>
    request(`/api/admin/school-account-requests/${id}/link-school`,
      { method: "POST", params: { school_id } }),
  deleteSchoolRequest: (id) =>
    request(`/api/admin/school-account-requests/${id}`, { method: "DELETE" }),

  // ---------- 진학정보 (프리미엄) ----------
  schoolAdmission: (schoolId, params) =>
    request(`/api/schools/${schoolId}/admission`, { params }),
  admissionCompare: (ids) =>
    request("/api/admission/compare", { params: { ids: ids.join(",") } }),
  admissionInterest: (category, ids) =>
    request("/api/admission/interest", { params: { category, ids: ids.join(",") } }),
  admissionAccess: () => request("/api/school-admin/admission/access"),
  // department: 학과 이름. 비우면 학교 전체(학교 계정). 선생님은 서버가 담당 학과로 고정한다.
  admissionDashboard: (department) =>
    request("/api/school-admin/admission", { params: { department } }),
  saveAdmissionSettings: (body) =>
    request("/api/school-admin/admission/settings", { method: "PUT", body }),
  saveAdmissionDeptSettings: (department, visibility) =>
    request("/api/school-admin/admission/dept-settings", { method: "PUT", body: { department, visibility } }),
  saveAdmissionStat: (year, body, department) =>
    request(`/api/school-admin/admission/stats/${year}`, { method: "PUT", body, params: { department } }),
  deleteAdmissionStat: (year, department) =>
    request(`/api/school-admin/admission/stats/${year}`, { method: "DELETE", params: { department } }),
  admissionRecords: (year, department) =>
    request("/api/school-admin/admission/records", { params: { year, department } }),
  addAdmissionRecords: (rows, department) =>
    request("/api/school-admin/admission/records", { method: "POST", body: { rows }, params: { department } }),
  updateAdmissionRecord: (id, body, department) =>
    request(`/api/school-admin/admission/records/${id}`, { method: "PUT", body, params: { department } }),
  deleteAdmissionRecord: (id, department) =>
    request(`/api/school-admin/admission/records/${id}`, { method: "DELETE", params: { department } }),
  saveAdmissionEmployers: (items, department) =>
    request("/api/school-admin/admission/employers", { method: "PUT", body: { items }, params: { department } }),
  saveAdmissionEmployment: (year, items, department) =>
    request(`/api/school-admin/admission/employment/${year}`, { method: "PUT", body: { items }, params: { department } }),
  // 검사만(commit=false) → 확인 후 같은 파일로 확정(commit=true)
  importAdmission: (file, { commit = false, skipErrors = false, replace = false, department = "" } = {}) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/school-admin/admission/import", {
      method: "POST", formData: fd,
      params: { commit, skip_errors: skipErrors, replace, department },
    });
  },
  // 템플릿·내보내기는 Authorization 헤더가 필요해 blob 으로 받아 떨군다.
  downloadAdmissionFile: async (kind, format = "xlsx", department = "") => {
    const u = new URL(`/api/school-admin/admission/${kind}`, API_BASE);
    u.searchParams.set("format", format);
    if (department) u.searchParams.set("department", department);
    const res = await fetch(u, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error("내려받기에 실패했습니다.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const stamp = new Date().toISOString().slice(0, 10);
    a.download = kind === "template" ? `진학정보_템플릿.${format}`
      : `진학정보_${department ? `${department}_` : ""}${stamp}.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  // 학과 선생님 계정(학교 계정만). 새 계정이면 임시 비밀번호가 한 번만 온다.
  admissionTeachers: () => request("/api/school-admin/admission/teachers"),
  addAdmissionTeacher: (body) =>
    request("/api/school-admin/admission/teachers", { method: "POST", body }),
  updateAdmissionTeacher: (id, body) =>
    request(`/api/school-admin/admission/teachers/${id}`, { method: "PUT", body }),
  resetAdmissionTeacherPassword: (id) =>
    request(`/api/school-admin/admission/teachers/${id}/reset-password`, { method: "POST" }),
  revokeAdmissionTeacher: (id) =>
    request(`/api/school-admin/admission/teachers/${id}`, { method: "DELETE" }),

  // ── 대학 정보·순위(출처 확인분만 공개) · 진학 대학 카드 ───────────────
  universities: (params) => request("/api/universities", { params }),
  studentAdmissionLink: () => request("/api/student/admission-link"),
  university: (id, schoolId) =>
    request(`/api/universities/${id}`, { params: { school_id: schoolId } }),
  schoolAdmissionUniversities: (schoolId, year) =>
    request(`/api/schools/${schoolId}/admission/universities`, { params: { year } }),
  // 학교 계정
  searchUniversitiesForSchool: (params) => request("/api/school-admin/universities", { params }),
  requestUniversity: (body) =>
    request("/api/school-admin/university-requests", { method: "POST", body }),
  myUniversityRequests: () => request("/api/school-admin/university-requests"),
  // 관리자
  adminUniversities: (params) => request("/api/admin/universities", { params }),
  adminUniversity: (id) => request(`/api/admin/universities/${id}`),
  adminSimilarUniversities: (name, external_id) =>
    request("/api/admin/universities/similar", { params: { name, external_id } }),
  adminCreateUniversity: (body) => request("/api/admin/universities", { method: "POST", body }),
  adminUpdateUniversity: (id, body) =>
    request(`/api/admin/universities/${id}`, { method: "PUT", body }),
  adminUploadUniversityLogo: (id, file, meta) => {
    const fd = new FormData();
    fd.append("file", file);
    Object.entries(meta || {}).forEach(([k, v]) => fd.append(k, v ?? ""));
    return request(`/api/admin/universities/${id}/logo`, { method: "POST", formData: fd });
  },
  adminRemoveUniversityLogo: (id) =>
    request(`/api/admin/universities/${id}/logo`, { method: "DELETE" }),
  adminImportFile: (path, file, params) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(path, { method: "POST", formData: fd, params });
  },
  adminVerifyMetric: (id, verify_status) =>
    request(`/api/admin/university-metrics/${id}`, { method: "PUT", body: { verify_status } }),
  adminDeleteMetric: (id) => request(`/api/admin/university-metrics/${id}`, { method: "DELETE" }),
  adminRankingSources: () => request("/api/admin/ranking-sources"),
  adminSaveRankingSource: (id, body) => id
    ? request(`/api/admin/ranking-sources/${id}`, { method: "PUT", body })
    : request("/api/admin/ranking-sources", { method: "POST", body }),
  adminDeleteRankingSource: (id) => request(`/api/admin/ranking-sources/${id}`, { method: "DELETE" }),
  adminRankings: (params) => request("/api/admin/rankings", { params }),
  adminSaveRanking: (id, body) => id
    ? request(`/api/admin/rankings/${id}`, { method: "PUT", body })
    : request("/api/admin/rankings", { method: "POST", body }),
  adminPublishRanking: (id, body) =>
    request(`/api/admin/rankings/${id}/publish`, { method: "POST", body }),
  adminDeleteRanking: (id) => request(`/api/admin/rankings/${id}`, { method: "DELETE" }),
  adminUniversityRequests: (status) =>
    request("/api/admin/university-requests", { params: { status } }),
  adminDecideUniversityRequest: (id, body) =>
    request(`/api/admin/university-requests/${id}`, { method: "POST", body }),
  adminUniversitySync: () => request("/api/admin/university-sync"),
  adminRunUniversitySync: () => request("/api/admin/university-sync/run", { method: "POST" }),
  adminAdmissionReview: (q) => request("/api/admin/admission-review", { params: { q } }),
  adminAdmissionReviewDetail: (schoolId) => request(`/api/admin/admission-review/${schoolId}`),
  // UDJ 자체 대학 비교 평가(공식 순위 아님)
  evaluations: () => request("/api/evaluations"),
  evaluation: (id) => request(`/api/evaluations/${id}`),
  evaluationRankings: (id, params) => request(`/api/evaluations/${id}/rankings`, { params }),
  adminEvalModels: () => request("/api/admin/eval-models"),
  adminEvalModel: (id) => request(`/api/admin/eval-models/${id}`),
  adminCreateEvalModel: (body) => request("/api/admin/eval-models", { method: "POST", body }),
  adminSaveEvalModel: (id, body) => request(`/api/admin/eval-models/${id}`, { method: "PUT", body }),
  adminPublishEvalModel: (id) => request(`/api/admin/eval-models/${id}/publish`, { method: "POST" }),
  adminNewEvalVersion: (id) => request(`/api/admin/eval-models/${id}/new-version`, { method: "POST" }),
  adminArchiveEvalModel: (id) => request(`/api/admin/eval-models/${id}/archive`, { method: "POST" }),
  adminDeleteEvalModel: (id) => request(`/api/admin/eval-models/${id}`, { method: "DELETE" }),
  adminComputeEval: (id) => request(`/api/admin/eval-models/${id}/runs`, { method: "POST" }),
  adminEvalRun: (runId, params) => request(`/api/admin/eval-runs/${runId}`, { params }),
  adminPublishEvalRun: (runId, body) => request(`/api/admin/eval-runs/${runId}/publish`, { method: "POST", body }),
  adminHideEvalRun: (runId) => request(`/api/admin/eval-runs/${runId}/hide`, { method: "POST" }),
  adminEvalMetricCandidates: () => request("/api/admin/eval-metric-candidates"),
  adminExternalIds: (id) => request(`/api/admin/universities/${id}/external-ids`),
  adminAddExternalId: (id, body) => request(`/api/admin/universities/${id}/external-ids`, { method: "POST", body }),
  adminDeleteExternalId: (rowId) => request(`/api/admin/university-external-ids/${rowId}`, { method: "DELETE" }),
  // 대학알리미 공시 지표 API 연결
  adminMetricSources: () => request("/api/admin/metric-sources"),
  adminProbeMetricSource: (body) => request("/api/admin/metric-sources/probe", { method: "POST", body }),
  adminCreateMetricSource: (body) => request("/api/admin/metric-sources", { method: "POST", body }),
  adminUpdateMetricSource: (id, body) => request(`/api/admin/metric-sources/${id}`, { method: "PUT", body }),
  adminDeleteMetricSource: (id) => request(`/api/admin/metric-sources/${id}`, { method: "DELETE" }),
  adminSyncMetricSource: (id) => request(`/api/admin/metric-sources/${id}/sync`, { method: "POST" }),
  adminSetMetricYear: (svy_year) => request("/api/admin/metric-sources/set-year", { method: "POST", body: { svy_year } }),
  adminSyncAllMetricSources: (auto = false) => request(`/api/admin/metric-sources/sync-all${auto ? "?auto=true" : ""}`, { method: "POST" }),
  adminMetricGroups: () => request("/api/admin/metric-groups"),
  adminVerifyMetricGroup: (body) => request("/api/admin/metric-groups/verify", { method: "POST", body }),
  // 전국·권역 비교
  adminRegions: () => request("/api/admin/regions"),
  adminSaveRegions: (body) => request("/api/admin/regions", { method: "PUT", body }),
  adminRankingEditions: () => request("/api/admin/ranking-editions"),
  adminRankingPreview: (source_id, field_name, base_year) =>
    request("/api/admin/ranking-editions/preview", { params: { source_id, field_name, base_year } }),
  adminMetricRankSettings: () => request("/api/admin/metric-rank-settings"),
  adminSaveMetricRankSettings: (items) =>
    request("/api/admin/metric-rank-settings", { method: "PUT", body: { items } }),
  adminMetricRegionPreview: (params) => request("/api/admin/metric-region-preview", { params }),
  adminAdmissionHold: (schoolId, hold, reason) =>
    request(`/api/admin/admission-review/${schoolId}/hold`, { method: "POST", body: { hold, reason } }),

  uploadHeroImage: async (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/school-admin/hero-image", { method: "POST", formData: fd });
  },
  createAdminNotice: (body) => request("/api/admin/notices", { method: "POST", body }),
  deleteAdminNotice: (id) => request(`/api/admin/notices/${id}`, { method: "DELETE" }),

  terms: () => request("/api/terms"),
  refundPolicy: () => request("/api/refund-policy"),
  myAccount: () => request("/api/me"),
  updateMyAccount: (body) => request("/api/me", { method: "PUT", body }),
  changePhone: (current_password, new_phone, phone_verification_token) =>
    request("/api/me/change-phone", {
      method: "POST",
      body: { current_password, new_phone, phone_verification_token },
    }),
  sendEmailChangeCode: (current_password, new_email) =>
    request("/api/me/email-change/send", { method: "POST", body: { current_password, new_email } }),
  confirmEmailChange: (code) =>
    request("/api/me/email-change/confirm", { method: "POST", body: { code } }),
  deleteMyAccount: (password) =>
    request("/api/auth/me", { method: "DELETE", body: { password }, keepTokenOn401: true }),
};

export const PLAN_LABEL = {
  free: "무료",
  basic: "베이직",
  premium: "프리미엄",
};

export const ROLE_LABEL = {
  student: "학생",
  teacher: "선생님",
  school: "학교",
  admin: "관리자",
};
