// 3년 플랜: 3년 목표 → 학년별(상·하반기) 목표 → 월별·주간 목표 → 달력(여러 날 일정, 완료 체크, 학교 학사일정)
import { useEffect, useMemo, useState } from "react";
import { api, ymd } from "../api";
import { entryYearOf, studentStage, useAuth } from "../App";
import { Chip, DocButton, Loading, PageHead, Seg, useLoad, useToast } from "../ui";
import { can, NeedLicense } from "./Connect";
import { HELP } from "../guide/content";

export const DOW = ["일", "월", "화", "수", "목", "금", "토"];
export const YEAR_HINT = {
  1: "기초 다지기: 출결, 첫 기능사 자격증, 학교 적응",
  2: "실력 쌓기: 자격증 추가, 경험 기록, 자기소개서 초안",
  3: "실전: 현장실습, 취업·진학 지원, 자기소개서 완성",
};

// 입학하는 해: 학교 이용 기간 끝(졸업 무렵 2월) - 2. 이용 기간이 없으면 올해 3월 이후엔 내년.
export function entryYear(school) {
  const e = entryYearOf(school);
  if (e) return e;
  const d = new Date();
  return d.getMonth() >= 2 ? d.getFullYear() + 1 : d.getFullYear();
}
export function yearMonths(entry, y) {
  const out = [];
  for (let i = 0; i < 12; i++) {
    const m = 3 + i, yy = entry + y - 1 + (m > 12 ? 1 : 0), mm = ((m - 1) % 12) + 1;
    out.push(yy + "-" + String(mm).padStart(2, "0"));
  }
  return out;
}
export function monthWeeks(k) {
  const [y, m] = k.split("-").map(Number);
  const first = new Date(y, m - 1, 1), last = new Date(y, m, 0), out = [];
  let sun = new Date(y, m - 1, 1 - first.getDay());
  while (sun <= last) {
    const sat = new Date(sun.getFullYear(), sun.getMonth(), sun.getDate() + 6);
    out.push({ key: ymd(sun), from: ymd(sun < first ? first : sun), to: ymd(sat > last ? last : sat) });
    sun = new Date(sun.getFullYear(), sun.getMonth(), sun.getDate() + 7);
  }
  return out;
}
export function weekKeyOf(ds) {
  const [y, m, d] = ds.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return ymd(new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() - dt.getDay()));
}
export const evEnd = (e) => e.end || e.date;
export function dayLabel(ds) {
  const [y, m, d] = ds.split("-").map(Number);
  return `${m}월 ${d}일 (${DOW[new Date(y, m - 1, d).getDay()]})`;
}
export function rangeLabel(e) {
  if (evEnd(e) === e.date) return "";
  const a = e.date.split("-"), b = evEnd(e).split("-");
  return `${Number(a[1])}월 ${Number(a[2])}일 ~ ${a[1] === b[1] ? "" : Number(b[1]) + "월 "}${Number(b[2])}일`;
}
const shortRange = (a, b) => { const x = a.split("-"), y = b.split("-"); return `${Number(x[1])}/${Number(x[2])} ~ ${Number(y[1])}/${Number(y[2])}`; };
const ymLabel = (k) => `${k.slice(0, 4)}년 ${Number(k.slice(5))}월`;

