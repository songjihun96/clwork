// 인생플랜: 인생 목표 → 단계목표(1·3·5년) → 월·주 목표 → 달력(여러 날 일정, 완료 체크, [학교] 일정)
// 준비해 3년 플랜(frontend-readyhae Plan.jsx)의 폼과 달력 동작을 옮기고 상·하반기 칸만 뺐다. 생김새는 출근해 시안(인생플랜) 조각.
// 주 목표 키는 서버 약속대로 그 주 월요일(YYYY-MM-DD)이라, 달력 한 줄도 월요일부터 시작한다.
import { useEffect, useMemo, useState } from "react";
import { api, ymd } from "../api.js";
import { Head, Loading, useLoad, useToast } from "../ui.jsx";

const DOW = ["월", "화", "수", "목", "금", "토", "일"];       // 달력 머리(월요일 시작)
const WD = "일월화수목금토";
const STEPS = [["1y", "1년", "1년 뒤 내 모습 (예: 현장실습 회사 정규직 전환, 컴퓨터활용능력 1급 합격)"],
  ["3y", "3년", "3년 뒤 내 모습 (예: 산업기사 취득, 사이버대학 재직자 전형으로 입학)"],
  ["5y", "5년", "5년 뒤 내 모습 (예: 담당자로 승진, 학사 학위 취득)"]];

const parse = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const addDays = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return ymd(d); };
export const mondayOf = (s) => { const d = parse(s); return addDays(s, -((d.getDay() + 6) % 7)); };
const evEnd = (e) => e.end || e.date;
const ymLabel = (k) => `${k.slice(0, 4)}년 ${Number(k.slice(5))}월`;
const dayLabel = (s) => { const d = parse(s); return `${d.getMonth() + 1}월 ${d.getDate()}일 (${WD[d.getDay()]})`; };
const md = (s) => `${Number(s.slice(5, 7))}/${Number(s.slice(8))}`;
const evDate = (e) => (evEnd(e) === e.date ? dayLabel(e.date) : `${dayLabel(e.date)} ~ ${dayLabel(evEnd(e))}`);
function shiftMonth(k, n) {
  const d = new Date(Number(k.slice(0, 4)), Number(k.slice(5)) - 1 + n, 1);
  return ymd(d).slice(0, 7);
}
/** 그 달에 걸치는 주(월요일 키) */
function monthWeeks(k) {
  const first = k + "-01";
  const last = ymd(new Date(Number(k.slice(0, 4)), Number(k.slice(5)), 0));
  const out = [];
  for (let mon = mondayOf(first); mon <= last; mon = addDays(mon, 7)) {
    const sun = addDays(mon, 6);
    out.push({ key: mon, from: mon < first ? first : mon, to: sun > last ? last : sun });
  }
  return out;
}

function Calendar({ month, events, sel, today, onPick }) {
  const first = month + "-01";
  const days = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate();
  const lead = (parse(first).getDay() + 6) % 7;
  const cells = DOW.map((d) => <span key={"h" + d} className="hd">{d}</span>);
  for (let i = 0; i < lead; i++) cells.push(<span key={"b" + i} className="blank" />);
  for (let n = 1; n <= days; n++) {
    const ds = month + "-" + String(n).padStart(2, "0");
    const here = events.filter((e) => e.date <= ds && evEnd(e) >= ds);
    const shown = here.slice(0, 3);
    cells.push(
      <button key={ds} type="button" className={"day" + (ds === today ? " today" : "") + (ds === sel ? " pick" : "")}
        aria-pressed={ds === sel} onClick={() => onPick(ds)} aria-label={`${dayLabel(ds)}${here.length ? ` 일정 ${here.length}개` : ""}, 일정 보기·추가`}>
        {n}
        {shown.map((e) => (
          <i key={e.key} className={e.school ? "school" : ""} style={e.done ? { textDecoration: "line-through", opacity: 0.7 } : undefined}>
            {e.school ? "[학교] " : ""}{e.text}
          </i>
        ))}
        {here.length > shown.length && <i style={{ background: "none", color: "inherit" }}>+{here.length - shown.length}</i>}
      </button>,
    );
  }
  return <div className="cal" aria-label={`${ymLabel(month)} 달력`}>{cells}</div>;
}

