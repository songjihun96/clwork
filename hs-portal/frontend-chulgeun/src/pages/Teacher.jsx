// 담당 선생님 화면(시안 tHome·tAlerts·tBoard·tStudents 그대로 + 학교 설정)
import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../api.js";
import { ASTATE, Badge, Dots, Head, Legend, Loading, shortDate, useLoad, useToast, whenText } from "../ui.jsx";

function StBtn({ a, onChange }) {
  const toast = useToast();
  const next = async () => {
    const st = (a.status + 1) % 3;
    try { await api.patch(`/t/alerts/${a.id}`, { status: st }); onChange({ ...a, status: st }); } catch (x) { toast(x.message); }
  };
  return (
    <button className={"stbtn st" + a.status} onClick={next} aria-label={`${a.name} 처리 상태 ${ASTATE[a.status]}, 눌러서 바꾸기`}>{ASTATE[a.status]}</button>
  );
}

const reasonText = (a) => a.reason;
// 학생이 넣은 업종·직무(선생님은 보기만, 2026-12-06). 둘 다 비면 ''
const jobText = (industry, job) => [industry, job].filter(Boolean).join(" / ");

export function THome() {
  const toast = useToast();
  const [d, err, , setD] = useLoad(() => api.get("/t/summary"));
  if (!d) return <Loading error={err} />;
  const replace = (a) => setD({ ...d, alerts: d.alerts.map((x) => (x.id === a.id ? a : x)),
    open_alerts: d.open_alerts + (a.status === 0 ? 1 : 0) - (d.alerts.find((x) => x.id === a.id).status === 0 ? 1 : 0) });
  const maxGood = Math.max(1, d.sunny);
  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", flexWrap: "wrap", gap: 8 }}>
        <Head title="이번 주 요약" sub={`${d.week_label} · 현장실습 ${d.students}명`} />
        <button className="btn ghost" onClick={() => download("/t/export.csv", {}, "출근해.csv").catch((x) => toast(x.message))}>결과 자료 내려받기</button>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))", gap: 12 }}>
        <div className="kpi"><span className="small">한 주 체크 응답</span><b>{d.answered}<small> / {d.students}명</small></b></div>
        <Link className="kpi" to="/t/alerts" style={{ textDecoration: "none", color: "#1A2238", background: "#FFF1E3", border: "1px solid #F2C9A5" }}>
          <span className="small" style={{ color: "#A3470C", fontWeight: 700 }}>위험 신호 · 확인 전</span><b>{d.open_alerts}<small>건</small></b>
        </Link>
        <div className="kpi"><span className="small">맑음 · 흐림</span><b>☀ {d.sunny}<small> · ☁ {d.cloudy}명</small></b></div>
        <Link className="kpi" to="/t/students" style={{ textDecoration: "none", color: "#1A2238" }}><span className="small">2주 연속 미응답</span><b>{d.miss2}<small>명</small></b></Link>
      </div>
      <section className="card col">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <h2>바로 확인해 주세요</h2><Link to="/t/alerts" style={{ fontSize: 14, fontWeight: 700 }}>알림 전체 보기</Link>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="tbl">
            <thead><tr><th>학생</th><th>회사</th><th>내용</th><th>받은 때</th><th>처리</th></tr></thead>
            <tbody>
              {d.alerts.length ? d.alerts.map((a) => (
                <tr key={a.id}>
                  <td><b>{a.name}</b> {a.class_name && <span className="small">({a.class_name})</span>}</td>
                  <td>{a.company}</td><td>{reasonText(a)}</td><td className="small">{whenText(a.created_at)}</td>
                  <td><StBtn a={a} onChange={replace} /></td>
                </tr>
              )) : <tr><td colSpan={5} className="small">확인 전인 알림이 없어요.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      <section className="card col" style={{ gap: 12 }}>
        <h2>맑음 학생들이 고른 좋았던 일</h2>
        {d.goods.map((g) => (
          <div key={g.label} className="col" style={{ gap: 4 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 14 }}><span>{g.label}</span><b>{g.count}명</b></div>
            <div className="bar"><div style={{ width: Math.round((g.count / maxGood) * 100) + "%", background: "#0F7A6B" }} /></div>
          </div>
        ))}
        <span className="small">좋은 소식도 학생에게 한마디 돌려주면 한 주 체크하기 응답률이 올라가요.</span>
      </section>
      <div className="grid g240">
        <Link className="tile" to="/t/board" style={{ flexDirection: "column", alignItems: "flex-start" }}>
          <b>고민 게시판</b><small>채택 대기 {d.board.adopt_waiting}건 · 7일 지난 질문 {d.board.over7}건</small>
        </Link>
        <Link className="tile" to="/t/school" style={{ flexDirection: "column", alignItems: "flex-start" }}>
          <b>학교 코드 · 담당 선생님</b><small>학생에게 학교 코드를 알려 주세요</small>
        </Link>
      </div>
    </>
  );
}

const FILTERS = [["전체", -1], ["확인 전", 0], ["연락함", 1], ["해결", 2]];

