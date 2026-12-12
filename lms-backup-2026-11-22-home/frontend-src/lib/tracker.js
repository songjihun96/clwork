// 시청 기록기.
//
// '재생바 위치'가 아니라 '실제로 재생된 구간'을 모아 서버로 보낸다.
//  - 재생 중 1초마다 위치를 보고, 실제 흐른 시간 × 배속만큼 자연스럽게 나아갔으면 구간을 늘린다.
//    그보다 크게 뛰었으면(탐색) 구간을 끊고 새로 시작한다 → 재생바를 끌어도 그 사이는 '본 구간'이 아니다.
//  - 8초마다, 그리고 일시정지·탐색·종료·페이지 이탈·네트워크 복구 때 보낸다.
//  - 보내지 못한 것은 기기에 남겨 두었다가(브라우저를 다시 열어도) 다음에 한 번에 합쳐 보낸다.
//  - 순번(seq)이 붙어 있어 같은 내용을 두 번 보내도 서버는 한 번만 반영한다.
// 최종 판단(인정 여부·완료)은 서버가 한다. 여기서 보내는 값은 '주장'일 뿐이다.
import { api } from "./api";

const PENDING_KEY = "lms_pending_beats";
const BEAT_MS = 8000;

function loadPending() {
  try { return JSON.parse(localStorage.getItem(PENDING_KEY) || "[]"); } catch { return []; }
}
function savePending(list) {
  try { localStorage.setItem(PENDING_KEY, JSON.stringify(list.slice(-50))); } catch { /* 저장 불가 */ }
}

// 앱을 다시 열었을 때 남아 있던 기록 보내기
export async function flushStoredBeats() {
  const list = loadPending();
  if (!list.length) return;
  const rest = [];
  for (const b of list) {
    try {
      await api.post(`/api/learn/lessons/${b.lessonId}/watch/beat`, b.body);
    } catch (e) {
      if (e.status === 0 || e.status >= 500) rest.push(b); // 네트워크 문제만 다시 시도
    }
  }
  savePending(rest);
}

export class WatchTracker {
  constructor({ lessonId, getTime, getRate, isPlaying, onState }) {
    Object.assign(this, { lessonId, getTime, getRate, isPlaying, onState });
    this.sid = null;
    this.seq = 0;
    this.closed = [];       // 보내지 않은 완성 구간 [[s,e,rate]]
    this.events = [];
    this.segStart = null;   // 열린 구간 시작
    this.lastPos = null;
    this.lastWall = null;
    this.timer = null;
    this.beatTimer = null;
    this.sending = false;
    this.failCount = 0;
    this._online = () => this.beat("online");
    this._hide = () => { if (document.visibilityState === "hidden") this.beat("hidden", { keepalive: true }); };
    this._pagehide = () => this.beat("pagehide", { keepalive: true, ended: true });
  }

  async start(device) {
    const r = await api.post(`/api/learn/lessons/${this.lessonId}/watch/start`, { device });
    this.sid = r.session_id;
    this.onState?.(r);
    this.timer = setInterval(() => this.tick(), 1000);
    this.beatTimer = setInterval(() => this.beat("interval"), BEAT_MS);
    addEventListener("online", this._online);
    document.addEventListener("visibilitychange", this._hide);
    addEventListener("pagehide", this._pagehide);
    flushStoredBeats();
    return r;
  }

  stop() {
    clearInterval(this.timer);
    clearInterval(this.beatTimer);
    removeEventListener("online", this._online);
    document.removeEventListener("visibilitychange", this._hide);
    removeEventListener("pagehide", this._pagehide);
    return this.beat("closed", { ended: true, keepalive: true });
  }

  tick() {
    const now = performance.now();
    const pos = this.getTime();
    if (!this.isPlaying()) {
      this.closeSegment(pos);
      this.lastPos = pos;
      this.lastWall = now;
      return;
    }
    const rate = this.getRate() || 1;
    if (this.segStart == null || this.lastPos == null) {
      this.segStart = pos;
    } else {
      const expected = ((now - this.lastWall) / 1000) * rate;
      const moved = pos - this.lastPos;
      if (moved < -0.5 || moved > expected + 1.5) {
        // 크게 뛰었다 = 탐색. 이전 구간을 닫고 새로 연다.
        this.closeSegment(this.lastPos);
        this.segStart = pos;
      }
    }
    this.lastPos = pos;
    this.lastWall = now;
    this.lastRate = rate;
  }

  closeSegment(endPos) {
    if (this.segStart != null && endPos != null && endPos - this.segStart > 0.2) {
      this.closed.push([+this.segStart.toFixed(2), +endPos.toFixed(2), this.lastRate || this.getRate() || 1]);
    }
    this.segStart = null;
  }

  event(kind, extra = {}) {
    this.events.push({ kind, at: +this.getTime().toFixed(2), ...extra });
    if (["pause", "seek", "ended"].includes(kind)) this.beat(kind, { ended: kind === "ended" });
  }

  onSeek(from, to) {
    this.closeSegment(from);
    this.lastPos = to;
    this.lastWall = performance.now();
    this.events.push({ kind: "seek", at: +from.toFixed(2), to: +to.toFixed(2) });
  }

  async beat(reason, { ended = false, keepalive = false } = {}) {
    if (!this.sid) return;
    // 열린 구간도 지금까지를 잘라 보낸다
    const pos = this.getTime();
    if (this.segStart != null && this.isPlaying()) {
      this.closeSegment(pos);
      this.segStart = pos;
    }
    if (!this.closed.length && !this.events.length && !ended && reason === "interval") return;
    const body = { session_id: this.sid, seq: ++this.seq, position: +pos.toFixed(2), segments: this.closed, events: this.events,
      ended, reason };
    this.closed = [];
    this.events = [];
    try {
      const r = await api.post(`/api/learn/lessons/${this.lessonId}/watch/beat`, body, { keepalive });
      this.failCount = 0;
      this.onState?.(r);
    } catch (e) {
      if (e.status === 0 || e.status >= 500) {
        // 네트워크 문제: 다음 하트비트에 합쳐 보낸다(순번은 새로 붙는다)
        this.closed = body.segments.concat(this.closed);
        this.events = body.events.concat(this.events);
        this.failCount += 1;
        if (ended) savePending([...loadPending(), { lessonId: this.lessonId, body: { ...body, seq: this.seq + 100 } }]);
        this.onState?.({ offline: true });
      }
    }
  }
}