export default function LifePlan() {
  const toast = useToast();
  const [P, err, , setP] = useLoad(() => api.get("/s/plan"));
  const today = ymd(new Date());
  const [month, setMonth] = useState(today.slice(0, 7));
  const [date, setDate] = useState(today);
  const [edit, setEdit] = useState(null);          // "goal" | "1y" | "3y" | "5y"
  const [text, setText] = useState("");
  const [mGoal, setMGoal] = useState("");
  const [weeks, setWeeks] = useState({});
  const [ev, setEv] = useState({ text: "", start: today, end: today });
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (P) setWeeks(P.weeks || {}); }, [P?.updated_at, !!P]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (P) setMGoal(P.months?.[month] || ""); }, [month, P?.months]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (date.slice(0, 7) !== month) setDate(month === today.slice(0, 7) ? today : month + "-01"); }, [month]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setEv((x) => ({ ...x, start: date, end: date })); }, [date]);

  const events = useMemo(() => {
    if (!P) return [];
    return [...(P.events || []).map((e) => ({ ...e, school: false, key: "p" + e.id })),
      ...(P.school_events || []).map((e) => ({ ...e, school: true, key: "s" + e.id }))]
      .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.school - b.school));
  }, [P]);

  if (!P) return <Loading error={err} />;

  const run = async (fn, msg) => {
    setBusy(true);
    try { setP(await fn()); if (msg) toast(msg); return true; } catch (x) { toast(x.message); return false; } finally { setBusy(false); }
  };
  const steps = { "1y": "", "3y": "", "5y": "", ...(P.steps || {}) };
  const openEdit = (k) => { setEdit(k); setText(k === "goal" ? P.life_goal || "" : steps[k] || ""); };
  const saveEdit = async () => {
    const body = edit === "goal" ? { life_goal: text } : { steps: { ...steps, [edit]: text } };
    if (await run(() => api.put("/s/plan", body), edit === "goal" ? "인생 목표를 저장했어요" : "단계목표를 저장했어요")) setEdit(null);
  };
  const saveMonth = (e) => { e.preventDefault(); run(() => api.put("/s/plan", { months: { ...(P.months || {}), [month]: mGoal } }), `${ymLabel(month)} 목표를 저장했어요`); };
  const saveWeeks = (e) => { e.preventDefault(); run(() => api.put("/s/plan", { weeks: { ...(P.weeks || {}), ...weeks } }), "주간 목표를 저장했어요"); };
  const addEvent = async (e) => {
    e.preventDefault();
    if (!ev.text.trim()) return toast("할 일을 적어 주세요.");
    if (ev.end && ev.end < ev.start) return toast("끝 날짜가 시작보다 빨라요.");
    const body = { date: ev.start, text: ev.text.trim() };
    if (ev.end && ev.end !== ev.start) body.end = ev.end;
    if (await run(() => api.post("/s/plan/events", body), "일정을 추가했어요")) setEv({ text: "", start: date, end: date });
  };
  const toggle = (e) => run(() => (e.school ? api.post(`/s/plan/school-events/${e.id}/toggle`) : api.patch(`/s/plan/events/${e.id}`, { done: !e.done })));
  const remove = (e) => { if (window.confirm(`'${e.text}' 일정을 지울까요?`)) run(() => api.del(`/s/plan/events/${e.id}`), "지웠어요"); };

  const wks = monthWeeks(month), curWk = mondayOf(date);
  const dayEv = events.filter((e) => e.date <= date && evEnd(e) >= date);
  const editBox = (rows, label, fontSize) => (
    <>
      <label className="field"><span className="sr">{label}</span>
        <textarea rows={rows} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} style={fontSize ? { fontSize, fontWeight: 700, color: "#1A2238" } : undefined} autoFocus />
      </label>
      <span className="small" style={edit === "goal" ? { color: "#DCE5FF" } : undefined}>{text.length} / 500자</span>
    </>
  );

  return (
    <>
      <Head title="인생플랜" sub="준비해 3년 플랜처럼 큰 목표를 정하고, 1년·3년·5년 단계목표로 나눠요. 모든 칸은 고치기를 눌러 바꿀 수 있어요." />
      <section style={{ background: "#2453D4", color: "#fff", borderRadius: 20, padding: 28, display: "flex", flexDirection: "column", gap: 12 }}>
        <span style={{ fontSize: 13, fontWeight: 700, color: "#DCE5FF" }}>나의 인생 목표</span>
        {edit === "goal" ? (
          <>
            {editBox(2, "인생 목표", 18)}
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" style={{ background: "#fff", color: "#2453D4" }} disabled={busy} onClick={saveEdit}>저장</button>
              <button className="btn" style={{ background: "transparent", border: "1px solid #8FA8F0" }} onClick={() => setEdit(null)}>취소</button>
            </div>
          </>
        ) : (
          <>
            <p style={{ fontSize: 22, fontWeight: 700, lineHeight: 1.5, whiteSpace: "pre-wrap" }}>{P.life_goal || "아직 인생 목표가 없어요. 어떤 사람이 되고 싶은지 한 문장으로 적어 보세요."}</p>
            <button className="pill" style={{ alignSelf: "flex-start", background: "transparent", color: "#fff", borderColor: "#8FA8F0" }} onClick={() => openEdit("goal")}>
              {P.life_goal ? "인생 목표 고치기" : "인생 목표 적기"}
            </button>
          </>
        )}
      </section>

      <section className="col"><h2>단계목표</h2>
        <div className="grid g240">
          {STEPS.map(([k, y, ph]) => (
            <div key={k} className="card col" style={{ gap: 10, boxShadow: edit === k ? "0 0 0 2px #2453D4" : undefined }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <span style={{ fontSize: 20, fontWeight: 900, color: "#2453D4" }}>{y}</span><span className="small">{y} 뒤 목표</span>
              </div>
              {edit === k ? (
                <>
                  {editBox(3, `${y} 목표`)}
                  <div style={{ display: "flex", gap: 8 }}>
                    <button className="btn" style={{ height: 40 }} disabled={busy} onClick={saveEdit}>저장</button>
                    <button className="btn ghost" style={{ height: 40 }} onClick={() => setEdit(null)}>취소</button>
                  </div>
                </>
              ) : (
                <>
                  <p style={{ fontSize: 15, lineHeight: 1.6, flex: 1, whiteSpace: "pre-wrap", color: steps[k] ? undefined : "#5B6478" }}>{steps[k] || ph}</p>
                  <button className="chip" style={{ alignSelf: "flex-end" }} onClick={() => openEdit(k)}>{steps[k] ? "고치기" : "적기"}</button>
                </>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="card col" style={{ gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <h2>월별 목표와 일정</h2>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <button className="chip" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="이전 달">‹ 이전 달</button>
            <b style={{ minWidth: 110, textAlign: "center" }}>{ymLabel(month)}</b>
            <button className="chip" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="다음 달">다음 달 ›</button>
            {month !== today.slice(0, 7) && <button className="chip" onClick={() => { setMonth(today.slice(0, 7)); setDate(today); }}>이번 달</button>}
          </div>
        </div>
        <form className="col" style={{ gap: 6 }} onSubmit={saveMonth}>
          <label className="field" htmlFor="mgoal"><span>{ymLabel(month)} 목표</span></label>
          <div style={{ display: "flex", gap: 8 }}>
            <input id="mgoal" type="text" maxLength={500} value={mGoal} onChange={(e) => setMGoal(e.target.value)} placeholder="예: 기출문제 8회 풀기, 지각 0번"
              style={{ flex: 1, height: 48, border: "1px solid #DDE1EA", borderRadius: 12, padding: "0 14px" }} />
            <button className="btn" disabled={busy} style={{ flex: "none" }}>저장</button>
          </div>
        </form>
        <form className="col" style={{ gap: 4 }} onSubmit={saveWeeks}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 6 }}>
            <b style={{ fontSize: 14 }}>{Number(month.slice(5))}월 주간 목표</b><span className="small">달력의 한 줄이 한 주예요 (월요일부터)</span>
          </div>
          {wks.map((wk, i) => (
            <div key={wk.key} style={{ display: "grid", gridTemplateColumns: "minmax(96px,120px) minmax(0,1fr)", gap: 10, alignItems: "center", padding: "6px 8px", borderRadius: 10, background: wk.key === curWk ? "#EEF2FF" : undefined }}>
              <label htmlFor={`wk-${wk.key}`} className="col" style={{ gap: 0, fontSize: 14 }}><b>{i + 1}주차</b><span className="small">{md(wk.from)} ~ {md(wk.to)}</span></label>
              <input id={`wk-${wk.key}`} type="text" maxLength={500} placeholder="이번 주에 꼭 할 것" value={weeks[wk.key] || ""}
                onChange={(e) => setWeeks({ ...weeks, [wk.key]: e.target.value })} style={{ height: 44, border: "1px solid #DDE1EA", borderRadius: 12, padding: "0 14px", minWidth: 0 }} />
            </div>
          ))}
          <button className="btn" disabled={busy} style={{ alignSelf: "flex-start", marginTop: 6, height: 42 }}>주간 목표 저장</button>
        </form>
      </section>

      <div className="row">
        <section className="card wide" style={{ gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <h2>{ymLabel(month)}</h2>
            <span className="small"><span className="badge b-dd">내 일정</span> <span className="badge s-warm">학교 일정</span> · 날짜를 누르면 일정을 넣을 수 있어요</span>
          </div>
          <Calendar month={month} events={events} sel={date} today={today} onPick={setDate} />
        </section>
        <aside className="side">
          <section className="card col" style={{ gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}><h2 style={{ fontSize: 17 }}>{dayLabel(date)}</h2><span className="small">일정 {dayEv.length}개</span></div>
            <div className="small" style={{ background: "#F5F6FA", borderRadius: 10, padding: "8px 12px" }}>
              <b style={{ color: "#1A2238" }}>이번 주 목표</b> {P.weeks?.[curWk] || "아직 없어요"}
            </div>
            {dayEv.length ? dayEv.map((e) => (
              <div key={e.key} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <button className={"ev" + (e.done ? " done" : "")} aria-pressed={e.done} onClick={() => toggle(e)} disabled={busy}>
                  <span className="box">{e.done ? "✓" : ""}</span>
                  <span className="col" style={{ gap: 2 }}><span className="t">{e.school ? "[학교] " : ""}{e.text}</span><span className="small">{evDate(e)}</span></span>
                </button>
                {!e.school && <button className="chip" style={{ minWidth: 44, minHeight: 44, padding: 0 }} aria-label={`${e.text} 지우기`} onClick={() => remove(e)} disabled={busy}>✕</button>}
              </div>
            )) : <p className="small">이 날은 아직 일정이 없어요. 아래에 할 일을 적어 보세요.</p>}
          </section>
          <form className="card col" style={{ gap: 12 }} onSubmit={addEvent}>
            <h2 style={{ fontSize: 16 }}>일정 추가</h2>
            <label className="field"><span>할 일</span><input type="text" maxLength={200} value={ev.text} onChange={(e) => setEv({ ...ev, text: e.target.value })} placeholder="예) 품질경영산업기사 원서 접수" /></label>
            <div style={{ display: "flex", gap: 8, alignItems: "flex-end" }}>
              <label className="field" style={{ flex: 1 }}><span>시작 날짜</span>
                <input type="date" required value={ev.start} onChange={(e) => setEv({ ...ev, start: e.target.value, end: ev.end < e.target.value ? e.target.value : ev.end })} /></label>
              <span style={{ paddingBottom: 12 }}>~</span>
              <label className="field" style={{ flex: 1 }}><span>끝 날짜</span>
                <input type="date" required min={ev.start} value={ev.end} onChange={(e) => setEv({ ...ev, end: e.target.value })} /></label>
            </div>
            <p className="small">하루 일정이면 두 날짜를 같게 두세요. 여러 날 일정은 달력의 날짜마다 이어서 보여요.</p>
            <button className="btn" disabled={busy} style={{ alignSelf: "flex-start" }}>추가하기</button>
            <span className="small">[학교] 일정은 담당 선생님이 넣어요. 고칠 수는 없지만 완료 체크는 할 수 있어요.</span>
          </form>
        </aside>
      </div>
    </>
  );
}