export function TAlerts() {
  const toast = useToast();
  const [filter, setFilter] = useState(-1);
  const [d, err, reload, setD] = useLoad(() => api.get("/t/alerts", { status: filter }), [filter]);
  const [sel, setSel] = useState(null);
  const [memo, setMemo] = useState("");
  const a = d?.items.find((x) => x.id === sel) || d?.items[0];
  useEffect(() => { setMemo(a?.memo || ""); }, [a?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading error={err} />;
  const replace = (x) => { setD({ ...d, items: d.items.map((y) => (y.id === x.id ? x : y)) }); reload(); };
  const saveMemo = async () => {
    try { await api.patch(`/t/alerts/${a.id}`, { memo }); replace({ ...a, memo }); toast("메모를 저장했어요"); } catch (x) { toast(x.message); }
  };
  const cnt = (k) => (k < 0 ? d.counts.all : d.counts[String(k)]);
  return (
    <>
      <Head title="한 주 체크 알림" sub="흐림 4점 이상, 안 좋았던 일을 고른 학생, 선생님께 알려 달라고 한 학생, 고민 게시판에 걱정되는 글을 쓴 학생만 여기에 와요. 모든 학생의 한 주 체크는 학생 현황에서 봐요." />
      <div className="tabs">
        {FILTERS.map(([label, k]) => (
          <button key={k} className={"tab" + (filter === k ? " on" : "")} onClick={() => { setFilter(k); setSel(null); }}>{label} {cnt(k)}</button>
        ))}
      </div>
      <div className="row">
        <section className="card wide" style={{ gap: 12 }}>
          <div style={{ overflowX: "auto" }}>
            <table className="tbl">
              <thead><tr><th>학생</th><th>내용</th><th>이번 달 ({d.month_label})</th><th>받은 때</th><th>처리</th></tr></thead>
              <tbody>
                {d.items.length ? d.items.map((x) => (
                  <tr key={x.id} className={a && x.id === a.id ? "sel" : ""}>
                    <td><button className="chip" style={{ fontWeight: 700 }} onClick={() => setSel(x.id)}>{x.name}{x.class_name ? ` (${x.class_name})` : ""}</button></td>
                    <td>{x.reason}</td><td><Dots hist={x.hist} weeks={d.month_weeks} /></td><td className="small">{whenText(x.created_at)}</td>
                    <td><StBtn a={x} onChange={replace} /></td>
                  </tr>
                )) : <tr><td colSpan={5} className="small">해당하는 알림이 없어요.</td></tr>}
              </tbody>
            </table>
          </div>
          <Legend month={d.month_label} weeks={d.month_weeks} />
        </section>
        {a && (
          <aside className="side">
            <section className="card col" style={{ gap: 12 }}>
              <span className="small">{whenText(a.created_at)} · {a.company}</span>
              <h2>{a.name}{a.class_name ? ` (${a.class_name})` : ""}</h2>
              <p style={{ fontSize: 15 }}>{a.reason}</p>
              {a.source === "post" && <Link to={`/t/board?p=${a.ref_id}`} style={{ fontSize: 14, fontWeight: 700 }}>고민 글 보기</Link>}
              <span className="small" style={{ fontWeight: 700 }}>이번 달({d.month_label}) 체크</span><Dots hist={a.hist} weeks={d.month_weeks} />
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}><span className="small" style={{ fontWeight: 700 }}>처리 상태</span><StBtn a={a} onChange={replace} /></div>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <span className="small" style={{ fontWeight: 700 }}>학생 휴대폰</span>
                {a.phone ? <a href={`tel:${a.phone}`} style={{ fontSize: 15, fontWeight: 700 }}>{a.phone}</a> : <span className="small">학생이 번호를 넣지 않았어요</span>}
              </div>
              <label className="field"><span>상담 메모 (선생님만 봐요)</span>
                <textarea rows={4} value={memo} maxLength={2000} onChange={(e) => setMemo(e.target.value)} placeholder="예) 17:50 학생과 통화. 다음 주 월요일 회사 담당자와 면담 예정" />
              </label>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><button className="btn" onClick={saveMemo}>메모 저장</button></div>
            </section>
          </aside>
        )}
      </div>
    </>
  );
}

function boardStat(b) {
  if (b.state === "adopted") return ["채택 완료", "s-green"];
  if (b.state === "closed") return ["닫힘", "s-blue"];
  if (!b.answer_count) return ["답변 대기 " + (b.days + 1) + "일", "s-warm"];
  return ["채택 대기", "s-blue"];
}

// 담당 선생님 코멘트(2026-12-05): 강사 답변과 따로, 채택·인증마크와 상관없음. 남기면 학생에게 알림이 간다.
function TComments({ p, setP, reloadList }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [edit, setEdit] = useState(null);          // { id, body }
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(""); setEdit(null); }, [p.id]);
  const run = async (fn, msg) => {
    setBusy(true);
    try { setP(await fn()); reloadList(); toast(msg); return true; } catch (x) { toast(x.message); return false; } finally { setBusy(false); }
  };
  const add = async () => { if (await run(() => api.post(`/t/posts/${p.id}/comments`, { body: text }), "코멘트를 남겼어요. 학생에게 알림이 가요.")) setText(""); };
  const save = async () => { if (await run(() => api.put(`/t/posts/${p.id}/comments/${edit.id}`, { body: edit.body }), "코멘트를 고쳤어요")) setEdit(null); };
  const del = (c) => { if (window.confirm("이 코멘트를 지울까요?")) run(() => api.del(`/t/posts/${p.id}/comments/${c.id}`), "지웠어요"); };
  return (
    <section className="tcm col" aria-labelledby="tcm-h">
      <h2 id="tcm-h" style={{ fontSize: 16 }}>담당 선생님 코멘트{p.comments.length ? ` ${p.comments.length}개` : ""}</h2>
      <p className="small">코멘트는 학생과 함께 강사에게도 보입니다. 강사에게는 선생님 이름 없이 '담당 선생님'으로만 보여요.</p>
      {p.comments.map((c) => (
        <div key={c.id} className="tcm-item">
          <div className="tcm-meta"><span className="tcm-tag">담당 선생님</span><b>{c.teacher}</b><span className="small">{shortDate(c.created_at)}{c.edited ? " · 고침" : ""}</span></div>
          {edit?.id === c.id ? (
            <>
              <textarea rows={3} maxLength={1000} value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} aria-label="코멘트 고치기" />
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn" style={{ height: 40 }} disabled={busy || !edit.body.trim()} onClick={save}>저장</button>
                <button className="btn ghost" style={{ height: 40 }} onClick={() => setEdit(null)}>취소</button>
              </div>
            </>
          ) : (
            <>
              <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{c.body}</p>
              {c.mine && (
                <div style={{ display: "flex", gap: 6 }}>
                  <button className="chip" onClick={() => setEdit({ id: c.id, body: c.body })}>고치기</button>
                  <button className="chip" onClick={() => del(c)}>지우기</button>
                </div>
              )}
            </>
          )}
        </div>
      ))}
      <label className="field"><span>학생에게 코멘트 남기기</span>
        <textarea rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="예) 내일 점심시간에 교무실로 와서 같이 이야기해 보자. 혼자 고민하지 않아도 돼." />
      </label>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn" style={{ height: 40 }} disabled={busy || !text.trim()} onClick={add}>{busy ? "남기는 중…" : "코멘트 남기기"}</button>
        <span className="small">남기면 학생에게 알림이 가요. 강사님 답변과 달리 채택 대상이 아니에요.</span>
      </div>
    </section>
  );
}

