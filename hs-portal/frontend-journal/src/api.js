// 기록해 자체 백엔드(diary-backend)를 쓴다 — UDJ(본 사이트)와는 서버·DB가
// 분리된 별도 서비스다. 계정만 UDJ 것을 그대로 쓰므로(로그인 시 diary-backend가
// UDJ에 확인 후 자기 토큰을 발급), 도메인이 달라 localStorage가 공유되지 않는
// 이 앱에서 따로 로그인한다.
const TOKEN_KEY = "udj_journal_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

// UDJ 주소. 휴대폰 인증처럼 계정 관련 기능은 UDJ 것을 그대로 쓴다.
export const UDJ = "https://udjschool.ggm.kr";

async function request(path, { method = "GET", body, params, base, noAuth } = {}) {
  const url = new URL(path, base || window.location.origin);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
    }
  }

  const headers = {};
  // 공유 링크 화면은 로그인하지 않은 사람도 연다. 토큰을 붙이면
  // 만료된 토큰 때문에 오히려 401 이 날 수 있어 아예 보내지 않는다.
  const token = noAuth ? null : getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers["Content-Type"] = "application/json";

  const res = await fetch(url, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });

  if (res.status === 204) return null;

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    // 402 는 구독이 필요하다는 뜻. 화면에서 결제 안내로 보낸다.
    const err = new Error(detailOf(data) || `요청에 실패했습니다 (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// 받은 파일을 기기에 저장한다.
// 아이패드·아이폰 사파리는 a.click() 뒤에 내려받기를 늦게 시작해서, 바로
// URL.revokeObjectURL 하면 아무 일도 안 일어난다(2026-11-19 아이패드 신고).
// 링크를 문서에 붙여 누르고, 주소는 1분 뒤에 푼다.
export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.rel = "noopener";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 60000);
}

// 파일로 내려받기. 서버가 정해준 파일 이름을 그대로 쓴다.
async function downloadPdf(path, fallbackName) {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) {
    const d = await res.json().catch(() => null);
    throw new Error(d?.detail || "파일을 받지 못했습니다.");
  }
  const disp = res.headers.get("content-disposition") || "";
  const m = disp.match(/filename\*=UTF-8''([^;]+)/);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  saveBlob(await res.blob(), name);
}

function detailOf(data) {
  if (!data) return "";
  const d = data.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) return d[0].msg || "";
  return "";
}

export const api = {
  // 인증
  // 계정 — 원본은 UDJ 에 있고, 이 화면은 창구 역할만 한다
  login: (email, password) =>
    request("/api/auth/login", { method: "POST", body: { email, password } }),
  signup: (body) => request("/api/auth/signup", { method: "POST", body }),
  me: () => request("/api/auth/me"),
  // 담당 학급은 기록해에만 둔다. UDJ 로 보내지 않는다.
  updateMyClass: (body) => request("/api/me/class", { method: "PATCH", body }),
  updateMe: (body) => request("/api/me", { method: "PATCH", body }),
  changePassword: (current_password, new_password) =>
    request("/api/me/change-password", { method: "POST",
      body: { current_password, new_password } }),
  deleteMe: (password) => request("/api/me", { method: "DELETE", body: { password } }),

  // UDJ 의 휴대폰 인증을 그대로 쓴다 (가입 화면에서 사용)
  udjVerifyConfig: () => request("/api/verify-config", { base: UDJ }),
  udjSendCode: (body) => request("/api/phone/send-code", { method: "POST", body, base: UDJ }),
  udjVerifyCode: (body) => request("/api/phone/verify-code", { method: "POST", body, base: UDJ }),

  // 학교생활일지 · 수업일지
  journalMeta: () => request("/api/journal-meta"),
  // kind: "" | "all" | "class" | "school" — 서버에서 수업일지·학교생활일지를 가른다
  journals: (kind = "") => request("/api/journals", { params: { kind } }),
  journal: (id) => request(`/api/journals/${id}`),
  createJournal: (body) => request("/api/journals", { method: "POST", body }),
  updateJournal: (id, body) => request(`/api/journals/${id}`, { method: "PUT", body }),
  deleteJournal: (id) => request(`/api/journals/${id}`, { method: "DELETE" }),
  submitJournal: (id) => request(`/api/journals/${id}/submit`, { method: "POST" }),
  journalSubjects: () => request("/api/journal-subjects"),

  // 내 정보 화면은 /api/auth/me 를 쓴다(소속이 최신으로 갱신된다)
  schoolProfile: () => request("/api/auth/me"),
  setSchoolProfile: (params) => request("/api/me", { method: "PATCH", body: params }),

  // ── AI 기능 ──────────────────────────────────────────
  // 무거운 일은 서버가 뒤에서 처리한다. 맡긴 뒤 결과를 물어본다.
  aiStatus: () => request("/api/ai/status"),
  setAiConsent: (agreed) =>
    request("/api/ai/consent", { method: "POST", body: { agreed } }),
  analyzeJournal: (journalId) =>
    request(`/api/journals/${journalId}/analyze`, { method: "POST" }),
  aiJob: (jobId) => request(`/api/ai/jobs/${jobId}`),
  // extra: { job_category, topic, answers:[{question, answer}] }
  generateEssay: (question, journal_ids, character_limit, extra = {}) =>
    request("/api/cover-letters/generate", {
      method: "POST", body: { question, journal_ids, character_limit, ...extra },
    }),
  // 지원동기·입사 후 목표를 쓰기 전에 답할 질문(1~2학년 기록 기반)
  motiveQuestions: (topic, job_category) =>
    request("/api/cover-letters/motive-questions", {
      method: "POST", body: { topic, job_category },
    }),
  verifyEssay: (draft, journal_ids) =>
    request("/api/cover-letters/verify", {
      method: "POST", body: { draft, journal_ids },
    }),

  // 맡긴 일이 끝날 때까지 기다린다. 화면이 얼어붙지 않도록
  // 잠깐씩 쉬며 물어본다.
  //
  // onTick(elapsedSec, job) 의 job.queue_position 은 대기 중일 때만 있고,
  // 몇 명이 이 요청보다 앞에서 기다리는지 알려준다(처리가 시작되면 사라짐)
  // — 사람이 몰리는 시간대에 "멈춘 것 아닌가" 하는 불안을 줄이는 용도.
  waitAiJob: async (jobId, { onTick, timeoutMs = 180000 } = {}) => {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      const r = await request(`/api/ai/jobs/${jobId}`);
      if (r.status === "done") return r.result;
      if (r.status === "failed") throw new Error(r.error || "처리하지 못했습니다.");
      onTick?.(Math.round((Date.now() - started) / 1000), r);
      await new Promise((s) => setTimeout(s, 2000));
    }
    throw new Error("시간이 오래 걸려 멈췄습니다. 잠시 뒤에 다시 시도해주세요.");
  },

  polishCoverLetter: (text) =>
    request("/api/cover-letters/polish", { method: "POST", body: { text } }),
  spellcheck: (fields) => request("/api/spellcheck", { method: "POST", body: { fields } }),
  // AI 사용 도우미 · 일지 칸 안내(2026-10-24). 칸 안내·자주 묻는 질문은 AI 를 부르지 않는다.
  helpGuides: () => request("/api/help/guides", { noAuth: true }),
  helpStatus: (page) => request("/api/help/status", { params: { page } }),
  helpChat: (body) => request("/api/help/chat", { method: "POST", body }),
  helpAssist: (body) => request("/api/help/assist", { method: "POST", body }),
  // AI 회고 도우미(2026-10-27). 초안만 돌려주고 저장하지 않는다.
  helpReflect: (body) => request("/api/help/reflect", { method: "POST", body }),
  helpReflectDraft: (body) => request("/api/help/reflect/draft", { method: "POST", body }),
  helpReviewWeek: (body) => request("/api/help/review-week", { method: "POST", body }),
  // 하루 일기(2026-10-31). 보기·지우기·타임라인은 AI 를 부르지 않는다.
  diaryDays: (days = 30) => request("/api/diary-days", { params: { days } }),
  makeDailyDiary: (date) => request("/api/daily-diaries", { method: "POST", body: { date } }),
  dailyDiaries: () => request("/api/daily-diaries", { params: { limit: 100 } }),
  dailyDiary: (id) => request(`/api/daily-diaries/${id}`),
  deleteDailyDiary: (id) => request(`/api/daily-diaries/${id}`, { method: "DELETE" }),
  // NCS 직업기초능력 해시태그(2026-10-31) — 서버가 글 속 낱말로 계산한다(AI 아님).
  ncsPreview: (body) => request("/api/ncs/preview", { method: "POST", body }),
  ncsSummary: () => request("/api/ncs/summary"),
  // 기록해 영상(2026-10-31). 무료는 누구나, 유료는 이용권 구매자만(서버가 거른다).
  videos: () => request("/api/videos"),
  video: (id) => request(`/api/videos/${id}`),
  adminVideos: () => request("/api/admin/videos"),
  adminCreateVideo: (body) => request("/api/admin/videos", { method: "POST", body }),
  adminSaveVideo: (id, body) => request(`/api/admin/videos/${id}`, { method: "PUT", body }),
  adminDeleteVideo: (id) => request(`/api/admin/videos/${id}`, { method: "DELETE" }),
  diaryTimeline: (months = 3) => request("/api/daily-diaries/timeline", { params: { months } }),
  sendEmailChangeCode: (current_password, new_email) =>
    request("/api/me/email-change/send", { method: "POST", body: { current_password, new_email } }),
  confirmEmailChange: (code) =>
    request("/api/me/email-change/confirm", { method: "POST", body: { code } }),
  // 일지 활용 동의(동의서를 낸 학생 일지만 가려서 내려받기)
  journalConsents: () => request("/api/admin/journal-consents"),
  // 선생님·학교 → 개발사 건의·문의 (2026-11-21)
  myInquiries: () => request("/api/inquiries/mine"),
  createInquiry: (body) => request("/api/inquiries", { method: "POST", body }),
  // 누구나 '문의하기'(2026-11-29). 로그인했으면 이름·메일을 미리 채운다.
  contactForm: () => request("/api/contact/form"),
  sendContact: (body) => request("/api/contact", { method: "POST", body }),
  adminInquiries: (status) => request("/api/admin/inquiries", { params: status ? { status } : {} }),
  replyInquiry: (id, reply) => request(`/api/admin/inquiries/${id}/reply`, { method: "POST", body: { reply } }),
  setInquiryStatus: (id, status) => request(`/api/admin/inquiries/${id}`, { method: "PATCH", body: { status } }),
  saveInquirySettings: (emails) => request("/api/admin/inquiry-settings", { method: "PUT", body: { emails } }),
  // 전국·지역 익명 게시판(학생) · 운영자 관리 (2026-11-23)
  communityBoards: () => request("/api/community/boards"),
  communityPosts: (params) => request("/api/community/posts", { params }),
  communityPost: (id) => request(`/api/community/posts/${id}`),
  createCommunityPost: (body) => request("/api/community/posts", { method: "POST", body }),
  editCommunityPost: (id, body) => request(`/api/community/posts/${id}`, { method: "PUT", body }),
  deleteCommunityPost: (id) => request(`/api/community/posts/${id}`, { method: "DELETE" }),
  likeCommunityPost: (id) => request(`/api/community/posts/${id}/like`, { method: "POST" }),
  addCommunityComment: (id, body, parentId) => request(`/api/community/posts/${id}/comments`, { method: "POST", body: { body, parent_id: parentId || null } }),
  communityHome: () => request("/api/community/home"),
  communityRanking: (period) => request("/api/community/ranking", { params: { period } }),
  scrapCommunityPost: (id) => request(`/api/community/posts/${id}/scrap`, { method: "POST" }),
  likeCommunityComment: (id) => request(`/api/community/comments/${id}/like`, { method: "POST" }),
  deleteCommunityComment: (id) => request(`/api/community/comments/${id}`, { method: "DELETE" }),
  reportCommunity: (body) => request("/api/community/report", { method: "POST", body }),
  blockCommunity: (body) => request("/api/community/block", { method: "POST", body }),
  clearCommunityBlocks: () => request("/api/community/blocks", { method: "DELETE" }),
  communityAlerts: () => request("/api/community/alerts"),
  readCommunityAlerts: () => request("/api/community/alerts/read", { method: "POST" }),
  communityNotify: (notify) => request("/api/community/settings", { method: "PUT", body: { notify } }),
  adminCommunityBoards: () => request("/api/admin/community/boards"),
  adminCommunityPosts: (params) => request("/api/admin/community/posts", { params }),
  adminCommunityPost: (id) => request(`/api/admin/community/posts/${id}`),
  adminCommunityDeletePost: (id) => request(`/api/admin/community/posts/${id}`, { method: "DELETE" }),
  adminCommunityRestorePost: (id) => request(`/api/admin/community/posts/${id}/restore`, { method: "POST" }),
  adminCommunityDeleteComment: (id) => request(`/api/admin/community/comments/${id}`, { method: "DELETE" }),
  adminCommunityRestoreComment: (id) => request(`/api/admin/community/comments/${id}/restore`, { method: "POST" }),
  adminCommunitySettings: (body) => request("/api/admin/community/settings", { method: "PUT", body }),
  journalConsentCandidates: (q) => request("/api/admin/journal-consents/candidates", { params: { q } }),
  createJournalConsent: (body) => request("/api/admin/journal-consents", { method: "POST", body }),
  updateJournalConsent: (id, body) => request(`/api/admin/journal-consents/${id}`, { method: "PATCH", body }),
  revokeJournalConsent: (id, note) =>
    request(`/api/admin/journal-consents/${id}/revoke`, { method: "POST", body: { note } }),
  journalConsentJournals: (id) => request(`/api/admin/journal-consents/${id}/journals`),
  downloadJournalConsents: (ids) =>
    downloadPdf(`/api/admin/journal-consents/export?ids=${encodeURIComponent(ids.join(","))}`, "기록해_일지활용.zip"),
  adminHelp: () => request("/api/admin/help"),
  adminHelpSave: (body) => request("/api/admin/help", { method: "PUT", body }),

  notificationsSummary: () => request("/api/notifications/summary"),

  // 기록해 공지사항(UDJ 공지와 별개)
  notices: (params) => request("/api/notices", { params }),
  notice: (id) => request(`/api/notices/${id}`),
  adminNotices: () => request("/api/admin/notices"),
  createAdminNotice: (body) => request("/api/admin/notices", { method: "POST", body }),
  updateAdminNotice: (id, body) => request(`/api/admin/notices/${id}`, { method: "PUT", body }),
  publishAdminNotice: (id) => request(`/api/admin/notices/${id}/publish`, { method: "POST" }),
  unpublishAdminNotice: (id) => request(`/api/admin/notices/${id}/unpublish`, { method: "POST" }),
  deleteAdminNotice: (id) => request(`/api/admin/notices/${id}`, { method: "DELETE" }),
  previewAdminNotice: (body) => request("/api/admin/notices/preview", { method: "POST", body }),
  adminNoticeLogs: (id) => request(`/api/admin/notices/${id}/logs`),
  retryFailedNotice: (id) => request(`/api/admin/notices/${id}/retry-failed`, { method: "POST" }),
  retryNotificationLog: (id) => request(`/api/admin/notification-logs/${id}/retry`, { method: "POST" }),
  schoolNoticeSettings: () => request("/api/school/notification-settings"),
  saveSchoolNoticeSettings: (body) => request("/api/school/notification-settings", { method: "PUT", body }),

  // 구독
  subscription: () => request("/api/subscription/me"),
  trialStatus: () => request("/api/subscription/trial-status"),
  adminTrialStats: (params) => request("/api/admin/trial/stats", { params }),
  adminTrialUsers: (params) => request("/api/admin/trial/users", { params }),
  adminEditTrial: (id, body) => request(`/api/admin/trial/users/${id}`, { method: "PUT", body }),

  // 학교 좌석 (결제 주체가 학교로 바뀌었다). product 는 "essay"(자기소개서) 뿐이다 —
  // 연구는 별도 서비스로 옮겨 갔다.
  schoolDashboard: () => request("/api/school/dashboard"),
  schoolSeats: (product = "essay") => request("/api/school/seats", { params: { product } }),
  schoolStudents: (params) => request("/api/school/students", { params }),
  seatQuote: (seats) => request("/api/school/seat-quote", { params: { seats } }),
  assignSeats: (user_ids, product = "essay") =>
    request("/api/school/seats/assign", { method: "POST", body: { user_ids, product } }),
  revokeSeats: (user_ids, product = "essay") =>
    request("/api/school/seats/revoke", { method: "POST", body: { user_ids, product } }),
  resetSubscriptions: (confirm) =>
    request("/api/admin/reset-subscriptions", { method: "POST", body: { confirm } }),
  seatCodes: (product = "essay") => request("/api/school/seat-codes", { params: { product } }),
  // 학급 정보를 함께 담는다. 학생이 이 코드를 넣으면 그대로 배정된다.
  createSeatCode: (max_uses, label, extra = {}) =>
    request("/api/school/seat-codes", {
      method: "POST", body: { max_uses, label, ...extra },
    }),
  // 코드 고치기·지우기(2026-11-22). 지우기는 아무도 등록 안 한 코드만
  updateSeatCode: (id, body) => request(`/api/school/seat-codes/${id}`, { method: "PATCH", body }),
  deleteSeatCode: (id) => request(`/api/school/seat-codes/${id}`, { method: "DELETE" }),
  toggleSeatCode: (id) =>
    request(`/api/school/seat-codes/${id}/toggle`, { method: "POST" }),
  // 개인 구매 · 학년
  setMyGrade: (grade, school_level = "high") =>
    request("/api/me/grade", { method: "PUT", body: { grade, school_level } }),
  createPersonalOrder: (body) => request("/api/personal/orders", { method: "POST", body }),
  confirmPersonalCard: (payment_key, order_id, amount) =>
    request("/api/personal/orders/confirm", { method: "POST", body: { payment_key, order_id, amount } }),
  failPersonalCard: (orderId) =>
    request(`/api/personal/orders/${encodeURIComponent(orderId)}/fail`, { method: "POST" }),
  myPersonalOrders: () => request("/api/personal/orders"),
  // 메일의 결제 링크(2026-11-22): 로그인 없이 그 계정의 결제 화면만. 일반 결제 화면과 같은 이름의 함수를 준다.
  payLink: (t) => {
    const p = `/api/pay-link/${encodeURIComponent(t)}`;
    return {
      subscription: () => request(p, { noAuth: true }),
      myPersonalOrders: () => request(`${p}/orders`, { noAuth: true }),
      createPersonalOrder: (body) => request(`${p}/orders`, { method: "POST", body, noAuth: true }),
      cancelPersonalOrder: (id) => request(`${p}/orders/${id}/cancel`, { method: "POST", noAuth: true }),
      confirmPersonalCard: (payment_key, order_id, amount) =>
        request(`${p}/orders/confirm`, { method: "POST", body: { payment_key, order_id, amount }, noAuth: true }),
      failPersonalCard: (orderId) =>
        request(`${p}/orders/${encodeURIComponent(orderId)}/fail`, { method: "POST", noAuth: true }),
    };
  },
  cancelPersonalOrder: (id) => request(`/api/personal/orders/${id}/cancel`, { method: "POST" }),
  adminPersonalOrders: (status = "") => request("/api/admin/personal-orders", { params: { status } }),
  approvePersonalOrder: (id) => request(`/api/admin/personal-orders/${id}/approve`, { method: "POST" }),
  rejectPersonalOrder: (id, note) =>
    request(`/api/admin/personal-orders/${id}/reject`, { method: "POST", body: { note } }),
  refundQuote: (id) => request(`/api/admin/personal-orders/${id}/refund-quote`),
  refundPersonalOrder: (id, amount, reason) =>
    request(`/api/admin/personal-orders/${id}/refund`, { method: "POST", body: { amount, reason } }),
  // pick: 학교 전체 코드일 때 학생이 고른 { department, grade, class_no }(2026-11-22)
  redeemSeatCode: (code, student_no, pick = {}) =>
    request("/api/seat-codes/redeem", {
      method: "POST",
      body: {
        code, ...(student_no ? { student_no } : {}),
        ...Object.fromEntries(Object.entries(pick).filter(([, v]) => v)),
      },
    }),
  // 학교 전체 코드면 학과를 고르게(2026-11-22) — { needs_department, departments, current }
  checkSeatCode: (code) => request("/api/seat-codes/check", { method: "POST", body: { code } }),
  seatOrders: () => request("/api/school/seat-orders"),
  createSeatOrder: (body) =>
    request("/api/school/seat-orders", { method: "POST", body }),
  cancelSeatOrder: (id) =>
    request(`/api/school/seat-orders/${id}/cancel`, { method: "POST" }),
  adminSeatOrders: (status = "") =>
    request("/api/admin/seat-orders", { params: { status } }),
  approveSeatOrder: (id, seats, note = "") =>
    request(`/api/admin/seat-orders/${id}/approve`, { method: "POST", body: { seats, note } }),
  confirmSeatDeposit: (id) =>
    request(`/api/admin/seat-orders/${id}/confirm-deposit`, { method: "POST" }),
  rejectSeatOrder: (id, note = "") =>
    request(`/api/admin/seat-orders/${id}/reject`, { method: "POST", body: { note } }),
  // 로그인 전에도 볼 수 있어야 하는 규정이다.
  refundPolicy: () => request("/api/refund-policy", { noAuth: true }),
  personalPlans: () => request("/api/personal/plans", { noAuth: true }),
  // 학교 단체 도입 신청(로그인 없이, '서비스 금액' 화면)
  schoolAdoption: (body) => request("/api/school-adoption", { method: "POST", body, noAuth: true }),

  // 자기소개서 (구독 필요)
  coverLetterMaterials: (topic, job) =>
    request("/api/cover-letters/materials", { params: { topic, job } }),
  reviewCoverLetter: (fields, limit) =>
    request("/api/cover-letters/review", { method: "POST", body: { fields, limit } }),
  coverLetters: () => request("/api/cover-letters"),
  // 내 기록 내려받기(2026-11-22) — 이용권 없이도 본인 기록 목록·일지 한 파일
  myRecords: () => request("/api/my-records"),
  // 졸업 때 모두 한꺼번에(2026-11-27): 일지·하루 일기·자소서·면접 질문을 zip 하나로
  downloadAllMyRecords: (fmt = "both") => downloadPdf(`/api/my-records/all?fmt=${fmt}`, "기록해 내 기록 전체.zip"),
  downloadMyJournals: (fmt, kind = "all") =>
    downloadPdf(`/api/my-records/journals?fmt=${fmt}&kind=${kind}`, `내 일지.${fmt}`),
  // 파일로 내려받기. 브라우저가 저장하도록 blob 으로 받는다.
  downloadCoverLetter: async (id, fmt) => {
    const res = await fetch(`/api/cover-letters/${id}/download?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) {
      const d = await res.json().catch(() => null);
      throw new Error(d?.detail || "파일을 받지 못했습니다.");
    }
    // 서버가 정해준 파일 이름을 그대로 쓴다.
    const disp = res.headers.get("content-disposition") || "";
    const m = disp.match(/filename\*=UTF-8''([^;]+)/);
    const name = m ? decodeURIComponent(m[1]) : `자기소개서.${fmt}`;
    saveBlob(await res.blob(), name);
  },
  // 예상 면접 질문 30개(2026-11). 저장된 자소서로 만들고, 만들 때마다 모두 남는다.
  interviewQuestions: (letterId) => request(`/api/cover-letters/${letterId}/interview-questions`),
  makeInterviewQuestions: (letterId) =>
    request(`/api/cover-letters/${letterId}/interview-questions`, { method: "POST" }),
  deleteInterviewQuestions: (setId) =>
    request(`/api/interview-questions/${setId}`, { method: "DELETE" }),
  downloadInterviewQuestions: async (setId, fmt) => {
    const res = await fetch(`/api/interview-questions/${setId}/download?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) {
      const d = await res.json().catch(() => null);
      throw new Error(d?.detail || "파일을 받지 못했습니다.");
    }
    const disp = res.headers.get("content-disposition") || "";
    const m = disp.match(/filename\*=UTF-8''([^;]+)/);
    const name = m ? decodeURIComponent(m[1]) : `면접질문.${fmt}`;
    saveBlob(await res.blob(), name);
  },
  coverLetter: (id) => request(`/api/cover-letters/${id}`),
  createCoverLetter: (body) => request("/api/cover-letters", { method: "POST", body }),
  updateCoverLetter: (id, body) =>
    request(`/api/cover-letters/${id}`, { method: "PUT", body }),
  deleteCoverLetter: (id) => request(`/api/cover-letters/${id}`, { method: "DELETE" }),

  // 교사
  // 관리자
  adminStats: () => request("/api/admin/stats"),
  adminSettings: () => request("/api/admin/settings"),
  saveAdminSettings: (body) => request("/api/admin/settings", { method: "PUT", body }),
  matchDeposits: (body) =>
    request("/api/admin/match-deposits", { method: "POST", body }),
  // 파일 업로드는 JSON 이 아니라 FormData 로 보낸다.
  parseStatement: async (file, password = "") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("password", password);
    const res = await fetch("/api/admin/parse-statement", {
      method: "POST",
      headers: { Authorization: `Bearer ${getToken()}` },
      body: fd,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(data?.detail || "파일을 읽지 못했습니다.");
    return data;
  },
  unmatchedDeposits: (status = "open") =>
    request("/api/admin/unmatched", { params: { status } }),
  rematchUnmatched: (autoApprove = false) =>
    request("/api/admin/unmatched/rematch", {
      method: "POST", params: { auto_approve: autoApprove },
    }),
  resolveUnmatched: (id, body) =>
    request(`/api/admin/unmatched/${id}/resolve`, { method: "POST", body }),
  auditLogs: (params) => request("/api/admin/audit-logs", { params }),

  // 공유 링크
  createShare: (id) => request(`/api/journals/${id}/share`, { method: "POST" }),
  revokeShare: (id) => request(`/api/journals/${id}/share`, { method: "DELETE" }),
  // 로그인 없이 여는 화면이라 토큰을 붙이지 않는다.
  sharedJournal: (token) => request(`/api/share/${token}`, { noAuth: true }),

  // 선생님 피드백
  writeFeedback: (id, text, schoolId) =>
    request(`/api/teacher/journals/${id}/feedback`, {
      method: "POST",
      body: { text },
      params: schoolId ? { school_id: schoolId } : undefined,
    }),

  teacherJournals: (params) => request("/api/teacher/journals", { params }),
  teacherJournal: (id, schoolId) =>
    request(`/api/teacher/journals/${id}`, { params: { school_id: schoolId } }),
  teacherStudents: (params) => request("/api/teacher/students", { params }),
  teacherDashboard: (period = "week") => request("/api/teacher/dashboard", { params: { period } }),

  // 재학생 인증(선생님). 예전엔 UDJ 선생님 화면에서 했다 — 원본은 여전히 UDJ 라 그대로 전달한다
  verifyStudents: (scope = "mine") => request("/api/teacher/verify/students", { params: { scope } }),
  verifyRequests: () => request("/api/teacher/verify/requests"),
  verifySearch: (q) => request("/api/teacher/verify/search", { params: { q } }),
  verifyRegister: (user_id, class_name = "") =>
    request("/api/teacher/verify/students", { method: "POST", body: { user_id, class_name } }),
  verifyApprove: (id, class_name = "") =>
    request(`/api/teacher/verify/requests/${id}/approve`, { method: "POST", body: { class_name } }),
  verifyReject: (id) =>
    request(`/api/teacher/verify/requests/${id}/reject`, { method: "POST", body: {} }),
  verifyUnregister: (udjUserId) =>
    request(`/api/teacher/verify/students/${udjUserId}`, { method: "DELETE" }),

  // 담당 과목 (담당 학급은 여전히 class_name 하나뿐, 여기서 다루지 않는다)
  schoolTeachers: () => request("/api/school/teachers"),
  // 엑셀로 선생님 권한 + 담당 과목 한꺼번에(2026-12-01). dryRun 이면 미리보기만.
  teacherSubjectTemplate: () =>
    downloadPdf("/api/school/teacher-subjects/template", "기록해_선생님_담당과목_양식.xlsx"),
  importTeacherSubjects: async (file, dryRun) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("dry_run", dryRun ? "1" : "0");
    const res = await fetch("/api/school/teacher-subjects/import", {
      method: "POST",
      headers: { Authorization: `Bearer ${getToken()}` },
      body: fd,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(detailOf(data) || "파일을 읽지 못했습니다.");
    return data;
  },
  mySubjects: () => request("/api/teacher/my-subjects"),
  teacherSubjects: (teacherId) => request(`/api/school/teachers/${teacherId}/subjects`),
  addTeacherSubject: (teacherId, subject_id) =>
    request(`/api/school/teachers/${teacherId}/subjects`, {
      method: "POST", body: { subject_id },
    }),
  removeTeacherSubject: (teacherId, assignmentId) =>
    request(`/api/school/teachers/${teacherId}/subjects/${assignmentId}`, { method: "DELETE" }),

  // 선생님 계정(검색·권한부여·해제) — 계정 원본은 UDJ 뿐이라 매 요청을 그대로 전달만 한다
  teacherAccounts: () => request("/api/school/teacher-accounts"),
  searchTeacherAccounts: (q) => request("/api/school/teacher-accounts/search", { params: { q } }),
  grantTeacherAccount: (user_id, class_name = "") =>
    request("/api/school/teacher-accounts/grant", { method: "POST", body: { user_id, class_name } }),
  updateTeacherAccount: (id, body) =>
    request(`/api/school/teacher-accounts/${id}`, { method: "PUT", body }),
  revokeTeacherAccount: (id) =>
    request(`/api/school/teacher-accounts/${id}`, { method: "DELETE" }),

  // 학과 계열
  deptFields: () => request("/api/dept-fields"),

  // 포트폴리오
  portfolios: () => request("/api/portfolios"),
  portfolio: (id) => request(`/api/portfolios/${id}`),
  createPortfolio: (body) => request("/api/portfolios", { method: "POST", body }),
  updatePortfolio: (id, body) => request(`/api/portfolios/${id}`, { method: "PUT", body }),
  deletePortfolio: (id) => request(`/api/portfolios/${id}`, { method: "DELETE" }),
  duplicatePortfolio: (id) => request(`/api/portfolios/${id}/duplicate`, { method: "POST" }),
  sharePortfolio: (id) => request(`/api/portfolios/${id}/share`, { method: "POST" }),
  unsharePortfolio: (id) => request(`/api/portfolios/${id}/share`, { method: "DELETE" }),
  sharedPortfolio: (token) => request(`/api/portfolio-share/${token}`, { noAuth: true }),

  createPage: (portfolioId, title) =>
    request(`/api/portfolios/${portfolioId}/pages`, { method: "POST", body: { title } }),
  updatePage: (id, title) => request(`/api/portfolio-pages/${id}`, { method: "PUT", body: { title } }),
  deletePage: (id) => request(`/api/portfolio-pages/${id}`, { method: "DELETE" }),
  duplicatePage: (id) => request(`/api/portfolio-pages/${id}/duplicate`, { method: "POST" }),
  movePage: (id, direction) =>
    request(`/api/portfolio-pages/${id}/move`, { method: "POST", body: { direction } }),

  createBlock: (pageId, block_type, content = {}, style = {}) =>
    request(`/api/portfolio-pages/${pageId}/blocks`, {
      method: "POST", body: { block_type, content, style },
    }),
  updateBlock: (id, block_type, content = {}, style = {}) =>
    request(`/api/portfolio-blocks/${id}`, {
      method: "PUT", body: { block_type, content, style },
    }),
  deleteBlock: (id) => request(`/api/portfolio-blocks/${id}`, { method: "DELETE" }),
  duplicateBlock: (id) => request(`/api/portfolio-blocks/${id}/duplicate`, { method: "POST" }),
  moveBlock: (id, direction) =>
    request(`/api/portfolio-blocks/${id}/move`, { method: "POST", body: { direction } }),

  // 사진 — 파일 업로드라 FormData로 보낸다
  uploadPortfolioImage: async (portfolioId, file, { pageId, title } = {}) => {
    const fd = new FormData();
    fd.append("portfolio_id", portfolioId);
    if (pageId) fd.append("page_id", pageId);
    fd.append("title", title || "");
    fd.append("file", file);
    const res = await fetch("/api/portfolio-images", {
      method: "POST",
      headers: { Authorization: `Bearer ${getToken()}` },
      body: fd,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(data?.detail || "사진을 올리지 못했습니다.");
    return data;
  },
  updatePortfolioImage: (id, body) =>
    request(`/api/portfolio-images/${id}`, { method: "PUT", body }),
  // <img src> 태그는 Authorization 헤더를 못 붙인다. 그래서 화면에 보여줄
  // 때는 직접 fetch로 받아 blob 주소를 만들어 쓴다(공유 화면은 로그인이
  // 아예 없어도 서버가 허용하므로 이 함수를 쓸 필요가 없다).
  loadPortfolioImageUrl: async (url) => {
    const res = await fetch(url, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error("사진을 불러오지 못했습니다.");
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },
  deletePortfolioImage: (id) => request(`/api/portfolio-images/${id}`, { method: "DELETE" }),
  requestImageCaption: (id) =>
    request(`/api/portfolio-images/${id}/caption`, { method: "POST" }),

  // 테마 추천 · 포트폴리오 생성 · 경험 · 첨삭 (전부 AI 큐를 거치므로 waitAiJob과 함께 쓴다)
  requestThemeRecommend: () =>
    request("/api/portfolio-theme-recommendations", { method: "POST" }),
  cachedThemeRecommendations: () => request("/api/portfolio-theme-recommendations"),
  requestPortfolioGenerate: (theme_type, purpose, journal_ids = []) =>
    request("/api/portfolios/generate", { method: "POST",
      body: { theme_type, purpose, journal_ids } }),
  requestProofread: (text, action) =>
    request("/api/portfolio-text/proofread", { method: "POST", body: { text, action } }),

  experiences: () => request("/api/experiences"),
  experienceSources: (id) => request(`/api/experiences/${id}/sources`),
  createExperience: (body) => request("/api/experiences", { method: "POST", body }),
  updateExperience: (id, body) => request(`/api/experiences/${id}`, { method: "PUT", body }),
  deleteExperience: (id) => request(`/api/experiences/${id}`, { method: "DELETE" }),
  requestExperienceExtract: (journal_id) =>
    request("/api/experiences/extract", { method: "POST", body: { journal_id } }),
};

/** 영상 파일 조각 하나 올리기(관리자). nginx 가 요청 하나를 12MB 로 막아 8MB 씩 나눠 보낸다. */
export async function uploadVideoChunk(id, index, total, filename, blob) {
  const fd = new FormData();
  fd.append("index", String(index));
  fd.append("total", String(total));
  fd.append("filename", filename);
  fd.append("file", blob, "chunk");
  const res = await fetch(`/api/admin/videos/${id}/chunk`, {
    method: "POST", headers: { Authorization: `Bearer ${getToken()}` }, body: fd,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = new Error(data?.detail || `올리지 못했습니다 (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}
