import { useCallback, useEffect, useRef, useState } from "react";

export type Ev = {
  seq: number; event_id: string; type: string; ts: string; agent_id: string | null; task_id: string | null;
  run_id: string | null; message: string; data: any; is_demo: boolean;
};
export type Agent = {
  id: string; name: string; role: string; rank: string; department_id: string | null; status: string;
  employment: string; current_task_id: string | null; current_activity: string; last_heartbeat: string | null;
  verified: string; verify_detail: string; model: string; tools: string[]; appearance: any;
  config_version: number; run: any; task: { id: string; title: string; status: string } | null;
  work?: AgentWork | null;
};
export type AgentWork = {
  project_id: string | null; task_id: string | null; task_title: string; root_id: string | null; root_title: string;
  key: string; purpose: string; files: string[]; files_touched: string[];
  progress: { done: number; total: number } | null; collaborators: string[]; status: string;
};
export type Snapshot = {
  company: string; now: string; stats: any; agents: Agent[]; departments: any[]; tasks: any[]; events: Ev[];
  meetings: any[]; collaborations: { task_id: string; agents: string[] }[]; layout: any; toggles: Record<string, boolean>;
  last_seq: number; demo: boolean;
};

const TOKEN_KEY = "aiw-admin-token";

export async function api<T = any>(path: string, init?: RequestInit & { json?: any }): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tok = localStorage.getItem(TOKEN_KEY);
  if (tok) headers["X-AIW-Token"] = tok;
  const r = await fetch(path, {
    ...init,
    headers,
    body: init?.json !== undefined ? JSON.stringify(init.json) : init?.body,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* 본문 없음 */ }
    throw new Error(msg);
  }
  return r.json();
}

export function useApi<T = any>(path: string | null, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    if (!path) return;
    api<T>(path).then((d) => { setData(d); setError(null); }).catch((e) => setError(String(e.message ?? e)));
  }, [path]);
  useEffect(load, [load, ...deps]);
  return { data, error, reload: load };
}

/** 스냅샷 + 실시간 이벤트. 연결이 끊기면 다시 붙고, 그 사이 놓친 이벤트를 seq 로 받아 온다. */
export function useLive() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [conn, setConn] = useState<"connecting" | "live" | "offline">("connecting");
  const [error, setError] = useState<string | null>(null);
  const lastSeq = useRef(0);
  const refreshTimer = useRef<number | null>(null);
  const flashes = useRef<Map<string, { type: string; until: number }>>(new Map());

  const refresh = useCallback(async () => {
    try {
      const s = await api<Snapshot>("/api/snapshot");
      lastSeq.current = Math.max(lastSeq.current, s.last_seq);
      setSnap(s);
      setError(null);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) return;
    refreshTimer.current = window.setTimeout(() => { refreshTimer.current = null; refresh(); }, 400);
  }, [refresh]);

  const applyEvent = useCallback((e: Ev) => {
    if (e.seq <= lastSeq.current) return; // 중복 수신 무시
    lastSeq.current = e.seq;
    if (e.agent_id && (e.type === "agent_completed" || e.type === "agent_error" || e.type === "qa_failed")) {
      flashes.current.set(e.agent_id, { type: e.type, until: Date.now() + 6000 });
    }
    setSnap((s) => (s ? { ...s, events: [...s.events.slice(-80), e] } : s));
    if (e.type !== "agent_heartbeat" && e.type !== "agent_progress") scheduleRefresh();
    else if (e.type === "agent_progress") {
      setSnap((s) => s ? { ...s, agents: s.agents.map((a) => a.id === e.agent_id ? { ...a, current_activity: e.message } : a) } : s);
    }
  }, [scheduleRefresh]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stop = false;
    let retry = 0;
    const connect = async () => {
      await refresh();
      if (stop) return;
      setConn("connecting");
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = async () => {
        retry = 0;
        setConn("live");
        // 끊긴 동안 놓친 이벤트
        try {
          const missed = await api<Ev[]>(`/api/events?after=${lastSeq.current}`);
          missed.forEach(applyEvent);
        } catch { /* 다음 연결 때 */ }
      };
      ws.onmessage = (m) => {
        const msg = JSON.parse(m.data);
        if (msg.kind === "event") applyEvent(msg.event);
      };
      ws.onclose = () => {
        setConn("offline");
        if (!stop) setTimeout(connect, Math.min(10000, 1000 * 2 ** retry++));
      };
    };
    connect();
    const poll = window.setInterval(refresh, 30000); // 스냅샷 동기화(시계·heartbeat 확인)
    return () => { stop = true; ws?.close(); clearInterval(poll); };
  }, [refresh, applyEvent]);

  return { snap, conn, error, refresh, flashes };
}

export const STATUS_KO: Record<string, string> = {
  idle: "대기", waiting: "실행 자리 대기", analyzing: "분석 중", working: "작업 중", collaborating: "협업 중",
  testing: "테스트 중", reviewing: "검토 중", meeting: "회의 중", stale: "연결 끊김/상태 확인 중", error: "오류",
};
export const TASK_KO: Record<string, string> = {
  NEW: "신규", ANALYZING: "분석 중", QUEUED: "배정 대기", IN_PROGRESS: "작업 중", COLLABORATING: "협업 중",
  QA_IN_PROGRESS: "테스트 중", REVIEW_REQUIRED: "팀장 검토 대기", PARTIAL: "부분 완료", BLOCKED: "확인 필요",
  DONE: "완료", FAILED: "실패", CANCELLED: "취소",
};
export const EMPLOY_KO: Record<string, string> = { active: "근무", paused: "중지", leave: "휴직", retired: "퇴사" };
export const VERIFY_KO: Record<string, string> = { ok: "호출 확인됨", unverified: "미검증", failed: "호출 실패", blocked: "실행 불가" };

export function hhmm(iso?: string | null) {
  if (!iso) return "-";
  return iso.slice(11, 16);
}
export function elapsed(iso?: string | null) {
  if (!iso) return "-";
  const ms = Date.now() - new Date(iso + (iso.endsWith("Z") ? "" : "+09:00")).getTime();
  const m = Math.max(0, Math.floor(ms / 60000));
  return m < 60 ? `${m}분` : `${Math.floor(m / 60)}시간 ${m % 60}분`;
}