export function TBoard() {
  const toast = useToast();
  const [list, err, reloadList] = useLoad(() => api.get("/t/posts"));
  const [sel, setSel] = useState(() => Number(new URLSearchParams(window.location.search).get("p")) || null);
  const [p, setP] = useState(null);
  useEffect(() => { if (list && !sel && list.items.length) setSel(list.items[0].id); }, [list, sel]);
  useEffect(() => { if (sel) api.get(`/t/posts/${sel}`).then(setP).catch((x) => toast(x.message)); }, [sel, toast]);
  if (!list) return <Loading error={err} />;
  const recommend = async (aid) => {
    if (!window.confirm("이 답변을 선생님 추천으로 채택할까요? 채택 1회로 세요.")) return;
    try { setP(await api.post(`/t/posts/${p.id}/recommend`, { answer_id: aid })); reloadList(); toast("추천했어요"); } catch (x) { toast(x.message); }
  };
  return (
    <>
      <Head title="고민 게시판" sub="우리 학교 학생이 쓴 질문과 강사님 답변을 모두 볼 수 있어요. 비밀글은 없어요." />
      <div className="row">
        <aside className="side" style={{ flex: "1 1 300px" }}>
          {list.items.length ? list.items.map((b) => {
            const s = boardStat(b);
            return (
              <button key={b.id} className={"qitem" + (sel === b.id ? " on" : "")} onClick={() => setSel(b.id)}>
                <span className="small">{b.student}{b.danger ? " · 걱정되는 글" : ""}{b.comment_count ? ` · 선생님 코멘트 ${b.comment_count}` : ""}</span>
                <span style={{ fontSize: 15, fontWeight: 700 }}>{b.title}</span>
                <span style={{ display: "flex", justifyContent: "space-between", width: "100%" }}>
                  <span className="small">{b.state === "answered" || b.state === "waiting" ? b.days + 1 + "일째" : ""}</span>
                  <span className={"stat " + s[1]}>{s[0]}</span>
                </span>
              </button>
            );
          }) : <p className="small">아직 올라온 고민이 없어요.</p>}
          <p className="small" style={{ lineHeight: 1.6 }}>학생이 {list.recommend_days}일 동안 채택하지 않으면 선생님이 도움이 된 답변을 추천할 수 있어요. 교사 추천은 채택 1회로 세요.</p>
        </aside>
        {p && (
          <div className="wide">
            <section className="card col" style={{ gap: 10 }}>
              <span className="small">{p.student}{jobText(p.industry, p.job_role ?? p.job) ? " · " + jobText(p.industry, p.job_role ?? p.job) : ""}</span>
              <h2 style={{ fontSize: 20, lineHeight: 1.5 }}>{p.title}</h2>
              <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{p.body}</p>
            </section>
            {p.danger && <div className="warm"><b>걱정되는 내용이 있어 한 주 체크 알림에도 올라갔어요.</b> 학생에게 먼저 연락해 주세요.</div>}
            {p.ai_state === "done" && (
              <section style={{ background: "#EEF2FF", borderRadius: 16, padding: "16px 20px" }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: "#1A3FA8" }}>AI 첫 답변</span>
                <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{p.ai_answer}</p>
              </section>
            )}
            {p.answers.length ? p.answers.map((a) => (
              <section key={a.id} className={"ans" + (a.adopted ? " picked" : "")}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 8 }}><b>{a.counselor}</b><Badge badge={a.badge} /><span className="small">채택 {a.adopt_count}회</span></span>
                  {a.adopted && <span className="stat s-green">{p.adopted_by === "teacher" ? "교사 추천함" : "학생이 채택함"}</span>}
                </div>
                <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{a.body}</p>
                {p.can_recommend && <button className="btn line" style={{ alignSelf: "flex-start", height: 40 }} onClick={() => recommend(a.id)}>이 답변 교사 추천하기</button>}
              </section>
            )) : <section className="card"><p className="sub">아직 강사님 답변이 없어요. 위험한 내용이면 한 주 체크 알림처럼 학생에게 먼저 연락해 주세요.</p></section>}
            {p.answers.length > 0 && p.state === "answered" && !p.can_recommend && <p className="small">교사 추천은 {list.recommend_days}일이 지나면 열려요. (지금 {p.days + 1}일째)</p>}
            <TComments p={p} setP={setP} reloadList={reloadList} />
          </div>
        )}
      </div>
    </>
  );
}

/** 학생 학적 고치기(학과·반·현장실습 시작일·졸업 연도). 졸업 후 잠긴 학생도 선생님·운영자는 고칠 수 있다(2026-12-06). 선생님·운영자 화면이 같이 쓴다. */
export function StudentEditRow({ s, colSpan, path, depts, onSaved, onCancel }) {
  const toast = useToast();
  const [f, setF] = useState({ department: s.department || "", class_name: s.class_name || "", start_date: s.start_date || "",
    grad_year: s.grad_year ? String(s.grad_year) : "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const row = await api.patch(path, { department: f.department, class_name: f.class_name, start_date: f.start_date || null,
        grad_year: f.grad_year ? Number(f.grad_year) : null });
      onSaved(row);
      toast("저장했어요");
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const box = { flex: "1 1 140px", minWidth: 0 };
  const listId = `dept-${s.id}`;
  return (
    <tr><td colSpan={colSpan}>
      <form className="col" style={{ gap: 10, background: "#F7F9FF", borderRadius: 12, padding: 12 }} onSubmit={save}>
        <b style={{ fontSize: 14 }}>{s.name} 학생 정보 고치기</b>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <label className="field" style={box}><span>학과</span>
            <input value={f.department} maxLength={40} onChange={set("department")} list={depts?.length ? listId : undefined} />
            {depts?.length ? <datalist id={listId}>{depts.map((x) => <option key={x} value={x} />)}</datalist> : null}
          </label>
          <label className="field" style={box}><span>반</span><input value={f.class_name} maxLength={20} onChange={set("class_name")} /></label>
          <label className="field" style={box}><span>현장실습 시작일</span><input type="date" value={f.start_date} onChange={set("start_date")} style={{ minWidth: 0 }} /></label>
          <label className="field" style={box}><span>졸업 연도</span>
            <input type="number" inputMode="numeric" min={2015} max={new Date().getFullYear() + 4} value={f.grad_year} onChange={set("grad_year")} placeholder="예) 2027" />
          </label>
        </div>
        <p className="small">졸업 연도 1월 1일부터 학생은 학과·반·현장실습 시작일을 고칠 수 없어요. 유급·휴학처럼 졸업 연도가 바뀌면 여기서 고쳐 주세요.</p>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" style={{ height: 40 }} disabled={busy}>{busy ? "저장하는 중…" : "저장"}</button>
          <button type="button" className="btn ghost" style={{ height: 40 }} onClick={onCancel}>취소</button>
        </div>
      </form>
    </td></tr>
  );
}