function Calendar({ month, events, sel, onPick }) {
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1).getDay(), days = new Date(y, m, 0).getDate();
  const mStart = month + "-01", mEnd = month + "-" + String(days).padStart(2, "0");
  // 이어지는 일정이 날짜마다 같은 줄에 놓이도록 달 전체에서 줄(lane)을 먼저 정한다
  const inMonth = events.filter((e) => e.date <= mEnd && evEnd(e) >= mStart).sort((a, b) =>
    a.date !== b.date ? (a.date < b.date ? -1 : 1) : evEnd(a) > evEnd(b) ? -1 : evEnd(a) < evEnd(b) ? 1 : 0);
  const laneEnds = [], lane = {}, MAXL = 3;
  inMonth.forEach((e) => { let i = 0; while (i < laneEnds.length && laneEnds[i] >= e.date) i++; laneEnds[i] = evEnd(e); lane[e.key] = i; });
  const cells = [];
  DOW.forEach((d, i) => cells.push(<div key={"h" + i} className={"cal-dow" + (i === 0 ? " sun" : i === 6 ? " sat" : "")}>{d}</div>));
  for (let i = 0; i < first; i++) cells.push(<div key={"e" + i} className="cal-cell empty" />);
  for (let d = 1; d <= days; d++) {
    const ds = month + "-" + String(d).padStart(2, "0"), dow = (first + d - 1) % 7;
    const here = inMonth.filter((e) => e.date <= ds && evEnd(e) >= ds);
    let top = -1;
    here.forEach((e) => { if (lane[e.key] < MAXL) top = Math.max(top, lane[e.key]); });
    const bars = [];
    for (let l = 0; l <= top; l++) {
      const ev = here.find((x) => lane[x.key] === l);
      if (!ev) { bars.push(<span key={l} className="ev blank" />); continue; }
      const multi = evEnd(ev) !== ev.date;
      const segStart = ev.date === ds || dow === 0 || d === 1;
      const segEnd = evEnd(ev) === ds || dow === 6 || d === days;
      bars.push(<span key={l} className={"ev" + (ev.done ? " done" : "") + (multi && !segStart ? " cont" : "") + (multi && !segEnd ? " go" : "")}>{segStart ? ev.text : " "}</span>);
    }
    const hidden = here.filter((e) => lane[e.key] >= MAXL).length;
    cells.push(
      <button key={ds} type="button" className={"cal-cell" + (ds === sel ? " sel" : "") + (dow === 0 ? " sun" : dow === 6 ? " sat" : "")}
        onClick={() => onPick(ds)} aria-label={`${m}월 ${d}일, 일정 ${here.length}개`}>
        <span className="dn">{d}</span>{bars}{hidden ? <span className="more">+{hidden}</span> : null}
      </button>,
    );
  }
  return <div className="cal" aria-label={`${ymLabel(month)} 달력`}>{cells}</div>;
}

