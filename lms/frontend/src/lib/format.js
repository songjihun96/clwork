// 날짜·숫자·시간 표기. 서버는 UTC(+00:00)로 주고 화면은 사용자 시간대로 보여 준다.

export function dt(v, withTime = true) {
  if (!v) return "-";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return String(v);
  const opts = withTime
    ? { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }
    : { year: "numeric", month: "2-digit", day: "2-digit" };
  return new Intl.DateTimeFormat("ko-KR", opts).format(d);
}

export function rel(v) {
  if (!v) return "-";
  const diff = (Date.now() - new Date(v).getTime()) / 1000;
  if (diff < 60) return "방금";
  if (diff < 3600) return `${Math.floor(diff / 60)}분 전`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}시간 전`;
  if (diff < 86400 * 30) return `${Math.floor(diff / 86400)}일 전`;
  return dt(v, false);
}

export function hms(sec) {
  if (sec == null || Number.isNaN(sec)) return "-";
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

export function minutes(sec) {
  if (!sec) return "0분";
  const m = Math.round(sec / 60);
  return m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`;
}

export const pct = (v, digits = 0) => (v == null ? "-" : `${(v * 100).toFixed(digits)}%`);
export const num = (v) => (v == null ? "-" : Number(v).toLocaleString("ko-KR"));
export const won = (v) => (v == null ? "-" : `${Number(v).toLocaleString("ko-KR")}원`);
export function bytes(b) {
  if (!b) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(u.length - 1, Math.floor(Math.log(b) / Math.log(1024)));
  return `${(b / 1024 ** i).toFixed(i ? 1 : 0)} ${u[i]}`;
}

// 서버로 보낼 때: <input type="datetime-local"> 값 → ISO(시간대 포함)
export const toIso = (local) => (local ? new Date(local).toISOString() : null);
export function toLocalInput(v) {
  if (!v) return "";
  const d = new Date(v);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const STATUS = {
  not_started: ["미수강", ""], in_progress: ["수강 중", "info"], completed: ["수강 완료", "good"], expired: ["기간 만료", "bad"],
  canceled: ["취소", ""], draft: ["초안", ""], published: ["공개", "good"], closed: ["종료", ""], open: ["진행", "info"],
  active: ["정상", "good"], suspended: ["정지", "bad"], withdrawn: ["탈퇴", ""], pending: ["대기", "warn"], paid: ["결제 완료", "good"],
  failed: ["실패", "bad"], refunded: ["환불", ""], partial_refunded: ["부분 환불", "warn"], queued: ["대기", "warn"], running: ["처리 중", "info"],
  done: ["완료", "good"], dead: ["중단", "bad"], ready: ["준비됨", "good"], processing: ["변환 중", "info"], uploading: ["업로드 중", "info"],
  present: ["출석", "good"], late: ["지각", "warn"], absent: ["결석", "bad"], excused: ["인정", "info"], submitted: ["제출", "info"],
  graded: ["채점 완료", "good"], resubmit: ["재제출 요청", "warn"], answered: ["답변 완료", "good"], resolved: ["해결", "good"],
  assigned: ["담당 배정", "info"], sent: ["발송", "good"], skipped: ["연결 대기", "warn"], approved: ["승인", "good"], archived: ["보관", ""],
  requested: ["요청", "warn"], rejected: ["거절", "bad"], connected: ["연결됨", "good"], dismissed: ["해당 없음", ""], confirmed: ["확인", "bad"],
  scheduled: ["예약", "info"], awaiting_deposit: ["입금 대기", "warn"], normal: ["정상", "good"], suspicious: ["의심", "warn"], in_review: ["검토", "warn"],
};

export const ROLE_NAMES = { tenant_admin: "기관 관리자", dept_manager: "부서 관리자", instructor: "강사", analyst: "통계 열람", learner: "학습자" };
export const LEVELS = { basic: "기초", intermediate: "중급", advanced: "심화" };
export const QTYPES = { single: "객관식(단일)", multi: "복수 선택", ox: "OX", short: "단답형", essay: "서술형", subjective: "주관식" };