const studentSub = (s) => [s.department, s.class_name].filter(Boolean).join(" · ");

export function TStudents() {
  const [d, err, , setD] = useLoad(() => api.get("/t/students"));
  const [edit, setEdit] = useState(null);
  const [depts, setDepts] = useState([]);
  useEffect(() => { api.get("/departments").then((x) => setDepts(x?.items || [])).catch(() => setDepts([])); }, []);
  if (!d) return <Loading error={err} />;
  const saved = (row) => { setD({ ...d, items: d.items.map((x) => (x.id === row.id ? { ...x, ...row } : x)) }); setEdit(null); };
  return (
    <>
      <Head title="학생 현황" sub="맑음·흐림 한 주 체크 흐름과 기록 습관을 한눈에 봐요. 기록 내용은 보이지 않고, 쓴 날 수만 보여요." />
      <section className="card col">
        <div style={{ overflowX: "auto" }}>
          <table className="tbl">
            <thead><tr><th>학생</th><th>회사</th><th>업종 · 직무</th><th>휴대폰</th><th>이번 달 체크 ({d.month_label})</th><th>이번 주 고른 일</th><th>이번 주 업무일지</th><th></th></tr></thead>
            <tbody>
              {d.items.length ? d.items.map((s) => (
                <Fragment key={s.id}>
                  <tr>
                    <td>
                      <b>{s.name}</b> {studentSub(s) && <span className="small">({studentSub(s)})</span>}
                      <div className="small" style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", marginTop: 2 }}>
                        {s.grad_year ? <span>{s.grad_year}년 졸업{s.locked ? " · 잠김" : ""}</span> : null}
                        <button className="chip" style={{ minHeight: 24 }} onClick={() => setEdit(edit === s.id ? null : s.id)} aria-expanded={edit === s.id}>고치기</button>
                      </div>
                    </td>
                    <td>{s.company}</td>
                    <td className="small">{jobText(s.industry, s.job_role ?? s.job) || "—"}</td>
                    <td>{s.phone ? <a href={`tel:${s.phone}`}>{s.phone}</a> : <span className="small">-</span>}</td>
                    <td><Dots hist={s.hist} weeks={d.month_weeks} /></td>
                    <td className="small" style={{ minWidth: 140 }}>{s.picked}</td>
                    <td>{s.work_days} / 5일</td>
                    <td>{s.miss2 && <span className="stat s-warm">2주 연속 미응답</span>}</td>
                  </tr>
                  {edit === s.id && <StudentEditRow s={s} colSpan={8} path={`/t/students/${s.id}`} depts={depts} onSaved={saved} onCancel={() => setEdit(null)} />}
                </Fragment>
              )) : <tr><td colSpan={8} className="small">아직 학교 코드로 들어온 학생이 없어요. 학교 설정에서 코드를 확인해 학생에게 알려 주세요.</td></tr>}
            </tbody>
          </table>
        </div>
        <Legend month={d.month_label} weeks={d.month_weeks} />
      </section>
    </>
  );
}

export function TSchool({ me }) {
  const toast = useToast();
  const [d, err, reload] = useLoad(() => api.get("/t/school"));
  const [email, setEmail] = useState("");
  if (!d) return <Loading error={err} />;
  const regen = async () => {
    if (!window.confirm("학교 코드를 새로 만들까요? 예전 코드로는 더 들어올 수 없어요(이미 들어온 학생은 그대로예요).")) return;
    try { await api.post("/t/school/code"); reload(); toast("새 코드를 만들었어요"); } catch (x) { toast(x.message); }
  };
  const add = async (e) => {
    e.preventDefault();
    try { await api.post("/t/school/staff", { email }); setEmail(""); reload(); toast("넣었어요. 그 선생님이 로그인하면 선생님 화면이 열려요."); } catch (x) { toast(x.message); }
  };
  const remove = async (s) => {
    if (!window.confirm(`${s.email} 선생님을 담당에서 뺄까요? 바로 학생 정보를 볼 수 없게 돼요.`)) return;
    try { await api.del(`/t/school/staff/${s.id}`); reload(); } catch (x) { toast(x.message); }
  };
  return (
    <>
      <Head title="학교 설정" sub={`${d.name} · 학생 ${d.students}명${d.period_end ? " · 이용 기간 " + d.period_end + "까지" : ""}`} />
      <div className="grid g340">
        <section className="card col" style={{ gap: 14 }}>
          <h2>학교 코드</h2>
          <p style={{ fontSize: 34, fontWeight: 900, letterSpacing: 6, color: "#0F7A6B" }}>{d.code}</p>
          <p className="small" style={{ lineHeight: 1.6 }}>학생은 우리동네 직업계고 계정으로 로그인한 뒤 이 코드를 넣으면 우리 학교로 들어와요. 학교 밖으로 새면 새로 만들어 주세요.</p>
          <button className="btn ghost" style={{ alignSelf: "flex-start" }} onClick={regen}>코드 새로 만들기</button>
        </section>
        <section className="card col" style={{ gap: 12 }}>
          <h2>담당 선생님</h2>
          <p className="small" style={{ lineHeight: 1.6 }}>여기 있는 이메일의 우리동네 직업계고 계정만 선생님 화면을 볼 수 있어요. 학생 이름·회사·휴대폰 번호가 보이니 꼭 필요한 선생님만 넣어 주세요.</p>
          {d.staff.map((s) => (
            <div key={s.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, borderBottom: "1px solid #EEF0F5", padding: "8px 0" }}>
              <span className="col" style={{ gap: 0 }}><b style={{ fontSize: 15 }}>{s.name || "아직 로그인 전"}</b><span className="small">{s.email}</span></span>
              {s.me ? <span className="small">나</span> : <button className="chip" onClick={() => remove(s)}>빼기</button>}
            </div>
          ))}
          <form style={{ display: "flex", gap: 8, alignItems: "flex-end" }} onSubmit={add}>
            <label className="field" style={{ flex: 1 }}><span>선생님 이메일 넣기</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="teacher@school.kr" /></label>
            <button className="btn">넣기</button>
          </form>
        </section>
      </div>
      <p className="small">{me.name} 선생님의 휴대폰 번호와 문자 알림은 <Link to="/me">내 정보</Link>에서 바꿔요. 위험 신호가 들어오면 메일(켜 두면 문자도)로 바로 알려 드려요.</p>
    </>
  );
}

