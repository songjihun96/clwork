// 차트. 색은 CSS 토큰(--series-n, --seq-*)만 쓰고, 계열이 둘 이상이면 범례를 붙이고,
// 축은 하나만, 막대 끝은 둥글게, 마우스를 올리면 값이 보인다. 표로 보기도 함께 둔다.
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];
const axis = { stroke: "var(--text-3)", fontSize: 12, tickLine: false, axisLine: { stroke: "var(--grid)" } };
const tipStyle = { contentStyle: { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--text)" },
  labelStyle: { color: "var(--text-2)" }, itemStyle: { color: "var(--text)" } };

function TableToggle({ data, columns }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button className="btn ghost sm" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? "표 닫기" : "표로 보기"}</button>
      {open && (
        <div className="table-wrap" style={{ marginTop: 6, maxHeight: 260, overflow: "auto" }}>
          <table className="t"><thead><tr>{columns.map(([k, l]) => <th key={k}>{l}</th>)}</tr></thead>
            <tbody>{data.map((d, i) => <tr key={i}>{columns.map(([k]) => <td key={k}>{d[k] ?? "-"}</td>)}</tr>)}</tbody></table>
        </div>
      )}
    </div>
  );
}

function Legend({ series }) {
  if (series.length < 2) return null;
  return <div className="legend" aria-hidden="true">{series.map((s, i) => <span key={s.key}><i style={{ background: SERIES[i] }} />{s.label}</span>)}</div>;
}

export function BarsChart({ data, x, series, height = 240, unit = "", layout = "horizontal" }) {
  if (!data?.length) return <div className="empty">자료가 없습니다</div>;
  const vertical = layout === "vertical";
  return (
    <div>
      <Legend series={series} />
      <div style={{ width: "100%", height }}>
        <ResponsiveContainer>
          <BarChart data={data} layout={layout} margin={{ top: 8, right: 8, bottom: 0, left: vertical ? 40 : -10 }} barGap={2}>
            <CartesianGrid stroke="var(--grid)" vertical={vertical} horizontal={!vertical} />
            {vertical ? <><XAxis type="number" {...axis} /><YAxis type="category" dataKey={x} {...axis} width={110} /></>
              : <><XAxis dataKey={x} {...axis} /><YAxis {...axis} allowDecimals={false} /></>}
            <Tooltip {...tipStyle} cursor={{ fill: "var(--surface-3)" }} formatter={(v, n) => [`${v}${unit}`, series.find((s) => s.key === n)?.label || n]} />
            {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.key} fill={SERIES[i]} radius={vertical ? [0, 4, 4, 0] : [4, 4, 0, 0]} maxBarSize={36} />)}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <TableToggle data={data} columns={[[x, "항목"], ...series.map((s) => [s.key, s.label])]} />
    </div>
  );
}

export function LinesChart({ data, x, series, height = 240, unit = "" }) {
  if (!data?.length) return <div className="empty">자료가 없습니다</div>;
  return (
    <div>
      <Legend series={series} />
      <div style={{ width: "100%", height }}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -10 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey={x} {...axis} minTickGap={16} />
            <YAxis {...axis} allowDecimals={false} />
            <Tooltip {...tipStyle} formatter={(v, n) => [`${v}${unit}`, series.find((s) => s.key === n)?.label || n]} />
            {series.map((s, i) => <Line key={s.key} type="monotone" dataKey={s.key} name={s.key} stroke={SERIES[i]} strokeWidth={2}
                                        dot={data.length < 20 ? { r: 4, strokeWidth: 2, stroke: "var(--surface)" } : false} activeDot={{ r: 5 }} />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <TableToggle data={data} columns={[[x, "기간"], ...series.map((s) => [s.key, s.label])]} />
    </div>
  );
}

// 상태 구성(완료·수강 중·미수강·만료) — 조각 사이 2px 간격, 가운데 합계
export function Donut({ parts, height = 220, centerLabel }) {
  const data = parts.filter((p) => p.value > 0);
  const total = parts.reduce((a, p) => a + p.value, 0);
  if (!total) return <div className="empty">자료가 없습니다</div>;
  return (
    <div>
      <div style={{ width: "100%", height, position: "relative" }}>
        <ResponsiveContainer>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="label" innerRadius="58%" outerRadius="85%" stroke="var(--surface)" strokeWidth={2} paddingAngle={1}>
              {data.map((p) => <Cell key={p.label} fill={SERIES[parts.indexOf(p)]} />)}
            </Pie>
            <Tooltip {...tipStyle} formatter={(v, n) => [`${v}건 (${Math.round((v / total) * 100)}%)`, n]} />
          </PieChart>
        </ResponsiveContainer>
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none", textAlign: "center" }}>
          <div><div style={{ fontSize: 22, fontWeight: 700 }}>{total}</div><div className="muted small">{centerLabel}</div></div>
        </div>
      </div>
      <div className="legend" style={{ justifyContent: "center" }}>
        {parts.map((p, i) => <span key={p.label}><i style={{ background: SERIES[i] }} />{p.label} {p.value}</span>)}
      </div>
    </div>
  );
}

// 영상 시간축 히트맵: 한 칸 = 한 구간, 진할수록 많이 재생됨(한 가지 색의 명암)
const SEQ = ["var(--surface-3)", "var(--seq-100)", "var(--seq-250)", "var(--seq-400)", "var(--seq-550)", "var(--seq-700)"];
export function HeatStrip({ bins, metric = "plays", label, onPick, fmt = (s) => s }) {
  const [hover, setHover] = useState(null);
  if (!bins?.length) return <div className="empty">시청 기록이 없습니다</div>;
  const max = Math.max(...bins.map((b) => b[metric] || 0), 0.0001);
  return (
    <div>
      <div className="row between small"><b>{label}</b>{hover && <span className="muted">{fmt(hover.start)}~{fmt(hover.end)} · {Number(hover[metric]).toFixed(metric === "retention" ? 2 : 1)}</span>}</div>
      <div className="heat" role="img" aria-label={`${label} 히트맵`}>
        {bins.map((b, i) => {
          const v = (b[metric] || 0) / max;
          const step = v === 0 ? 0 : Math.min(5, 1 + Math.floor(v * 5));
          return <i key={i} style={{ background: SEQ[step], cursor: onPick ? "pointer" : "default" }} onMouseEnter={() => setHover(b)}
                    onMouseLeave={() => setHover(null)} onClick={() => onPick?.(b)} title={`${fmt(b.start)} · ${b[metric]}`} />;
        })}
      </div>
      <div className="row between small muted"><span>{fmt(0)}</span><span>{fmt(bins[bins.length - 1].end)}</span></div>
    </div>
  );
}
