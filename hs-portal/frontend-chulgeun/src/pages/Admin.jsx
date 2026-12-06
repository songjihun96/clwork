// 운영자 화면: 학교 열기 · 담당 선생님 · 학생 학적 고치기 · 알림 조건 · 상담 강사 · 답변 숨기기
import { Fragment, useState } from "react";
import { api } from "../api.js";
import { Badge, Head, Loading, useLoad, useToast } from "../ui.jsx";
import { StudentEditRow } from "./Teacher.jsx";

const TABS = [["schools", "학교"], ["students", "학생"], ["rules", "알림 조건"], ["counselors", "상담 강사"], ["answers", "답변 관리"]];

export default function Admin() {
  const [tab, setTab] = useState("schools");
  const [stats] = useLoad(() => api.get("/admin/stats"));
  return (
    <>
      <Head title="출근해 운영" sub={stats ? `학교 ${stats.schools} · 학생 ${stats.students} · 선생님 ${stats.teachers} · 강사 ${stats.counselors} · 고민 글 ${stats.posts} · 확인 전 알림 ${stats.alerts_open} · 알림 실패 ${stats.notify_fail_7d}` : ""} />
      <div className="tabs">{TABS.map(([k, l]) => <button key={k} className={"tab" + (tab === k ? " on" : "")} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "schools" && <Schools />}
      {tab === "students" && <Students />}
      {tab === "rules" && <Rules />}
      {tab === "counselors" && <Counselors />}
      {tab === "answers" && <Answers />}
    </>
  );
}

function Schools() {
  const toast = useToast();
  const [d, err, reload] = useLoad(() => api.get("/admin/schools"));
  const [f, setF] = useState({ name: "", udj_school_id: null, period_end: "", teachers: "" });
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  if (!d) return <Loading error={err} />;
  const search = async () => {
    try { setFound((await api.get("/admin/udj-schools", { q })).items || []); } catch (x) { toast(x.message); }
  };
  const create = async (e) => {
    e.preventDefault();
    try {
      await api.post("/admin/schools", { ...f, teachers: f.teachers.split(/[\s,]+/).filter(Boolean) });
      setF({ name: "", udj_school_id: null, period_end: "", teachers: "" }); setFound([]); reload(); toast("학교를 열었어요");
    } catch (x) { toast(x.message); }
  };
  const patch = async (s, body, msg) => { try { await api.patch(`/admin/schools/${s.id}`, body); reload(); toast(msg); } catch (x) { toast(x.message); } };
  const addT = async (s) => {
    const e = window.prompt(`${s.name} 담당 선생님 이메일`);
    if (!e) return;
    try { await api.post(`/admin/schools/${s.id}/staff`, { email: e }); reload(); } catch (x) { toast(x.message); }
  };
  const delT = async (s, e) => {
    if (!window.confirm(`${e} 을(를) 담당에서 뺄까요?`)) return;
    try { await api.del(`/admin/schools/${s.id}/staff`, { email: e }); reload(); } catch (x) { toast(x.message); }
  };
  return (
    <div className="row">
      <section className="card wide" style={{ gap: 12 }}>
        <div style={{ overflowX: "auto" }}>
          <table className="tbl">
            <thead><tr><th>학교</th><th>코드</th><th>학생</th><th>담당 선생님</th><th>이용 기간</th><th></th></tr></thead>
            <tbody>
              {d.items.map((s) => (
                <tr key={s.id}>
                  <td><b>{s.name}</b>{!s.active && <span className="stat s-warm" style={{ marginLeft: 6 }}>멈춤</span>}</td>
                  <td style={{ fontWeight: 700, letterSpacing: 2 }}>{s.code}</td>
                  <td>{s.students}</td>
                  <td className="small">{s.teachers.map((e) => <div key={e}>{e} <button className="chip" style={{ minHeight: 24 }} onClick={() => delT(s, e)}>빼기</button></div>)}
                    <button className="chip" onClick={() => addT(s)}>+ 넣기</button></td>
                  <td><input type="date" defaultValue={s.period_end || ""} onBlur={(e) => e.target.value !== (s.period_end || "") && patch(s, { period_end: e.target.value }, "이용 기간을 바꿨어요")} style={{ border: "1px solid #DDE1EA", borderRadius: 8, padding: 6 }} /></td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <button className="chip" onClick={() => patch(s, { active: !s.active }, s.active ? "멈췄어요" : "다시 열었어요")}>{s.active ? "멈추기" : "다시 열기"}</button>{" "}
                    <button className="chip" onClick={() => window.confirm("코드를 새로 만들까요?") && patch(s, { new_code: true }, "새 코드를 만들었어요")}>코드 새로</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <aside className="side">
        <form className="card col" style={{ gap: 12 }} onSubmit={create}>
          <h2>학교 열기</h2>
          <div style={{ display: "flex", gap: 8, alignItems: "flex-end" }}>
            <label className="field" style={{ flex: 1 }}><span>우리동네 직업계고에서 찾기</span><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="학교 이름" /></label>
            <button type="button" className="btn ghost" onClick={search}>찾기</button>
          </div>
          {found.slice(0, 8).map((s) => (
            <button type="button" key={s.id} className={"chk" + (f.udj_school_id === s.id ? " on" : "")} onClick={() => setF({ ...f, name: s.name, udj_school_id: s.id })}>
              <span className="box">{f.udj_school_id === s.id ? "✓" : ""}</span>{s.name} <span className="small">{s.region || s.sido || ""}</span>
            </button>
          ))}
          <label className="field"><span>학교 이름</span><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></label>
          <label className="field"><span>이용 끝나는 날(졸업 후 1년 포함)</span><input type="date" value={f.period_end} onChange={(e) => setF({ ...f, period_end: e.target.value })} /></label>
          <label className="field"><span>담당 선생님 이메일(쉼표·줄바꿈)</span><textarea rows={3} value={f.teachers} onChange={(e) => setF({ ...f, teachers: e.target.value })} /></label>
          <button className="btn">열기</button>
        </form>
      </aside>
    </div>
  );
}

// 학생 학적(학과·반·현장실습 시작일·졸업 연도) 고치기 — 졸업 후 잠긴 학생 보정용(2026-12-06).
// 회사 이름·휴대폰은 운영자에게 보이지 않는다(회사 이름은 학생과 담당 선생님만, 2026-12-03 결정).
function Students() {
  const toast = useToast();
  const [schools] = useLoad(() => api.get("/admin/schools"));
  const [schoolId, setSchoolId] = useState("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState(null);
  const [edit, setEdit] = useState(null);
  const load = async (e) => {
    e?.preventDefault();
    if (!schoolId) return;
    try { setItems((await api.get("/admin/students", { school_id: schoolId, q })).items || []); setEdit(null); } catch (x) { toast(x.message); }
  };
  const saved = (row) => { setItems(items.map((x) => (x.id === row.id ? { ...x, ...row } : x))); setEdit(null); };
  return (
    <section className="card col" style={{ gap: 12 }}>
      <form style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }} onSubmit={load}>
        <label className="field" style={{ flex: "1 1 200px", minWidth: 0 }}><span>학교</span>
          <select value={schoolId} onChange={(e) => { setSchoolId(e.target.value); setItems(null); }}>
            <option value="">고르기</option>
            {(schools?.items || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 160px", minWidth: 0 }}><span>이름 찾기 (선택)</span><input value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <button className="btn" disabled={!schoolId}>보기</button>
      </form>
      <p className="small">졸업 연도 1월 1일부터 학생은 학과·반·현장실습 시작일을 고칠 수 없어요. 담당 선생님이나 운영자가 여기서 고쳐요. 회사 이름·휴대폰은 보이지 않아요.</p>
      {items && (
        <div style={{ overflowX: "auto" }}>
          <table className="tbl">
            <thead><tr><th>학생</th><th>이메일</th><th>학과</th><th>반</th><th>현장실습 시작일</th><th>졸업 연도</th><th></th></tr></thead>
            <tbody>
              {items.length ? items.map((s) => (
                <Fragment key={s.id}>
                  <tr>
                    <td><b>{s.name}</b></td>
                    <td className="small">{s.email}</td>
                    <td>{s.department || <span className="small">-</span>}</td>
                    <td>{s.class_name || <span className="small">-</span>}</td>
                    <td>{s.start_date || <span className="small">-</span>}</td>
                    <td>{s.grad_year || <span className="small">-</span>}{s.locked && <span className="stat s-warm" style={{ marginLeft: 6 }}>잠김</span>}</td>
                    <td><button className="chip" onClick={() => setEdit(edit === s.id ? null : s.id)} aria-expanded={edit === s.id}>고치기</button></td>
                  </tr>
                  {edit === s.id && <StudentEditRow s={s} colSpan={7} path={`/admin/students/${s.id}`} depts={[]} onSaved={saved} onCancel={() => setEdit(null)} />}
                </Fragment>
              )) : <tr><td colSpan={7} className="small">학생이 없어요.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Rules() {
  const toast = useToast();
  const [d, err, , setD] = useLoad(() => api.get("/admin/rules"));
  if (!d) return <Loading error={err} />;
  const r = d.rules;
  const set = (k, v) => setD({ ...d, rules: { ...r, [k]: v } });
  const save = async () => { try { await api.put("/admin/rules", r); toast("저장했어요"); } catch (x) { toast(x.message); } };
  const Chk = ({ k, children }) => (
    <button className={"chk" + (r[k] ? " on" : "")} aria-pressed={!!r[k]} onClick={() => set(k, !r[k])}><span className="box">{r[k] ? "✓" : ""}</span>{children}</button>
  );
  return (
    <section className="card col" style={{ maxWidth: 760, gap: 12 }}>
      <h2>선생님께 알리는 조건(흐림일 때)</h2>
      <p className="small">작업지시서 3-② 가정값이에요. 학교 의견을 받아 바꿔요. 고민 게시판의 걱정되는 글은 이 조건과 상관없이 늘 알려요.</p>
      <label className="field" style={{ maxWidth: 260 }}><span>흐림 나쁨 점수가 이 값 이상(0이면 끔)</span>
        <input type="number" min={0} max={5} value={r.cloud_min} onChange={(e) => set("cloud_min", Number(e.target.value))} />
      </label>
      <Chk k="any_risk">안 좋았던 일을 하나라도 고르면</Chk>
      <Chk k="help_teacher">'선생님께 알려 주세요'를 고르면</Chk>
      <button className="btn" style={{ alignSelf: "flex-start" }} onClick={save}>저장하기</button>
    </section>
  );
}

function Counselors() {
  const toast = useToast();
  const [d, err, reload] = useLoad(() => api.get("/admin/counselors"));
  if (!d) return <Loading error={err} />;
  const toggle = async (c) => {
    if (!window.confirm(c.blocked ? "다시 답할 수 있게 할까요?" : "이 강사가 더 답하지 못하게 막을까요?")) return;
    try { await api.patch(`/admin/counselors/${c.id}`, { blocked: !c.blocked }); reload(); } catch (x) { toast(x.message); }
  };
  return (
    <section className="card col">
      <div style={{ overflowX: "auto" }}>
        <table className="tbl">
          <thead><tr><th>강사</th><th>이메일</th><th>답변</th><th>채택</th><th>최근 로그인</th><th></th></tr></thead>
          <tbody>
            {d.items.length ? d.items.map((c) => (
              <tr key={c.id}>
                <td><b>{c.name}</b> {c.certified && <span className="small">인증강사</span>} {c.gangsa_inactive && <span className="stat s-warm">강사잇다 정지</span>}</td>
                <td className="small">{c.email}</td><td>{c.answers}</td><td>{c.adopt_count} <Badge badge={c.badge} /></td>
                <td className="small">{(c.last_login_at || "").replace("T", " ")}</td>
                <td><button className="chip" onClick={() => toggle(c)}>{c.blocked ? "막음 풀기" : "막기"}</button></td>
              </tr>
            )) : <tr><td colSpan={6} className="small">아직 들어온 강사가 없어요.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Answers() {
  const toast = useToast();
  const [d, err, reload] = useLoad(() => api.get("/admin/answers"));
  if (!d) return <Loading error={err} />;
  const toggle = async (a) => {
    try { await api.patch(`/admin/answers/${a.id}`, { hidden: !a.hidden }); reload(); } catch (x) { toast(x.message); }
  };
  return (
    <div className="col">
      {d.items.length ? d.items.map((a) => (
        <section key={a.id} className="ans" style={{ background: "#fff", opacity: a.hidden ? 0.6 : 1 }}>
          <span className="small">{a.post_title} · {a.counselor} · {(a.created_at || "").replace("T", " ")}</span>
          <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{a.body}</p>
          <button className="chip" style={{ alignSelf: "flex-start" }} onClick={() => toggle(a)}>{a.hidden ? "다시 보이기" : "숨기기"}</button>
        </section>
      )) : <p className="small">아직 답변이 없어요.</p>}
    </div>
  );
}