// ── 2·3차(2026-12-06): 학교 일정·출근길 한마디·노동법 질문 통계·영상 시청. 메뉴는 서버 기능 스위치가 켜졌을 때만 보인다. ──
const WDN = "일월화수목금토";
const todayYmd = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const dLabel = (s) => { const [y, m, d] = s.split("-").map(Number); return `${m}/${d} (${WDN[new Date(y, m - 1, d).getDay()]})`; };
const rangeText = (e) => (e.end && e.end !== e.date ? `${dLabel(e.date)} ~ ${dLabel(e.end)}` : dLabel(e.date));

// 학교 일정: 같은 학교 선생님 누구나 넣고 고친다. 학생 인생플랜 달력에 [학교]로 보인다.
export function TEvents() {
  const toast = useToast();
  const [showPast, setShowPast] = useState(false);
  const today = todayYmd();
  const [d, err, reload] = useLoad(() => api.get("/t/school-events", showPast ? {} : { from: today }), [showPast]);
  const blank = { date: today, end: today, text: "" };
  const [f, setF] = useState(blank);
  const [edit, setEdit] = useState(null);         // 고치는 일정 id
  const [busy, setBusy] = useState(false);
  if (!d) return <Loading error={err} />;
  const body = () => ({ date: f.date, text: f.text.trim(), end: f.end && f.end !== f.date ? f.end : null });
  const submit = async (e) => {
    e.preventDefault();
    if (!f.text.trim()) return toast("일정 내용을 적어 주세요.");
    if (f.end && f.end < f.date) return toast("끝 날짜가 시작보다 빨라요.");
    setBusy(true);
    try {
      if (edit) await api.put(`/t/school-events/${edit}`, body());
      else await api.post("/t/school-events", body());
      toast(edit ? "일정을 고쳤어요" : "학교 일정을 넣었어요. 학생 인생플랜 달력에 [학교]로 보여요.");
      setF(blank); setEdit(null); reload();
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const del = async (e) => {
    if (!window.confirm(`'${e.text}' 일정을 지울까요? 학생 달력에서도 사라져요.`)) return;
    try { await api.del(`/t/school-events/${e.id}`); if (edit === e.id) { setEdit(null); setF(blank); } reload(); toast("지웠어요"); } catch (x) { toast(x.message); }
  };
  return (
    <>
      <Head title="학교 일정" sub="현장실습 중간 점검, 학교 방문일처럼 학생이 알아야 할 일정을 넣어요. 학생 인생플랜 달력에 [학교]로 보여요." />
      <div className="row">
        <section className="card wide" style={{ gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <h2>{showPast ? "모든 학교 일정" : "다가오는 학교 일정"} {d.items.length}개</h2>
            <button className={"chip" + (showPast ? " on" : "")} aria-pressed={showPast} onClick={() => setShowPast(!showPast)}>지난 일정도 보기</button>
          </div>
          {d.items.length ? d.items.map((e) => (
            <div key={e.id} style={{ display: "flex", gap: 14, padding: "10px 0", borderBottom: "1px solid #EEF0F5", alignItems: "center", flexWrap: "wrap" }}>
              <span className="small" style={{ minWidth: 150, fontWeight: 700 }}>{rangeText(e)}</span>
              <span className="col" style={{ gap: 2, flex: 1, minWidth: 160 }}>
                <span style={{ fontSize: 15 }}>{e.text}</span>
                {e.created_by && <span className="small">{e.created_by} 선생님이 넣음</span>}
              </span>
              <span style={{ display: "flex", gap: 6 }}>
                <button className="chip" onClick={() => { setEdit(e.id); setF({ date: e.date, end: e.end || e.date, text: e.text }); }}>고치기</button>
                <button className="chip" onClick={() => del(e)}>지우기</button>
              </span>
            </div>
          )) : <p className="small">아직 넣은 학교 일정이 없어요.</p>}
        </section>
        <aside className="side">
          <form className="card col" style={{ gap: 12, boxShadow: edit ? "0 0 0 2px #0F7A6B" : undefined }} onSubmit={submit}>
            <h2 style={{ fontSize: 16 }}>{edit ? "학교 일정 고치기" : "학교 일정 넣기"}</h2>
            <label className="field"><span>내용</span><input type="text" maxLength={120} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} placeholder="예) 현장실습 중간 점검" /></label>
            <div style={{ display: "flex", gap: 8, alignItems: "flex-end" }}>
              <label className="field" style={{ flex: 1 }}><span>시작 날짜</span><input type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value, end: f.end < e.target.value ? e.target.value : f.end })} /></label>
              <span style={{ paddingBottom: 12 }}>~</span>
              <label className="field" style={{ flex: 1 }}><span>끝 날짜</span><input type="date" required min={f.date} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></label>
            </div>
            <p className="small">하루 일정이면 두 날짜를 같게 두세요.</p>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" disabled={busy}>{edit ? "고친 내용 저장" : "넣기"}</button>
              {edit && <button type="button" className="btn ghost" onClick={() => { setEdit(null); setF(blank); }}>취소</button>}
            </div>
          </form>
        </aside>
      </div>
    </>
  );
}

