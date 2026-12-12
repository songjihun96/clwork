import { useEffect, useMemo, useRef, useState } from "react";
import { Agent, Snapshot, STATUS_KO } from "../api";
import { S, T, character, deskBack, deskFront, floorTiles, furniture, statusIcon, zone } from "./sprites";

type Props = {
  snap: Snapshot;
  flashes: React.MutableRefObject<Map<string, { type: string; until: number }>>;
  selected: string | null;
  onSelect: (id: string) => void;
  onTask: (id: string) => void;
  onZone?: (z: any) => void;
  filter?: (a: Agent) => boolean;
};

const BUBBLE: Record<string, string> = {
  analyzing: "#cfe1ff", working: "#ffd6e7", collaborating: "#d7f5e3", testing: "#d7f5e3", reviewing: "#e6dcff",
  meeting: "#fff2c6", waiting: "#ffe9c2", stale: "#e3e5ee", error: "#ffd2d2",
};

/** 사무실 맵. 상태는 스냅샷(=DB)과 실시간 이벤트에서만 온다. */
export default function OfficeCanvas({ snap, flashes, selected, onSelect, onTask, onZone, filter }: Props) {
  const cv = useRef<HTMLCanvasElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const [floorNo, setFloorNo] = useState(1);
  const layout = snap.layout;
  const floor = layout.floors.find((f: any) => f.floor === floorNo) ?? layout.floors[0];
  const W = floor.width * T * S, H = floor.height * T * S;
  const deptColor = useMemo(() => Object.fromEntries(snap.departments.map((d) => [d.id, d.color])), [snap.departments]);
  const agents = useMemo(() => Object.fromEntries(snap.agents.map((a) => [a.id, a])), [snap.agents]);

  // 자리 계산: 회의 중이면 회의실 좌석, 아니면 책상
  const places = useMemo(() => {
    const out: { agent: Agent; x: number; y: number; desk: boolean; zoneColor: string }[] = [];
    const meetingZone = floor.zones.find((z: any) => z.kind === "meeting");
    let seat = 0;
    for (const d of layout.desks) {
      if (d.floor !== floor.floor) continue;
      const a = agents[d.agent_id];
      if (!a) continue;
      const z = floor.zones.find((zz: any) => zz.id === d.zone);
      const color = deptColor[z?.dept] ?? "#4b8bfb";
      if (a.status === "meeting" && meetingZone) {
        const sx = meetingZone.x * T + 10 + (seat % 4) * 26, sy = meetingZone.y * T + (seat < 4 ? 14 : 58);
        seat++;
        out.push({ agent: a, x: sx, y: sy, desk: false, zoneColor: color });
      } else {
        out.push({ agent: a, x: d.x * T, y: d.y * T - 6, desk: true, zoneColor: color });
      }
    }
    return out;
  }, [layout, floor, agents, deptColor]);

  const state = useRef({ places, snap, selected });
  state.current = { places, snap, selected };

  useEffect(() => {
    const c = cv.current!.getContext("2d")!;
    c.imageSmoothingEnabled = false;
    let frame = 0;
    const draw = () => {
      const { places, snap, selected } = state.current;
      frame++;
      c.clearRect(0, 0, W, H);
      floorTiles(c, floor.width, floor.height);
      for (const z of floor.zones) zone(c, z, deptColor[z.dept] ?? "#4b8bfb", z.kind);
      for (const f of floor.furniture ?? []) furniture(c, f, frame);
      // 협업 연결선: 같은 업무를 실제로 실행 중인 직원끼리
      const pos = Object.fromEntries(places.map((p) => [p.agent.id, p]));
      c.save();
      c.setLineDash([6, 5]);
      c.lineDashOffset = -frame * 2;
      c.lineWidth = 2;
      for (const col of snap.collaborations) {
        const ps = col.agents.map((id) => pos[id]).filter(Boolean);
        for (let i = 1; i < ps.length; i++) {
          c.strokeStyle = ["#6aa8ff", "#f2c14e", "#e86ab4", "#56c596"][i % 4];
          c.beginPath();
          c.moveTo((ps[0].x + 7) * S, (ps[0].y + 4) * S);
          c.lineTo((ps[i].x + 7) * S, (ps[i].y + 4) * S);
          c.stroke();
        }
      }
      c.restore();
      const now = Date.now();
      places.forEach((p, i) => {
        const a = p.agent;
        const fl = flashes.current.get(a.id);
        const flash = fl && fl.until > now ? fl.type : undefined;
        if (filter && !filter(a)) c.globalAlpha = 0.25;
        if (p.desk) deskBack(c, p.x, p.y);
        character(c, p.x, p.y, a.appearance, a.employment !== "active" ? "stale" : a.status, frame, i * 5);
        if (p.desk) deskFront(c, p.x, p.y, p.zoneColor, a.status, frame);
        statusIcon(c, p.x, p.y, a.status, frame, flash);
        c.globalAlpha = 1;
        if (selected === a.id) {
          c.strokeStyle = "#ffe066";
          c.lineWidth = 2;
          c.strokeRect((p.x - 8) * S, (p.y - 4) * S, 34 * S, 34 * S);
        }
      });
    };
    draw();
    const id = window.setInterval(draw, 125); // 8fps 픽셀 느낌
    return () => clearInterval(id);
  }, [floor, W, H, deptColor, flashes, filter]);

  // 드래그로 이동
  useEffect(() => {
    const el = wrap.current!;
    let down = false, sx = 0, sy = 0, sl = 0, st = 0;
    const md = (e: MouseEvent) => {
      if ((e.target as HTMLElement).closest("button")) return;
      down = true; sx = e.clientX; sy = e.clientY; sl = el.scrollLeft; st = el.scrollTop; el.style.cursor = "grabbing";
    };
    const mm = (e: MouseEvent) => { if (down) { el.scrollLeft = sl - (e.clientX - sx); el.scrollTop = st - (e.clientY - sy); } };
    const mu = () => { down = false; el.style.cursor = ""; };
    el.addEventListener("mousedown", md);
    window.addEventListener("mousemove", mm);
    window.addEventListener("mouseup", mu);
    return () => { el.removeEventListener("mousedown", md); window.removeEventListener("mousemove", mm); window.removeEventListener("mouseup", mu); };
  }, []);

  // 사용자가 직접 확대/축소하기 전까지는 화면 크기에 맞춤
  const userZoomed = useRef(false);
  useEffect(() => {
    const el = wrap.current!;
    const fit = () => {
      if (userZoomed.current || !el.clientWidth) return;
      const f = Math.min(el.clientWidth / W, el.clientHeight / H);
      setZoom(Math.max(0.4, Math.min(1.6, Math.floor(f * 50) / 50)));
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [W, H]);
  const zoomBy = (d: number) => { userZoomed.current = true; setZoom((z) => Math.min(2.5, Math.max(0.4, +(z + d).toFixed(2)))); };

  return (
    <div className="office">
      <div className="office-tools" role="toolbar" aria-label="사무실 보기">
        {layout.floors.length > 1 && layout.floors.map((f: any) => (
          <button key={f.floor} className={f.floor === floorNo ? "on" : ""} onClick={() => setFloorNo(f.floor)}>{f.floor}층</button>
        ))}
        <button onClick={() => zoomBy(-0.1)} aria-label="축소">－</button>
        <span className="zoom">{Math.round(zoom * 100)}%</span>
        <button onClick={() => zoomBy(0.1)} aria-label="확대">＋</button>
        <button onClick={() => { userZoomed.current = false; const el = wrap.current!; setZoom(Math.max(0.4, Math.min(1.6, Math.floor(Math.min(el.clientWidth / W, el.clientHeight / H) * 50) / 50))); }} aria-label="화면에 맞춤">맞춤</button>
      </div>
      <div className="office-scroll" ref={wrap}>
        <div style={{ width: W * zoom, height: H * zoom, position: "relative" }}>
          <div style={{ transform: `scale(${zoom})`, transformOrigin: "0 0", width: W, height: H, position: "absolute" }}>
            <canvas ref={cv} width={W} height={H} className="pixel" aria-label="가상 사무실 지도" />
            {floor.zones.map((z: any) => (
              <button key={z.id} className={`zone-label ${z.kind}`}
                style={{ left: z.x * T * S + 6, top: z.y * T * S + 4, borderColor: deptColor[z.dept] ?? undefined }}
                onClick={() => onZone?.(z)}>{z.name}</button>
            ))}
            {places.map((p) => {
              const a = p.agent;
              const busy = a.status !== "idle" && a.employment === "active";
              const text = a.status === "stale" ? "연결 끊김/상태 확인 중" : a.current_activity || STATUS_KO[a.status];
              return (
                <div key={a.id}>
                  {busy && (
                    <button className="bubble" style={{ left: (p.x + 7) * S, top: (p.y - 12) * S, background: BUBBLE[a.status] ?? "#fff" }}
                      onClick={() => (a.current_task_id ? onTask(a.current_task_id) : onSelect(a.id))}
                      title={text}>
                      {text.length > 18 ? text.slice(0, 17) + "…" : text}
                    </button>
                  )}
                  <button className={`plate ${selected === a.id ? "sel" : ""}`}
                    style={{ left: (p.x + 7) * S, top: (p.y + (p.desk ? 30 : 18)) * S }}
                    onClick={() => onSelect(a.id)} aria-label={`${a.name} ${STATUS_KO[a.status] ?? a.status}`}>
                    <i className={`dot s-${a.status}`} />{a.name}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
