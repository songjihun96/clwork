// 운영자 화면: 학교 열기 · 담당 선생님 · 학생 학적 고치기 · 알림 조건 · 상담 강사 · 답변 숨기기 · 기능 설정
import { Fragment, useState } from "react";
import { api } from "../api.js";
import { Badge, Head, Loading, useLoad, useToast } from "../ui.jsx";
import { StudentEditRow } from "./Teacher.jsx";

const TABS = [["schools", "학교"], ["students", "학생"], ["rules", "알림 조건"], ["counselors", "상담 강사"], ["answers", "답변 관리"], ["settings", "기능 설정"]];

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
      {tab === "settings" && <Settings />}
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

// 기능 설정(2026-12-06): 2·3차 기능 켜고 끄기 · 영상 주소 · 금요일 알림 방법 · 인증마크 기준 · 노동법 통계
function Settings() {
  const toast = useToast();
  const [d, err, , setD] = useLoad(() => api.get("/admin/settings"));
  const [videos, setVideos] = useState(null);
  const [badge, setBadge] = useState(null);
  const [laborMin, setLaborMin] = useState(null);
  if (!d) return <Loading error={err} />;
  const vids = videos || d.videos;
  const b = badge || d.badge_rules;
  const lmin = laborMin ?? d.labor_stats_min;
  const save = async (body, done) => {
    try { const r = await api.put("/admin/settings", body); setD(r); done && done(); toast("저장했어요"); }
    catch (x) { toast(x.message); }
  };
  const flip = (f) => {
    const next = !f.on;
    if (next && f.before && !window.confirm(`'${f.label}'을(를) 켤까요?\n\n켜기 전에: ${f.before}\n\n켜면 바로 이용자 화면에 메뉴가 보여요.`)) return;
    save({ features: { [f.key]: next } });
  };
  const chOn = (k) => d.friday_channels.includes(k);
  const flipCh = (k) => save({ friday_channels: chOn(k) ? d.friday_channels.filter((x) => x !== k) : [...d.friday_channels, k] });
  const setB = (k, v) => setBadge({ ...b, [k]: v });
  const num = (v) => (v === "" ? "" : Number(v));
  return (
    <div className="col" style={{ gap: 16, maxWidth: 820 }}>
      <section className="card col" style={{ gap: 10 }}>
        <h2>기능 켜고 끄기</h2>
        <p className="small">2·3차 기능은 처음엔 모두 꺼져 있어요. 켜면 학생·선생님 화면에 메뉴가 바로 보여요. 각 줄의 '켜기 전에'를 먼저 마쳐 주세요.</p>
        {d.features.map((f) => {
          const locked = f.env_locked !== null && f.env_locked !== undefined;
          return (
            <div key={f.key} className="chk" style={{ alignItems: "flex-start", cursor: "default" }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <b>{f.label}</b> {f.on ? <span className="small" style={{ color: "#0F7A6B", fontWeight: 700 }}>켜짐</span> : <span className="small">꺼짐</span>}
                <div className="small">{f.desc}</div>
                {f.before && <div className="small" style={{ color: "#A15C00" }}>켜기 전에: {f.before}</div>}
                {locked && <div className="small" style={{ color: "#B42318" }}>서버 설정으로 {f.env_locked ? "켜짐" : "꺼짐"}에 고정돼 있어 여기서 못 바꿔요.</div>}
              </div>
              <button className={"btn" + (f.on ? "" : " ghost")} disabled={locked} onClick={() => flip(f)} style={{ whiteSpace: "nowrap" }}>{f.on ? "끄기" : "켜기"}</button>
            </div>
          );
        })}
      </section>

      <section className="card col" style={{ gap: 10 }}>
        <h2>출근해 영상 주소</h2>
        <p className="small">시청해에 올린 영상 주소(https://…)를 넣어요. 비워 두면 학생 화면에 '준비 중'으로 보여요. '출근해 영상' 기능이 켜져야 메뉴가 보여요.</p>
        {vids.map((v, i) => (
          <div key={v.key} className="col" style={{ gap: 4 }}>
            <label className="field"><span>제목</span>
              <input value={v.title} maxLength={80} onChange={(e) => setVideos(vids.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
            </label>
            <label className="field"><span>주소</span>
              <input value={v.url} placeholder="https://" onChange={(e) => setVideos(vids.map((x, j) => (j === i ? { ...x, url: e.target.value } : x)))} />
            </label>
          </div>
        ))}
        <button className="btn" style={{ alignSelf: "flex-start" }} onClick={() => save({ videos: vids }, () => setVideos(null))}>영상 주소 저장</button>
      </section>

      <section className="card col" style={{ gap: 10 }}>
        <h2>금요일 체크 알림 방법</h2>
        <p className="small">금요일에 아직 체크하지 않은 학생에게 보낼 방법이에요. 웹 푸시·카카오는 위 스위치가 켜지고 서버 준비가 끝나야 실제로 나가요.</p>
        {d.channels.map((ch) => {
          const note = ch.key === "push" ? (d.ready.push ? "" : " (서버 키 준비 전)") : ch.key === "kakao" ? (d.ready.kakao ? "" : " (알림톡 계약·설정 전)") : "";
          return (
            <button key={ch.key} className={"chk" + (chOn(ch.key) ? " on" : "")} aria-pressed={chOn(ch.key)} onClick={() => flipCh(ch.key)}>
              <span className="box">{chOn(ch.key) ? "✓" : ""}</span>{ch.label}<span className="small">{note}</span>
            </button>
          );
        })}
      </section>

      <section className="card col" style={{ gap: 10 }}>
        <h2>상담 강사 인증마크 기준</h2>
        <p className="small">채택을 이만큼 받으면 반딧불·가로등·등대 마크가 붙어요. 아래 부정 방지 값은 0이면 쓰지 않아요.</p>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {["반딧불", "가로등", "등대"].map((n, i) => (
            <label key={n} className="field" style={{ width: 120 }}><span>{n}(채택 수)</span>
              <input type="number" min={1} value={b.thresholds[i]} onChange={(e) => setB("thresholds", b.thresholds.map((x, j) => (j === i ? num(e.target.value) : x)))} />
            </label>
          ))}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <label className="field" style={{ width: 180 }}><span>같은 학생 채택은 몇 번까지</span>
            <input type="number" min={1} value={b.same_student_cap} onChange={(e) => setB("same_student_cap", num(e.target.value))} /></label>
          <label className="field" style={{ width: 180 }}><span>서로 다른 학생 수 최소</span>
            <input type="number" min={0} value={b.min_students} onChange={(e) => setB("min_students", num(e.target.value))} /></label>
          <label className="field" style={{ width: 180 }}><span>서로 다른 학교 수 최소</span>
            <input type="number" min={0} value={b.min_schools} onChange={(e) => setB("min_schools", num(e.target.value))} /></label>
          <label className="field" style={{ width: 180 }}><span>채택률 최소(%)</span>
            <input type="number" min={0} max={100} value={Math.round((b.min_adopt_rate || 0) * 100)} onChange={(e) => setB("min_adopt_rate", Number(e.target.value || 0) / 100)} /></label>
        </div>
        <button className={"chk" + (b.revoke_on_report ? " on" : "")} aria-pressed={!!b.revoke_on_report} onClick={() => setB("revoke_on_report", !b.revoke_on_report)}>
          <span className="box">{b.revoke_on_report ? "✓" : ""}</span>신고가 쌓이면 마크 회수
        </button>
        {b.revoke_on_report && (
          <label className="field" style={{ width: 180 }}><span>회수하는 신고 건수</span>
            <input type="number" min={1} value={b.revoke_report_count} onChange={(e) => setB("revoke_report_count", num(e.target.value))} /></label>
        )}
        <div className="row" style={{ gap: 8 }}>
          <button className="btn" onClick={() => save({ badge_rules: b }, () => setBadge(null))}>기준 저장</button>
          <button className="btn ghost" onClick={() => setBadge({ ...d.badge_default })}>처음 값(30/60/100·3회)으로</button>
        </div>
      </section>

      <section className="card col" style={{ gap: 10 }}>
        <h2>노동법 질문 학교 통계</h2>
        <p className="small">선생님이 보는 학교 통계에서 이 수보다 적게 물어본 주제는 가려요(누가 물었는지 짐작되지 않게).</p>
        <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
          <label className="field" style={{ width: 180 }}><span>최소 인원</span>
            <input type="number" min={0} max={100} value={lmin} onChange={(e) => setLaborMin(num(e.target.value))} /></label>
          <button className="btn" onClick={() => save({ labor_stats_min: lmin }, () => setLaborMin(null))}>저장</button>
        </div>
      </section>
    </div>
  );
}
