// 활동형 포트폴리오(/api/pf/*) 전용 API. 기존 api.js 는 건드리지 않고 토큰만 같이 쓴다.
import { api, getToken } from "../api";

async function req(path, { method = "GET", body, params, noAuth, raw } = {}) {
  const url = new URL(path, window.location.origin);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
    }
  }
  const headers = {};
  const token = noAuth ? null : getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (raw) {
    if (!res.ok) {
      const d = await res.json().catch(() => null);
      const e = new Error(detail(d) || `요청에 실패했습니다 (${res.status})`);
      e.status = res.status;
      throw e;
    }
    return res;
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const e = new Error(detail(data) || `요청에 실패했습니다 (${res.status})`);
    e.status = res.status;
    throw e;
  }
  return data;
}

function detail(d) {
  if (!d) return "";
  if (typeof d.detail === "string") return d.detail;
  if (Array.isArray(d.detail) && d.detail.length) return d.detail[0].msg || "";
  return "";
}

/** 진행률·취소가 되는 업로드. 반환값의 abort() 로 취소한다. */
export function uploadMedia({ file, activityId, purpose = "activity", caption = "", onProgress }) {
  const xhr = new window.XMLHttpRequest();
  const promise = new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file);
    if (activityId) fd.append("activity_id", activityId);
    fd.append("purpose", purpose);
    if (caption) fd.append("caption", caption);
    xhr.open("POST", "/api/pf/media");
    const t = getToken();
    if (t) xhr.setRequestHeader("Authorization", `Bearer ${t}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress?.(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { data = null; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(detail(data) || "올리지 못했습니다."));
    };
    xhr.onerror = () => reject(new Error("네트워크 오류로 올리지 못했습니다."));
    xhr.onabort = () => reject(Object.assign(new Error("취소했습니다."), { aborted: true }));
    xhr.send(fd);
  });
  return { promise, abort: () => xhr.abort() };
}

/** 로그인한 본인 화면의 사진은 Authorization 헤더가 필요해 blob 주소로 바꾼다. */
const blobCache = new Map();
export async function authedBlobUrl(url) {
  if (blobCache.has(url)) return blobCache.get(url);
  const p = fetch(url, { headers: { Authorization: `Bearer ${getToken()}` } })
    .then((r) => { if (!r.ok) throw new Error("사진을 불러오지 못했습니다."); return r.blob(); })
    .then((b) => URL.createObjectURL(b));
  blobCache.set(url, p);
  p.catch(() => blobCache.delete(url));
  return p;
}
export function forgetBlob(urlPrefix) {
  for (const k of [...blobCache.keys()]) if (k.startsWith(urlPrefix)) blobCache.delete(k);
}

export const pf = {
  meta: () => req("/api/pf/meta"),
  dashboard: () => req("/api/pf/dashboard"),
  list: (params) => req("/api/pf/activities", { params }),
  get: (id) => req(`/api/pf/activities/${id}`),
  create: (body) => req("/api/pf/activities", { method: "POST", body }),
  update: (id, body) => req(`/api/pf/activities/${id}`, { method: "PUT", body }),
  remove: (id) => req(`/api/pf/activities/${id}`, { method: "DELETE" }),
  duplicate: (id) => req(`/api/pf/activities/${id}/duplicate`, { method: "POST" }),
  history: (id) => req(`/api/pf/activities/${id}/history`),
  restore: (id, hid) => req(`/api/pf/activities/${id}/history/${hid}/restore`, { method: "POST" }),
  getDraft: (activityId) => req("/api/pf/drafts", { params: { activity_id: activityId } }),
  saveDraft: (activityId, data) => req("/api/pf/drafts", { method: "PUT", body: data, params: { activity_id: activityId } }),
  deleteDraft: (activityId) => req("/api/pf/drafts", { method: "DELETE", params: { activity_id: activityId } }),
  tags: () => req("/api/pf/tags"),
  timeline: (params) => req("/api/pf/timeline", { params }),
  journals: (params) => req("/api/pf/journals", { params }),
  addRefs: (id, journal_ids) => req(`/api/pf/activities/${id}/references`, { method: "POST", body: { journal_ids } }),
  removeRef: (rid) => req(`/api/pf/references/${rid}`, { method: "DELETE" }),
  fromJournal: (journal_id) => req("/api/pf/activities/from-journal", { method: "POST", body: { journal_id } }),
  updateMedia: (id, body) => req(`/api/pf/media/${id}`, { method: "PUT", body }),
  deleteMedia: (id) => req(`/api/pf/media/${id}`, { method: "DELETE" }),
  reorder: (id, ids) => req(`/api/pf/activities/${id}/media/order`, { method: "POST", body: { ids } }),
  setCover: (id, media_id) => req(`/api/pf/activities/${id}/cover`, { method: "POST", body: { media_id } }),
  profile: () => req("/api/pf/profile"),
  saveProfile: (body) => req("/api/pf/profile", { method: "PUT", body }),
  links: () => req("/api/pf/share-links"),
  createLink: (body) => req("/api/pf/share-links", { method: "POST", body }),
  revokeLink: (id) => req(`/api/pf/share-links/${id}`, { method: "DELETE" }),
  qrBlobUrl: async (url) => {
    const r = await req("/api/pf/qr", { params: { url }, raw: true });
    return URL.createObjectURL(await r.blob());
  },
  publicPage: (publicId) => req(`/api/pf/public/${publicId}`, { noAuth: true }),
  sharedPage: (token) => req(`/api/pf/shared/${token}`, { noAuth: true }),
  report: (body) => req("/api/pf/report", { method: "POST", body, noAuth: true }),
  exportPdf: async (options) => {
    const r = await req("/api/pf/export/pdf", { method: "POST", body: options, raw: true });
    const disp = r.headers.get("content-disposition") || "";
    const m = disp.match(/filename\*=UTF-8''([^;]+)/);
    return { blob: await r.blob(), name: m ? decodeURIComponent(m[1]) : "portfolio.pdf",
             pages: Number(r.headers.get("x-page-count") || 0) };
  },
  exports: () => req("/api/pf/exports"),
  // AI — 결과는 바로 반영되지 않는다. history 로 미리 본 뒤 apply 해야 반영된다.
  aiText: (body) => req("/api/pf/ai/text", { method: "POST", body }),
  aiGuide: (activity_id) => req("/api/pf/ai/guide", { method: "POST", body: { activity_id } }),
  aiPhoto: (mediaId) => req(`/api/pf/ai/photo/${mediaId}`, { method: "POST" }),
  aiOrganize: (activity_ids) => req("/api/pf/ai/organize", { method: "POST", body: { activity_ids } }),
  aiReview: (id) => req(`/api/pf/ai/review/${id}`, { method: "POST" }),
  quickReview: (id) => req(`/api/pf/review/${id}`),
  aiHistoryItem: (hid) => req(`/api/pf/ai/history/${hid}`),
  aiApply: (hid, body = {}) => req(`/api/pf/ai/history/${hid}/apply`, { method: "POST", body }),
  aiDiscard: (hid) => req(`/api/pf/ai/history/${hid}/discard`, { method: "POST" }),
  /** 요청 → 큐 완료 대기 → 결과 항목. onTick 으로 경과 초를 알려준다. */
  aiRun: async (startPromise, onTick) => {
    const { history_id, job_id } = await startPromise;
    await api.waitAiJob(job_id, { onTick }).catch(async (e) => {
      // 실패해도 history 에 사유가 있으면 그걸 보여준다.
      const h = await req(`/api/pf/ai/history/${history_id}`).catch(() => null);
      throw new Error(h?.error || e.message);
    });
    return req(`/api/pf/ai/history/${history_id}`);
  },
  admin: {
    stats: () => req("/api/pf/admin/stats"),
    activities: (params) => req("/api/pf/admin/activities", { params }),
    activity: (id) => req(`/api/pf/admin/activities/${id}`),
    restrict: (id, body) => req(`/api/pf/admin/activities/${id}/restrict`, { method: "POST", body }),
    restrictProfile: (ownerId, body) => req(`/api/pf/admin/profiles/${ownerId}/restrict`, { method: "POST", body }),
    hideMedia: (id, body) => req(`/api/pf/admin/media/${id}/hide`, { method: "POST", body }),
    reports: (status) => req("/api/pf/admin/reports", { params: { status } }),
    handleReport: (id, body) => req(`/api/pf/admin/reports/${id}`, { method: "POST", body }),
    settings: () => req("/api/pf/admin/settings"),
    saveSettings: (body) => req("/api/pf/admin/settings", { method: "PUT", body }),
    logs: () => req("/api/pf/admin/logs"),
  },
};

export const VIS_LABEL = { private: "나만 보기", link: "링크 공유", public: "전체 공개" };
export const VIS_HELP = {
  private: "나만 볼 수 있습니다.",
  link: "공유 링크를 받은 사람만 볼 수 있습니다. 검색엔진에 나오지 않습니다.",
  public: "내 공개 포트폴리오 페이지에 나옵니다.",
};

export function fmtPeriod(a) {
  const f = (d) => (d ? String(d).slice(0, 10).replaceAll("-", ".") : "");
  if (a.start_date && a.end_date) return a.start_date === a.end_date ? f(a.start_date) : `${f(a.start_date)} ~ ${f(a.end_date)}`;
  if (a.start_date) return `${f(a.start_date)} ~ 진행 중`;
  return "기간 미정";
}

export function fmtSize(n) {
  if (!n) return "0B";
  if (n < 1024) return `${n}B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)}KB`;
  return `${(n / 1024 / 1024).toFixed(1)}MB`;
}