// 출근길 한마디: 고전 명언이 날마다 자동으로 나가고, 선생님이 날짜를 골라 우리 학교 한마디를 넣으면 그날은 그 한마디가 먼저 나온다.
export function TQuotes() {
  const toast = useToast();
  const today = todayYmd();
  const [month, setMonth] = useState(today.slice(0, 7));
  const [d, err, reload] = useLoad(() => api.get("/t/quotes", { month }), [month]);
  const blank = { date: today, text: "", source: "" };
  const [f, setF] = useState(blank);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  if (!d) return <Loading error={err} />;
  const shift = (n) => { const [y, m] = month.split("-").map(Number); const x = new Date(y, m - 1 + n, 1); setMonth(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`); };
  const submit = async (e) => {
    e.preventDefault();
    if (!f.text.trim()) return toast("한마디를 적어 주세요.");
    const body = { date: f.date, text: f.text.trim() };
    if (f.source.trim()) body.source = f.source.trim();
    setBusy(true);
    try {
      if (edit) await api.put(`/t/quotes/${edit}`, body); else await api.post("/t/quotes", body);
      toast(edit ? "한마디를 고쳤어요" : "선생님 한마디를 예약했어요");
      setF(blank); setEdit(null); reload();
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const del = async (q) => {
    if (!window.confirm("이 한마디를 지울까요? 그날은 자동 명언이 나가요.")) return;
    try { await api.del(`/t/quotes/${q.id}`); if (edit === q.id) { setEdit(null); setF(blank); } reload(); toast("지웠어요"); } catch (x) { toast(x.message); }
  };
  return (
    <>
      <Head title="출근길 한마디" sub="저작권 걱정 없는 고전 명언이 날마다 자동으로 나가요. 날짜를 골라 선생님 한마디를 넣으면 그날 학생 홈에 먼저 보여요." />
      <div className="row">
        <section className="card wide" style={{ gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <h2>{Number(d.month.slice(0, 4))}년 {Number(d.month.slice(5))}월에 나갈 한마디</h2>
            <span style={{ display: "flex", gap: 6 }}>
              <button className="chip" onClick={() => shift(-1)}>‹ 이전 달</button>
              <button className="chip" onClick={() => shift(1)}>다음 달 ›</button>
            </span>
          </div>
          {d.days.map((q) => {
            const mine = q.by === "teacher" && q.id;
            const future = q.date >= today;
            return (
              <div key={q.date} style={{ display: "flex", gap: 14, padding: "10px 0", borderBottom: "1px solid #EEF0F5", alignItems: "baseline", flexWrap: "wrap", opacity: future ? 1 : 0.6 }}>
                <span className="small" style={{ minWidth: 76, fontWeight: 700 }}>{dLabel(q.date)}</span>
                <span className="col" style={{ gap: 2, flex: 1, minWidth: 180 }}>
                  {mine && <span className="tcm-tag" style={{ alignSelf: "flex-start" }}>선생님 한마디{q.teacher ? ` · ${q.teacher}` : ""}</span>}
                  <span style={{ fontSize: 15, whiteSpace: "pre-wrap" }}>{q.text}</span>
                  <span className="small">{q.source}</span>
                </span>
                {future && (mine ? (
                  <span style={{ display: "flex", gap: 6 }}>
                    <button className="chip" onClick={() => { setEdit(q.id); setF({ date: q.date, text: q.text, source: q.source || "" }); }}>고치기</button>
                    <button className="chip" onClick={() => del(q)}>지우기</button>
                  </span>
                ) : <button className="chip" onClick={() => { setEdit(null); setF({ ...blank, date: q.date }); }}>이 날 한마디 넣기</button>)}
              </div>
            );
          })}
        </section>
        <aside className="side">
          <form className="card col" style={{ gap: 12, boxShadow: edit ? "0 0 0 2px #0F7A6B" : undefined }} onSubmit={submit}>
            <h2 style={{ fontSize: 16 }}>{edit ? "선생님 한마디 고치기" : "선생님 한마디 더하기 (선택)"}</h2>
            <label className="field"><span>날짜</span><input type="date" required min={today} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
            <label className="field"><span>한마디</span><textarea rows={3} maxLength={200} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} placeholder="예) 이번 주도 잘 버텨 줘서 고마워요. 힘든 일은 언제든 말해 주세요." /></label>
            <label className="field"><span>보내는 사람</span><input type="text" maxLength={60} value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} placeholder="비우면 '담당 선생님'" /></label>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" disabled={busy}>{edit ? "고친 내용 저장" : "예약하기"}</button>
              {edit && <button type="button" className="btn ghost" onClick={() => { setEdit(null); setF(blank); }}>취소</button>}
            </div>
            <p className="small">하루에 우리 학교 한마디는 하나예요. 이미 있는 날이면 고치기를 써 주세요. "참고 버텨라" 같은 말은 피해 주세요.</p>
          </form>
        </aside>
      </div>
    </>
  );
}

const PERIODS = [["month", "이번 달"], ["3months", "최근 3개월"], ["all", "전체"]];

// 노동법 질문 통계: 주제별 조회 수만. 누가 물었는지·질문 글은 서버가 저장하지 않고, 적은 수는 서버가 목록에서 빼고 hidden_small 로만 센다.
export function TLabor() {
  const [period, setPeriod] = useState("month");
  const [d, err] = useLoad(() => api.get("/t/stats/labor", { period }), [period]);
  return (
    <>
      <Head title="노동법 질문" sub="학생들이 '노동법 궁금해요'에서 물어본 주제별 조회 수예요. 누가 물었는지, 무엇을 물었는지는 보이지 않아요." />
      <div className="seg" role="group" aria-label="기간">
        {PERIODS.map(([k, l]) => <button key={k} className={period === k ? "on" : ""} aria-pressed={period === k} onClick={() => setPeriod(k)}>{l}</button>)}
      </div>
      {!d ? <Loading error={err} /> : (
        <section className="card col" style={{ gap: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}><h2>질문 주제</h2><span className="sub">모두 {typeof d.total === "number" ? `${d.total}건` : d.total}</span></div>
          {d.topics.length ? (() => {
            const max = Math.max(1, ...d.topics.map((t) => t.count || 0));
            return d.topics.map((t) => (
              <div key={t.key} className="col" style={{ gap: 4 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 14 }}><span>{t.label}</span><b>{t.count == null ? "적어서 가림" : `${t.count}건`}</b></div>
                <div className="bar"><div style={{ width: Math.round(((t.count || 0) / max) * 100) + "%" }} /></div>
              </div>
            ));
          })() : <p className="small">이 기간에는 아직 질문이 없어요.</p>}
          <span className="small" style={{ lineHeight: 1.6 }}>
            학생이 누군지 짐작되지 않도록 {d.min_count}건이 안 되는 주제는 목록에서 빼고 보여요{d.hidden_small && d.hidden_small !== "없음" ? (typeof d.hidden_small === "number" ? ` (이번에 뺀 질문 ${d.hidden_small}건, 모두 건수에는 들어가요)` : " (이번에 뺀 질문이 있어요, 모두 건수에는 들어가요)") : ""}. 질문이 많은 주제는 수업·상담 때 공식 자료로 한 번 더 짚어 주세요.
          </span>
        </section>
      )}
    </>
  );
}

// 영상 시청: '시청해에서 보기'를 누른 학생 수(같은 학생은 한 번만). 실제로 끝까지 봤는지는 알 수 없다.
export function TVideos() {
  const [d, err] = useLoad(() => api.get("/t/stats/videos"));
  if (!d) return <Loading error={err} />;
  const all = Math.max(1, d.students_total);
  return (
    <>
      <Head title="영상 시청" sub="출근해 영상(시청해 연결)을 보러 간 우리 학교 학생 수예요. 누가 봤는지는 보이지 않아요." />
      <div className="grid g340">
        {d.items.map((v) => (
          <section key={v.key} className="card col" style={{ gap: 10 }}>
            <h2 style={{ fontSize: 17 }}>{v.title}</h2>
            <div style={{ display: "flex", justifyContent: "space-between" }}><span className="sub">보러 간 학생</span><b>{v.students} / {d.students_total}명</b></div>
            <div className="bar"><div style={{ width: Math.min(100, Math.round((v.students / all) * 100)) + "%" }} /></div>
          </section>
        ))}
      </div>
      <p className="small">'시청해에서 보기'를 누른 학생을 한 번씩만 세요. 시청해에서 끝까지 봤는지는 알 수 없어요.</p>
    </>
  );
}

// ── 학생 이력관리(2026-12-06): 학생이 '선생님께 보이기'를 켠 이력서·자기소개서만 읽기 전용으로 보고 코멘트를 남긴다. ──
// API: GET /t/resumes(목록), GET /t/resumes/{sid}, POST /t/resumes/{sid}/comments {target, target_id?, question_key?, body},
//      PUT·DELETE /t/resumes/{sid}/comments/{cid} — 코멘트 요청은 학생 상세 전체를 돌려준다.
// 코멘트는 선생님 1명당 이력서 1개·자기소개서 전체 1개·문항마다 1개. 문자·메일 알림 없음.
const ymText = (ym) => (ym ? `${Number(ym.slice(0, 4))}.${ym.slice(5, 7)}` : "");
const ymRange = (s, e, now = "지금까지") => [ymText(s), e ? ymText(e) : s ? now : ""].filter(Boolean).join(" ~ ");

/** 코멘트 한 자리(이력서 전체·자소서 전체·자소서 문항 하나). 고치기·지우기는 내가 쓴 것만. */
function TRComments({ list, title, placeholder, send }) {
  const [text, setText] = useState("");
  const [edit, setEdit] = useState(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const mineExists = list.some((c) => c.mine);
  const go = async (method, cid, body, msg) => { setBusy(true); const ok = await send(method, cid, body, msg); setBusy(false); return ok; };
  return (
    <div className="tcm col">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <b style={{ fontSize: 14 }}>{title}{list.length ? ` ${list.length}개` : ""}</b>
        {!open && !mineExists && <button className="chip" onClick={() => setOpen(true)}>코멘트 남기기</button>}
      </div>
      {list.map((c) => (
        <div key={c.id} className="tcm-item">
          <div className="tcm-meta"><span className="tcm-tag">담당 선생님</span><b>{c.teacher_name}</b>
            <span className="small">{shortDate(c.created_at)}{c.updated_at && c.updated_at !== c.created_at ? " · 고침" : ""}</span></div>
          {edit?.id === c.id ? (
            <>
              <textarea rows={3} maxLength={1000} value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} aria-label="코멘트 고치기" />
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn" style={{ height: 40 }} disabled={busy || !edit.body.trim()}
                  onClick={async () => { if (await go("put", c.id, edit.body.trim(), "코멘트를 고쳤어요")) setEdit(null); }}>저장</button>
                <button className="btn ghost" style={{ height: 40 }} onClick={() => setEdit(null)}>취소</button>
              </div>
            </>
          ) : (
            <>
              <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{c.body}</p>
              {c.mine && (
                <div style={{ display: "flex", gap: 6 }}>
                  <button className="chip" onClick={() => setEdit({ id: c.id, body: c.body })}>고치기</button>
                  <button className="chip" disabled={busy} onClick={() => { if (window.confirm("이 코멘트를 지울까요?")) go("del", c.id, null, "지웠어요"); }}>지우기</button>
                </div>
              )}
            </>
          )}
        </div>
      ))}
      {open && (
        <>
          <textarea rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} aria-label={title + " 남기기"} />
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn" style={{ height: 40 }} disabled={busy || !text.trim()}
              onClick={async () => { if (await go("post", null, text.trim(), "코멘트를 남겼어요")) { setText(""); setOpen(false); } }}>{busy ? "남기는 중…" : "코멘트 남기기"}</button>
            <button className="btn ghost" style={{ height: 40 }} onClick={() => { setOpen(false); setText(""); }}>닫기</button>
            <span className="small">학생 이력관리 화면에만 보여요(문자·메일 알림 없음).</span>
          </div>
        </>
      )}
    </div>
  );
}

function TResumeView({ r }) {
  const L = (k) => r[k] || [];
  return (
    <section className="card col" style={{ gap: 14 }}>
      <h2>이력서</h2>
      <div className="col" style={{ gap: 2 }}>
        <b style={{ fontSize: 16 }}>{r.name}</b>
        <span className="small">{[r.phone, r.email].filter(Boolean).join(" · ")}</span>
        {r.headline && <span style={{ fontSize: 15 }}>{r.headline}</span>}
      </div>
      {r.intro && <p className="rs-view">{r.intro}</p>}
      {[["학력", L("educations").map((x) => [`${x.school}${x.major ? " · " + x.major : ""}`, [ymRange(x.start, x.end, "재학 중"), x.status].filter(Boolean).join(" · "), ""])],
        ["현장실습·근무 경력", L("careers").map((x) => [`${x.company}${x.role ? " · " + x.role : ""}`, ymRange(x.start, x.end), x.duties])],
        ["자격증", L("certificates").map((x) => [x.name, [x.issuer, ymText(x.acquired)].filter(Boolean).join(" · "), ""])],
        ["수상·활동", L("activities").map((x) => [x.title, [x.org, ymRange(x.start, x.end)].filter(Boolean).join(" · "), x.detail])],
      ].map(([title, rows]) => (
        <div key={title} className="col" style={{ gap: 4 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>{title}</span>
          {rows.length ? rows.map((x, i) => (
            <div key={i} className="rs-item"><b style={{ fontSize: 15 }}>{x[0]}</b>{x[1] && <span className="small">{x[1]}</span>}{x[2] && <span className="rs-view" style={{ fontSize: 14 }}>{x[2]}</span>}</div>
          )) : <span className="small">적은 내용이 없어요.</span>}
        </div>
      ))}
      <div className="col" style={{ gap: 4 }}>
        <span style={{ fontSize: 14, fontWeight: 700 }}>보유 기술</span>
        {L("skills").length ? <p className="rs-view">{L("skills").join(", ")}</p> : <span className="small">적은 내용이 없어요.</span>}
      </div>
      {r.updated_at ? <span className="small">{shortDate(r.updated_at)} 저장</span> : <span className="small">아직 저장한 내용이 없어요.</span>}
    </section>
  );
}

export function TResumes() {
  const toast = useToast();
  const [list, err] = useLoad(() => api.get("/t/resumes"));
  const [sel, setSel] = useState(null);
  const [d, setD] = useState(null);
  const [dErr, setDErr] = useState("");
  // 보이기를 켠 학생만(이력서 또는 자기소개서 한 편 이상)
  const shown = (list?.items || []).filter((s) => s.resume_shared || s.shared_cover_letters > 0);
  useEffect(() => { if (!sel && shown.length) setSel(shown[0].member_id); }, [list]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!sel) return;
    setD(null); setDErr("");
    api.get(`/t/resumes/${sel}`).then(setD).catch((x) => setDErr(x.message));
  }, [sel]);
  if (!list) return <Loading error={err} />;

  // 코멘트 남기기·고치기·지우기. 응답(학생 상세 전체)으로 바꾼다.
  const send = (where) => async (method, cid, body, msg) => {
    const base = `/t/resumes/${sel}/comments`;
    try {
      const r = method === "post" ? await api.post(base, { ...where, body })
        : method === "put" ? await api.put(`${base}/${cid}`, { body })
        : await api.del(`${base}/${cid}`);
      if (r) setD(r);
      toast(msg); return true;
    } catch (x) {
      toast(x.message);
      // 학생이 그 사이 보이기를 껐으면 지금 보이는 내용으로 다시 읽는다(다 꺼졌으면 안내 문장이 나온다)
      if (x.code === "not_shared") {
        api.get(`/t/resumes/${sel}`).then(setD).catch((e) => { setD(null); setDErr(e.message); });
      }
      return false;
    }
  };
  const cm = d?.comments || [];
  const qs = d?.questions || [];

  return (
    <>
      <Head title="학생 이력관리" sub="학생이 '선생님께 보이기'를 켠 이력서·자기소개서만 보여요. 고칠 수는 없고 코멘트만 남길 수 있어요(학생 화면에만 보여요)." />
      <div className="row">
        <aside className="side" style={{ flex: "1 1 280px" }}>
          {shown.length ? shown.map((s) => (
            <button key={s.member_id} className={"qitem" + (sel === s.member_id ? " on" : "")} onClick={() => setSel(s.member_id)}>
              <span style={{ fontSize: 15, fontWeight: 700 }}>{s.name}</span>
              <span className="small">{[studentSub(s), s.resume_shared ? "이력서" : "", s.shared_cover_letters ? `자기소개서 ${s.shared_cover_letters}편` : "",
                s.comment_count ? `코멘트 ${s.comment_count}` : ""].filter(Boolean).join(" · ")}</span>
            </button>
          )) : <section className="card"><p className="sub">아직 선생님께 보이기를 켠 학생이 없어요. 학생이 이력관리 화면에서 켜면 여기에 나와요.</p></section>}
        </aside>
        {sel && (
          <div className="wide">
            {!d ? <Loading error={dErr} /> : (
              <>
                <section className="card col" style={{ gap: 4 }}>
                  <h2>{d.student?.name}</h2>
                  <span className="small">{studentSub(d.student || {})}</span>
                </section>
                {d.resume ? (
                  <>
                    <TResumeView r={d.resume} />
                    <TRComments list={cm.filter((c) => c.target === "resume")} title="이력서 코멘트" send={send({ target: "resume" })}
                      placeholder="예) 자격증 칸에 딴 달을 꼭 적어 두자. 경력의 한 일은 숫자로 쓰면 더 잘 보여." />
                  </>
                ) : <section className="card"><p className="sub">이력서는 보이기를 꺼 두었어요.</p></section>}
                {(d.cover_letters || []).length ? d.cover_letters.map((L) => {
                  const lc = cm.filter((c) => c.target === "cover_letter" && c.target_id === L.id);
                  return (
                    <section key={L.id} className="card col" style={{ gap: 14 }}>
                      <h2>자기소개서 · {L.title}</h2>
                      <span className="small">{[L.target_company && `지원할 회사 ${L.target_company}`, `${shortDate(L.updated_at)} 저장`].filter(Boolean).join(" · ")}</span>
                      <TRComments list={lc.filter((c) => !c.question_key)} title="자기소개서 전체 코멘트" send={send({ target: "cover_letter", target_id: L.id })}
                        placeholder="예) 전체적으로 경험이 잘 드러나. 지원동기에 회사 이야기를 한 줄 더 넣어 보자." />
                      {qs.map((q, i) => {
                        const a = L.answers?.[q.key] || "";
                        const qc = lc.filter((c) => c.question_key === q.key);
                        return (
                          <div key={q.key} className="col" style={{ gap: 8, borderTop: "1px solid #EEF0F5", paddingTop: 12 }}>
                            <b style={{ fontSize: 15 }}>{i + 1}. {q.label}</b>
                            {a ? <p className="rs-view">{a}</p> : <span className="small">아직 쓰지 않았어요.</span>}
                            {a || qc.length
                              ? <TRComments list={qc} title="이 문항 코멘트" send={send({ target: "cover_letter", target_id: L.id, question_key: q.key })}
                                  placeholder="예) 이 경험에서 내가 한 행동을 한 줄 더 적어 보자." />
                              : null}
                          </div>
                        );
                      })}
                    </section>
                  );
                }) : <section className="card"><p className="sub">자기소개서는 보이기를 켠 것이 없어요.</p></section>}
              </>
            )}
          </div>
        )}
      </div>
    </>
  );
}