export default function Plan() {
  const { user } = useAuth();
  const toast = useToast();
  const st = useLoad(() => api.get("/plan"), []);
  const entry = user.entry_year || entryYear(user.school);
  // 재학생은 지금 학년의 달부터 연다(예비 신입생·1학년은 1학년)
  const [year, setYear] = useState(() => Math.min(3, Math.max(1, studentStage(user).grade || 1)));
  const months = yearMonths(entry, year);
  const todayYmd = ymd(new Date());
  const [month, setMonth] = useState(() => (months.includes(todayYmd.slice(0, 7)) ? todayYmd.slice(0, 7) : months[0]));
  const [date, setDate] = useState(() => (months.includes(todayYmd.slice(0, 7)) ? todayYmd : months[0] + "-01"));
  const [goal3, setGoal3] = useState("");
  const [half, setHalf] = useState({});
  const [mGoal, setMGoal] = useState("");
  const [weeks, setWeeks] = useState({});
  const [ev, setEv] = useState({ text: "", start: "", end: "" });
  const closed = !!user.school && !user.school.open;

  const P = st.data;
  useEffect(() => {
    if (!P) return;
    setGoal3(P.goal3 || ""); setHalf(P.half || {}); setWeeks(P.weeks || {});
  }, [P?.updated_at, !!P]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (P) setMGoal(P.months[month] || ""); }, [month, P?.months]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!months.includes(month)) { setMonth(months[0]); } }, [year]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (date.slice(0, 7) !== month) setDate(month + "-01"); }, [month]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setEv((x) => ({ ...x, start: date, end: date })); }, [date]);

  const events = useMemo(() => {
    if (!P) return [];
    return [
      ...P.events.map((e) => ({ ...e, key: "p" + e.id })),
      ...P.school_events.map((e) => ({ ...e, key: "s" + e.id, text: "[학교] " + e.text })),
    ];
  }, [P]);

  async function save(body, msg) {
    try { st.setData(await api.put("/plan", body)); toast(msg); } catch (e) { toast(e.message); }
  }
  async function addEvent(e) {
    e.preventDefault();
    if (!ev.text.trim()) return toast("할 일을 적어 주세요.");
    if (ev.end && ev.end < ev.start) return toast("끝 날짜가 시작보다 빨라요.");
    try {
      st.setData(await api.post("/plan/events", { date: ev.start, end: ev.end, text: ev.text }));
      setEv({ text: "", start: date, end: date });
      toast("일정을 추가했어요.");
    } catch (ex) { toast(ex.message); }
  }
  async function toggle(e) {
    try {
      st.setData(e.school ? await api.post(`/plan/school-events/${e.id}/toggle`) : await api.patch(`/plan/events/${e.id}`, { done: !e.done }));
    } catch (ex) { toast(ex.message); }
  }
  async function remove(e) {
    try { st.setData(await api.del(`/plan/events/${e.id}`)); } catch (ex) { toast(ex.message); }
  }

  const wks = monthWeeks(month), curWk = weekKeyOf(date);
  const dayEv = events.filter((e) => e.date <= date && evEnd(e) >= date);

  return (
    <>
      <PageHead title="3년 플랜" lead="3년 목표에서 학년 목표, 월 목표, 하루 일정까지 차례로 세워 보세요." help={HELP.plan}>
        {can(user, "docx") ? <DocButton path="/lessons/my-docx" label="내 기록 Word로 내려받기" /> : null}
      </PageHead>
      {!can(user, "plan") ? <NeedLicense what="3년 플랜" /> : <Loading state={st}>{() => (
        <>
          <PlanSteps P={P} />
          <section className="panel" id="plan-goal3">
            <form className="form" onSubmit={(e) => { e.preventDefault(); save({ goal3 }, "3년 목표를 저장했어요."); }}>
              <label className="field" htmlFor="goal3">
                <span className="row" style={{ justifyContent: "space-between" }}><b style={{ fontSize: 17 }}>3년 목표</b><span className="small muted">졸업할 때 이루고 싶은 모습</span></span>
                <textarea id="goal3" style={{ minHeight: 72 }} value={goal3} onChange={(e) => setGoal3(e.target.value)} disabled={closed}
                  placeholder="예: 기계 설계 회사에 취업하고, 재직자특별전형으로 기계공학과에 진학하기" />
              </label>
              <div className="row"><button className="btn primary sm" type="submit" disabled={closed}>3년 목표 저장</button></div>
            </form>
          </section>

          <section className="panel" id="plan-years">
            <div className="panel-head"><h2>학년별 목표</h2></div>
            <form className="form" onSubmit={(e) => { e.preventDefault(); save({ half }, "학년별 목표를 저장했어요."); }}>
              <div className="years">
                {[1, 2, 3].map((y) => (
                  <div className="year-card" key={y}>
                    <span className="yr">{y}학년</span>
                    <span className="small muted">{YEAR_HINT[y]}</span>
                    {[["g", `${y}학년 최종 목표`, `${y}학년이 끝날 때 이루고 싶은 것`, 60], ["a", "상반기", `${y}학년 1학기 동안 이룰 목표`, 72], ["b", "하반기", `${y}학년 2학기와 겨울방학 동안 이룰 목표`, 72]].map(([k, l, ph, h]) => (
                      <label className="field" htmlFor={`yg${y}${k}`} key={k}>
                        <span className="half-lbl" style={k === "g" ? { color: "var(--ink)" } : undefined}>{l}{k === "a" ? <span> 3~8월</span> : k === "b" ? <span> 9~2월</span> : null}</span>
                        <textarea id={`yg${y}${k}`} style={{ minHeight: h }} placeholder={ph} disabled={closed}
                          value={half[`${y}${k}`] || ""} onChange={(e) => setHalf({ ...half, [`${y}${k}`]: e.target.value })} />
                      </label>
                    ))}
                  </div>
                ))}
              </div>
              <div className="row"><button className="btn primary sm" type="submit" disabled={closed}>학년별 목표 저장</button></div>
            </form>
          </section>

          <section className="panel" id="plan-months">
            <div className="panel-head"><h2>월별 목표와 일정</h2>
              <Seg label="학년" value={year} onChange={setYear} items={[[1, "1학년"], [2, "2학년"], [3, "3학년"]]} />
            </div>
            <div className="months">
              {months.map((k) => {
                const has = (P.months[k] || "").trim() || events.some((e) => e.date.slice(0, 7) <= k && evEnd(e).slice(0, 7) >= k);
                return <button key={k} type="button" aria-pressed={k === month} onClick={() => setMonth(k)}>{Number(k.slice(5))}월{has ? <i className="dot" aria-label="계획 있음" /> : null}</button>;
              })}
            </div>
            <form className="form" style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); save({ months: { ...P.months, [month]: mGoal } }, `${ymLabel(month)} 목표를 저장했어요.`); }}>
              <label className="field" htmlFor="mgoal">{ymLabel(month)} 목표</label>
              <div className="row" style={{ flexWrap: "nowrap" }}>
                <input type="text" id="mgoal" maxLength={80} placeholder="예: 실습실 안전교육 이수, 지각 0번" value={mGoal} onChange={(e) => setMGoal(e.target.value)} disabled={closed} />
                <button className="btn primary sm" type="submit" style={{ flex: "none" }} disabled={closed}>저장</button>
              </div>
            </form>
            <form className="form" style={{ marginTop: 16, gap: 4 }} onSubmit={(e) => { e.preventDefault(); save({ weeks }, "주간 목표를 저장했어요."); }}>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}><b>{Number(month.slice(5))}월 주간 목표</b><span className="small muted">달력의 한 줄이 한 주입니다</span></div>
              {wks.map((wk, i) => (
                <div className={"week-row" + (wk.key === curWk ? " cur" : "")} key={wk.key}>
                  <label htmlFor={`wk-${wk.key}`}><b>{i + 1}주차</b><span className="small muted">{shortRange(wk.from, wk.to)}</span></label>
                  <input type="text" id={`wk-${wk.key}`} maxLength={60} placeholder="이번 주에 꼭 할 것" disabled={closed}
                    value={weeks[wk.key] || ""} onChange={(e) => setWeeks({ ...weeks, [wk.key]: e.target.value })} />
                </div>
              ))}
              <div className="row" style={{ marginTop: 6 }}><button className="btn primary sm" type="submit" disabled={closed}>주간 목표 저장</button></div>
            </form>
            <p className="small muted cal-tip">달력에서 날짜를 누르면 그날 일정이 아래에 보여요.</p>
            <div className="cal-layout" id="plan-cal">
              <Calendar month={month} events={events} sel={date} onPick={setDate} />
              <div className="day-panel">
                <div className="row" style={{ justifyContent: "space-between" }}><h3>{dayLabel(date)}</h3><Chip>일정 {dayEv.length}개</Chip></div>
                <div className="small" style={{ background: "var(--yellow-soft)", borderRadius: 8, padding: "8px 10px" }}>
                  <b>이번 주 목표</b> {P.weeks[curWk] ? P.weeks[curWk] : <span className="muted">아직 없어요</span>}
                </div>
                {dayEv.length ? (
                  <div className="list">
                    {dayEv.map((e) => (
                      <div className="row ev-row" key={e.key}>
                        <label className="row" htmlFor={`ev-${e.key}`} style={{ flex: 1, minWidth: 0, flexWrap: "nowrap" }}>
                          <input type="checkbox" id={`ev-${e.key}`} checked={e.done} onChange={() => toggle(e)} style={{ width: "auto" }} />
                          <span className={e.done ? "strike" : ""} style={{ overflowWrap: "anywhere" }}>{e.text}{rangeLabel(e) ? <span className="small muted"> {rangeLabel(e)}</span> : null}</span>
                        </label>
                        {!e.school ? <button className="btn sm" type="button" onClick={() => remove(e)} disabled={closed}>삭제</button> : null}
                      </div>
                    ))}
                  </div>
                ) : <div className="small muted">이 날은 아직 일정이 없어요. 달력에서 날짜를 누르고 할 일을 적어 보세요.</div>}
                <form className="ev-form" onSubmit={addEvent}>
                  <input type="text" required maxLength={40} placeholder="할 일 (예: 자격증 필기 공부)" aria-label="할 일" disabled={closed}
                    value={ev.text} onChange={(e) => setEv({ ...ev, text: e.target.value })} />
                  <div className="ev-dates">
                    <label className="field" htmlFor="evStart">시작<input type="date" id="evStart" required value={ev.start} onChange={(e) => setEv({ ...ev, start: e.target.value, end: ev.end < e.target.value ? e.target.value : ev.end })} /></label>
                    <label className="field" htmlFor="evEnd">끝<input type="date" id="evEnd" required value={ev.end} min={ev.start} onChange={(e) => setEv({ ...ev, end: e.target.value })} /></label>
                  </div>
                  <button className="btn primary sm" type="submit" style={{ alignSelf: "flex-start" }} disabled={closed}>일정 추가</button>
                  <span className="small muted">여러 날 이어지는 일정은 끝 날짜를 바꾸면 달력에 한 줄로 이어서 표시돼요. [학교] 일정은 학교 학사일정이라 고칠 수 없지만 완료 체크는 할 수 있어요.</span>
                </form>
              </div>
            </div>
          </section>
        </>
      )}</Loading>}
    </>
  );
}

// 위에서 아래로 쓰는 순서와, 저장된 단계(첫 이용자 UX 2026-12). 누르면 그 칸으로 내려간다.
function PlanSteps({ P }) {
  if (!P) return null;
  const filled = (o) => Object.values(o || {}).some((v) => String(v || "").trim());
  const steps = [
    ["plan-goal3", "3년 목표", !!(P.goal3 || "").trim()],
    ["plan-years", "학년 목표", filled(P.half)],
    ["plan-months", "월 목표", filled(P.months)],
    ["plan-months", "주간 목표", filled(P.weeks)],
    ["plan-cal", "달력 일정", (P.events || []).length > 0],
  ];
  return (
    <ol className="plan-steps" aria-label="3년 플랜 쓰는 순서">
      {steps.map(([id, label, ok], i) => (
        <li key={label}>
          <a href={`#${id}`} className={ok ? "ok" : ""}>{i + 1}. {label}{ok ? <span aria-label="저장됨"> ✓</span> : null}</a>
        </li>
      ))}
    </ol>
  );
}
