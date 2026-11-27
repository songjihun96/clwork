// 학교관리자: 학교 정보(기본·공시·학과·학사일정), 선생님 계정
import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtFull, normPhone, validEmail } from "../api";
import { useAuth } from "../App";
import { Chip, Empty, Loading, PageHead, useLoad, useToast } from "../ui";

const KINDS = ["특성화고", "마이스터고", "일반고 직업계열"];
const BASIC = [["address", "주소", "text"], ["phone", "대표 전화", "tel"], ["homepage", "홈페이지", "url"], ["foundation", "설립 구분", "text"], ["coed", "남녀 구분", "text"]];
const DISC = [["year", "기준 연도"], ["students", "학생 수(명)"], ["teachers", "교원 수(명)"], ["job_rate", "졸업생 취업률(%)"], ["college_rate", "졸업생 진학률(%)"], ["dormitory", "기숙사"]];

function Source({ info, field, short }) {
  const e = info.edits[field];
  if (e) return <Chip tone="yellow">{short ? "학교 고침" : "학교에서 고침"} {fmtDate(e.at)} · {e.by}</Chip>;
  if (!info.fetched_at) return <Chip>직접 입력</Chip>;
  return <Chip>{short ? `공공데이터 ${fmtDate(info.fetched_at)}` : `나이스·학교알리미에서 ${fmtFull(info.fetched_at)} 가져옴`}</Chip>;
}

const LIC = { active: ["이용 중", "good"], scheduled: ["시작 전", "yellow"], expired: ["기간 끝남", "warn"], none: ["이용권 없음", ""] };

// 우리 학교 이용권(학교 정보 맨 위). 연장·변경은 신청서로 받고 운영사가 전화로 안내한다.
function LicenseBox({ lic }) {
  if (!lic) return null;
  const [label, tone] = LIC[lic.state] || LIC.none;
  const soon = lic.state === "active" && lic.end && (new Date(lic.end) - new Date()) / 86400000 <= 45;
  return (
    <section className="panel license-box">
      <div>
        <div className="row"><h2>이용권</h2><Chip tone={tone}>{label}</Chip>{lic.plan_label ? <Chip>{lic.plan_label}</Chip> : null}</div>
        <p className="small muted" style={{ margin: "6px 0 0" }}>
          {lic.start ? `${fmtFull(lic.start)} ~ ${fmtFull(lic.end)}` : "이용 기간이 정해지지 않았어요."}
          {lic.seats ? ` · 학생 ${lic.used} / ${lic.seats}명` : ` · 가입 학생 ${lic.used}명`}
          {lic.state === "active" ? " · 이 기간에는 우리 학교 학생이 '이용권 결제 완료 회원' 기능을 모두 써요." : " · 지금은 우리 학교 학생이 무료 회원 기능만 써요."}
          {soon ? " 곧 끝나요. 미리 연장 신청해 주세요." : ""}
        </p>
      </div>
      <Link className={"btn" + (lic.state !== "active" || soon ? " primary" : "")} to="/apply">{lic.state === "active" ? "연장·변경 신청" : "이용권 신청"}</Link>
    </section>
  );
}

export function AdminSchool() {
  const { user } = useAuth();
  const toast = useToast();
  const chief = user.is_chief;
  const st = useLoad(() => api.get("/school/info"), []);
  const [basic, setBasic] = useState({});
  const [disc, setDisc] = useState({});
  const [majors, setMajors] = useState([]);
  const [newMajor, setNewMajor] = useState("");
  const [ev, setEv] = useState({ date: "", end: "", text: "" });
  const [editEv, setEditEv] = useState(null);
  const d = st.data;
  useEffect(() => {
    if (!d) return;
    setBasic(d.basic); setDisc(d.disclosure);
    setMajors(d.majors.map((m) => ({ ...m })));
  }, [d]);

  async function saveInfo(e) {
    e.preventDefault();
    try { st.setData(await api.put("/school/info", { basic, disclosure: disc })); toast("기본·공시 정보를 저장했어요."); } catch (ex) { toast(ex.message); }
  }
  async function saveMajors(e) {
    e.preventDefault();
    const add = newMajor.split(",").map((x) => x.trim()).filter(Boolean).map((name) => ({ name, content_key: "" }));
    try {
      st.setData(await api.put("/school/info/majors", [...majors.map((m) => ({ id: m.id, name: m.name, content_key: m.content_key })), ...add]));
      setNewMajor("");
      toast("학과를 저장했어요. 학생 가입 화면과 학생 화면에도 바로 반영돼요.");
    } catch (ex) { toast(ex.message); }
  }
  async function addEvent(e) {
    e.preventDefault();
    if (!ev.date || !ev.text.trim()) return toast("날짜와 일정 내용을 넣어 주세요.");
    try { st.setData(await api.post("/school/info/events", ev)); setEv({ date: "", end: "", text: "" }); toast("학사일정을 추가했어요. 학생 캘린더에도 들어가요."); } catch (ex) { toast(ex.message); }
  }
  async function saveEvent(x) {
    try { st.setData(await api.put(`/school/info/events/${x.id}`, x)); setEditEv(null); toast("학사일정을 고쳤어요. 학생 캘린더도 같이 바뀌어요."); } catch (ex) { toast(ex.message); }
  }
  async function delEvent(x) {
    if (!window.confirm(`'${x.text}' 일정을 지울까요? 학생 캘린더에서도 빠져요.`)) return;
    try { st.setData(await api.del(`/school/info/events/${x.id}`)); } catch (ex) { toast(ex.message); }
  }
  async function reload() {
    if (!window.confirm("기본 정보·공시 정보·학사일정을 공공데이터 값으로 되돌릴까요? 학과는 그대로 둡니다. 학교에서 고친 칸은 공공데이터 값으로 바뀌어요.")) return;
    try { st.setData(await api.post("/school/info/reload")); toast("공공데이터를 다시 불러왔어요."); } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="학교 정보" lead={chief
        ? "학교 등록 때 나이스 교육정보 개방포털과 학교알리미에서 가져온 정보예요. 공시 정보는 1년에 한두 번만 바뀌고 학과 개편은 늦게 반영될 수 있으니, 틀리거나 지난 내용은 여기서 고쳐 주세요."
        : "학교 정보는 총괄 관리자만 고칠 수 있어요. 틀린 곳이 있으면 총괄 선생님께 알려 주세요."}>
        {chief && d?.linked ? <button className="btn" type="button" onClick={reload}>공공데이터 다시 불러오기</button> : null}
      </PageHead>
      <Loading state={st}>{() => (
        <>
          <LicenseBox lic={d.license} />
          <section className="panel">
            <form className="form" onSubmit={saveInfo}>
              <fieldset className="plain" disabled={!chief}>
                <div className="panel-head"><h2>기본 정보</h2></div>
                <div className="grid2">
                  <div className="field"><span>학교 이름</span><div className="readonly">{d.name} <span className="small muted">(이름 변경은 최종관리자에게 요청)</span></div></div>
                  <label className="field" htmlFor="siKind"><span className="row" style={{ justifyContent: "space-between" }}>학교 구분 <Source info={d} field="basic.kind" /></span>
                    <select id="siKind" value={basic.kind || ""} onChange={(e) => setBasic({ ...basic, kind: e.target.value })}>
                      <option value="">고르세요</option>
                      {[...new Set([...KINDS, basic.kind].filter(Boolean))].map((k) => <option key={k}>{k}</option>)}
                    </select>
                  </label>
                  {BASIC.map(([k, l, t]) => (
                    <label className="field" htmlFor={`si-${k}`} key={k}><span className="row" style={{ justifyContent: "space-between" }}>{l} <Source info={d} field={`basic.${k}`} /></span>
                      <input id={`si-${k}`} type={t} maxLength={120} value={basic[k] || ""} onChange={(e) => setBasic({ ...basic, [k]: e.target.value })} />
                    </label>
                  ))}
                </div>
                <div className="panel-head" style={{ marginTop: 8 }}><h2>학교알리미 공시 정보</h2></div>
                <div className="grid4">
                  {DISC.map(([k, l]) => (
                    <label className="field" htmlFor={`sd-${k}`} key={k}><span>{l}</span>
                      <input id={`sd-${k}`} type="text" maxLength={10} value={disc[k] ?? ""} onChange={(e) => setDisc({ ...disc, [k]: e.target.value })} />
                      <span><Source info={d} field={`disclosure.${k}`} short /></span>
                    </label>
                  ))}
                </div>
                {chief ? <div className="row"><button className="btn primary" type="submit">기본·공시 정보 저장</button></div> : null}
              </fieldset>
            </form>
          </section>

          <section className="panel">
            <div className="panel-head"><h2>학과</h2><span className="small muted">입학전 공부하기 콘텐츠는 학과마다 연결된 계열로 보여 줘요</span></div>
            <form className="form" onSubmit={saveMajors}>
              <fieldset className="plain" disabled={!chief}>
                <div className="table-wrap"><table>
                  <thead><tr><th>학과 이름</th><th>학습 콘텐츠 계열</th><th className="r">가입 학생</th><th /></tr></thead>
                  <tbody>{majors.map((m, i) => (
                    <tr key={m.id}>
                      <td><label className="sr-only" htmlFor={`mj-${m.id}`}>{m.name} 이름</label>
                        <input id={`mj-${m.id}`} type="text" maxLength={20} value={m.name} onChange={(e) => setMajors(majors.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} /></td>
                      <td><select aria-label={`${m.name} 콘텐츠 계열`} value={m.content_key} onChange={(e) => setMajors(majors.map((x, j) => (j === i ? { ...x, content_key: e.target.value } : x)))}>
                        <option value="">준비 중(연결 안 함)</option>
                        {d.content_sets.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
                      </select></td>
                      <td className="r">{m.students}명</td>
                      <td>{chief ? (m.students ? <span className="small muted">학생이 있어 삭제 불가</span>
                        : <button className="btn sm ghost" type="button" onClick={() => setMajors(majors.filter((_, j) => j !== i))}>삭제</button>) : null}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
                <label className="field" htmlFor="mjNew">새 학과 추가 <span className="small muted">(여러 개면 쉼표로 구분)</span>
                  <input type="text" id="mjNew" placeholder="예: 스마트팩토리과" value={newMajor} onChange={(e) => setNewMajor(e.target.value)} />
                </label>
                {chief ? <div className="row"><button className="btn primary" type="submit">학과 저장</button><span className="small muted">학과 이름을 바꾸면 학생 가입 화면과 학생 화면에도 바로 반영돼요.</span></div> : null}
              </fieldset>
            </form>
          </section>

          <section className="panel">
            <div className="panel-head"><h2>학사일정</h2>{d.fetched_at ? <Chip>나이스 학사일정 {fmtFull(d.fetched_at)} 가져옴</Chip> : null}</div>
            <p className="small muted" style={{ margin: "0 0 10px" }}>여기 있는 일정은 우리 학교 학생들의 3년 플랜 캘린더에 &ldquo;[학교]&rdquo; 표시로 들어가요. 고치면 학생 캘린더도 같이 바뀌고, 학생이 한 완료 체크는 그대로 남아요.</p>
            <div className="table-wrap"><table>
              <thead><tr><th style={{ width: 170 }}>날짜</th><th style={{ width: 170 }}>끝(여러 날)</th><th>일정</th><th>출처</th><th /></tr></thead>
              <tbody>
                {d.events.map((x) => editEv?.id === x.id ? (
                  <tr key={x.id}>
                    <td><input type="date" aria-label="날짜" value={editEv.date} onChange={(e) => setEditEv({ ...editEv, date: e.target.value })} /></td>
                    <td><input type="date" aria-label="끝" value={editEv.end || ""} onChange={(e) => setEditEv({ ...editEv, end: e.target.value })} /></td>
                    <td><input type="text" aria-label="일정" maxLength={30} value={editEv.text} onChange={(e) => setEditEv({ ...editEv, text: e.target.value })} /></td>
                    <td />
                    <td><div className="row" style={{ flexWrap: "nowrap" }}><button className="btn sm primary" type="button" onClick={() => saveEvent(editEv)}>저장</button><button className="btn sm" type="button" onClick={() => setEditEv(null)}>취소</button></div></td>
                  </tr>
                ) : (
                  <tr key={x.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{fmtFull(x.date)}</td><td style={{ whiteSpace: "nowrap" }}>{x.end ? fmtFull(x.end) : <span className="muted">-</span>}</td>
                    <td>{x.text}</td>
                    <td className="small muted">{x.source === "neis" && !x.edited_by ? "나이스" : `학교에서 고침 ${fmtDate(x.edited_at)} · ${x.edited_by}`}</td>
                    <td>{chief ? <div className="row" style={{ flexWrap: "nowrap" }}><button className="btn sm" type="button" onClick={() => setEditEv({ ...x })}>수정</button><button className="btn sm ghost" type="button" onClick={() => delEvent(x)}>삭제</button></div> : null}</td>
                  </tr>
                ))}
                {!d.events.length ? <tr><td colSpan={5} className="muted">등록된 학사일정이 없어요.</td></tr> : null}
              </tbody>
            </table></div>
            {chief ? (
              <form className="row" style={{ marginTop: 12 }} onSubmit={addEvent}>
                <input type="date" aria-label="새 일정 날짜" style={{ width: "auto" }} value={ev.date} onChange={(e) => setEv({ ...ev, date: e.target.value })} />
                <input type="date" aria-label="끝 날짜(선택)" style={{ width: "auto" }} value={ev.end} min={ev.date} onChange={(e) => setEv({ ...ev, end: e.target.value })} />
                <input type="text" aria-label="새 일정 내용" maxLength={30} placeholder="새 일정 (예: 2학기 개학)" style={{ flex: 1, minWidth: 160 }} value={ev.text} onChange={(e) => setEv({ ...ev, text: e.target.value })} />
                <button className="btn primary sm" type="submit">일정 추가</button>
              </form>
            ) : null}
          </section>
        </>
      )}</Loading>
    </>
  );
}

// ── 선생님 계정 ──
export function TeacherEditRow({ t, majors, cols, canScope, onSave, onCancel }) {
  const [f, setF] = useState({ name: t.name, dept: t.dept, email: t.email, phone: t.phone || "", scope: t.scope_major_id ? String(t.scope_major_id) : "all" });
  const toast = useToast();
  function submit(e) {
    e.preventDefault();
    const phone = f.phone ? normPhone(f.phone) : "";
    if (f.phone && !phone) return toast("연락처를 010-1234-5678 형식으로 입력해 주세요.");
    if (t.is_chief && !phone) return toast("총괄 관리자는 연락처가 꼭 있어야 해요.");
    if (!validEmail(f.email)) return toast("이메일 형식이 올바르지 않아요.");
    if (f.email.trim().toLowerCase() !== t.email.toLowerCase() && !window.confirm("이메일(로그인 아이디)을 바꾸면 새 이메일로 비밀번호 설정 메일이 가요. 바꿀까요?")) return;
    const body = { name: f.name, dept: f.dept, email: f.email.trim(), phone: phone || "" };
    if (canScope && !t.is_chief) Object.assign(body, f.scope === "all" ? { scope_all: true } : { scope_major_id: Number(f.scope) });
    onSave(body);
  }
  return (
    <tr className="edit-row"><td colSpan={cols}>
      <form className="form" onSubmit={submit}>
        <b>{t.name} 선생님 정보 수정</b>
        <div className="grid2">
          <label className="field" htmlFor={`te-${t.id}-n`}>이름 <span className="muted small">(필수)</span><input id={`te-${t.id}-n`} type="text" required maxLength={20} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field" htmlFor={`te-${t.id}-d`}>부서·직책<input id={`te-${t.id}-d`} type="text" maxLength={30} value={f.dept} onChange={(e) => setF({ ...f, dept: e.target.value })} /></label>
          <label className="field" htmlFor={`te-${t.id}-e`}>이메일 <span className="muted small">(필수 · 로그인 아이디)</span><input id={`te-${t.id}-e`} type="email" required maxLength={80} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          <label className="field" htmlFor={`te-${t.id}-p`}>연락처{t.is_chief ? <span className="muted small"> (필수)</span> : null}<input id={`te-${t.id}-p`} type="tel" maxLength={13} placeholder="010-1234-5678" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        </div>
        {t.is_chief ? <p className="small muted" style={{ margin: 0 }}>총괄 관리자는 학교 전체 학생을 봅니다.</p>
          : canScope ? (
            <label className="field" htmlFor={`te-${t.id}-s`}>볼 수 있는 학생
              <select id={`te-${t.id}-s`} value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })}>
                <option value="all">전체 학과</option>
                {majors.map((m) => <option key={m.id} value={m.id}>{m.name} 학생만</option>)}
              </select>
            </label>
          ) : null}
        <div className="row"><button className="btn primary" type="submit">저장</button><button className="btn" type="button" onClick={onCancel}>취소</button></div>
      </form>
    </td></tr>
  );
}

export function AdminTeachers() {
  const { user, setUser } = useAuth();
  const toast = useToast();
  const st = useLoad(() => api.get("/school/teachers"), []);
  const [formOpen, setFormOpen] = useState(false);
  const [edit, setEdit] = useState(null);
  const [nf, setNf] = useState({ name: "", dept: "", email: "", phone: "", scope: "all" });
  const chief = user.is_chief;

  async function add(e) {
    e.preventDefault();
    const phone = nf.phone ? normPhone(nf.phone) : "";
    if (nf.phone && !phone) return toast("연락처를 010-1234-5678 형식으로 입력해 주세요.");
    if (!validEmail(nf.email)) return toast("이메일 형식이 올바르지 않아요.");
    try {
      st.setData(await api.post("/school/teachers", { name: nf.name, dept: nf.dept, email: nf.email.trim(), phone: phone || "", scope_major_id: nf.scope === "all" ? null : Number(nf.scope) }));
      setFormOpen(false); setNf({ name: "", dept: "", email: "", phone: "", scope: "all" });
      toast("선생님 계정을 만들고 비밀번호 설정 메일을 보냈어요.");
    } catch (ex) { toast(ex.message); }
  }
  async function save(t, body) {
    try {
      st.setData(await api.put(`/school/teachers/${t.id}`, body));
      setEdit(null);
      toast("선생님 정보를 저장했어요.");
      if (t.id === user.id) setUser(await api.get("/auth/me"));
    } catch (ex) { toast(ex.message); }
  }
  async function del(t) {
    if (!window.confirm(`${t.name} 선생님을 준비해 학교 관리자에서 뺄까요? (우리동네 직업계고 계정은 남아요)`)) return;
    try { st.setData(await api.del(`/school/teachers/${t.id}`)); toast("선생님 계정을 뺐어요."); } catch (ex) { toast(ex.message); }
  }
  async function resend(t) {
    try { const r = await api.post(`/school/teachers/${t.id}/resend`); toast(r.ok ? "비밀번호 설정 메일을 다시 보냈어요." : "메일을 보내지 못했어요. 메일 설정을 확인해 주세요."); } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="선생님 계정" lead={chief
        ? "우리 학교 선생님 계정을 추가하고, 이름·부서·이메일·연락처·볼 수 있는 학생을 고칠 수 있어요. 추가하면 그 선생님 이메일로 비밀번호 설정 메일이 가요."
        : "선생님 계정은 총괄 관리자만 추가하거나 고치거나 지울 수 있어요. 내 정보는 직접 고칠 수 있어요."}>
        {chief ? <button className="btn primary" type="button" onClick={() => setFormOpen(!formOpen)}>선생님 추가</button> : null}
      </PageHead>
      <Loading state={st}>{(d) => (
        <>
          {chief && formOpen ? (
            <section className="panel">
              <h2 style={{ marginBottom: 12 }}>새 선생님 계정</h2>
              <form className="form" onSubmit={add}>
                <div className="grid2">
                  <label className="field" htmlFor="tName">이름 <span className="muted small">(필수)</span><input type="text" id="tName" required maxLength={20} value={nf.name} onChange={(e) => setNf({ ...nf, name: e.target.value })} /></label>
                  <label className="field" htmlFor="tDept">부서·직책<input type="text" id="tDept" maxLength={30} placeholder="예: 1학년 1반 담임, 전기과 학과장" value={nf.dept} onChange={(e) => setNf({ ...nf, dept: e.target.value })} /></label>
                  <label className="field" htmlFor="tEmail">이메일 <span className="muted small">(필수 · 로그인 아이디)</span><input type="email" id="tEmail" required maxLength={80} value={nf.email} onChange={(e) => setNf({ ...nf, email: e.target.value })} /></label>
                  <label className="field" htmlFor="tPhone">연락처<input type="tel" id="tPhone" maxLength={13} placeholder="010-1234-5678" value={nf.phone} onChange={(e) => setNf({ ...nf, phone: e.target.value })} /></label>
                </div>
                <label className="field" htmlFor="tScope">볼 수 있는 학생
                  <select id="tScope" value={nf.scope} onChange={(e) => setNf({ ...nf, scope: e.target.value })}>
                    <option value="all">전체 학과</option>
                    {d.majors.map((m) => <option key={m.id} value={m.id}>{m.name} 학생만</option>)}
                  </select>
                  <span className="small muted">학과를 고르면 그 선생님은 해당 학과 학생의 시청 현황, 작성 내용, 3년 플랜, 질문만 볼 수 있어요.</span>
                </label>
                <p className="small muted" style={{ margin: 0 }}>이미 우리동네 직업계고·기록해에서 쓰는 이메일이면 그 계정에 학교 관리자 권한만 더하고, 원래 비밀번호로 로그인하도록 안내 메일을 보내요.</p>
                <div className="row"><button className="btn primary" type="submit">계정 만들기</button><button className="btn" type="button" onClick={() => setFormOpen(false)}>취소</button></div>
              </form>
            </section>
          ) : null}
          <section className="panel">
            <div className="panel-head"><h2>{user.school?.name} 선생님</h2><Chip>{d.teachers.length}명</Chip></div>
            <div className="table-wrap"><table>
              <thead><tr><th>이름</th><th>부서·직책</th><th>이메일 (로그인 아이디)</th><th>연락처</th><th>볼 수 있는 학생</th><th>최근 로그인</th><th /></tr></thead>
              <tbody>{d.teachers.map((t) => (
                <Fragment key={t.id}>
                  <tr>
                    <td><b>{t.name}</b> {t.is_chief ? <Chip tone="yellow">총괄</Chip> : null}{t.id === d.me ? <> <Chip>나</Chip></> : null}</td>
                    <td>{t.dept || <span className="muted">-</span>}</td>
                    <td className="small">{t.email}</td>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>{t.phone || <span className="muted">-</span>}</td>
                    <td>{t.is_chief ? "학교 전체" : t.scope}</td>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>{t.last_login_at ? fmtDate(t.last_login_at) : <span className="muted">아직 없음</span>}</td>
                    <td><div className="row" style={{ flexWrap: "nowrap" }}>
                      {chief || t.id === d.me ? <button className="btn sm" type="button" onClick={() => setEdit(edit === t.id ? null : t.id)}>{edit === t.id ? "닫기" : "수정"}</button> : null}
                      {chief && !t.last_login_at ? <button className="btn sm ghost" type="button" onClick={() => resend(t)}>안내 메일 다시</button> : null}
                      {chief && !t.is_chief ? <button className="btn sm ghost" type="button" onClick={() => del(t)}>삭제</button> : null}
                    </div></td>
                  </tr>
                  {edit === t.id ? <TeacherEditRow t={t} majors={d.majors} cols={7} canScope={chief} onSave={(b) => save(t, b)} onCancel={() => setEdit(null)} /> : null}
                </Fragment>
              ))}</tbody>
            </table></div>
            <p className="small muted" style={{ margin: "12px 0 0" }}>총괄 관리자는 학교마다 한 명이에요. 담당자가 바뀌면 준비해 운영팀(최종관리자)에게 &lsquo;총괄 지정&rsquo;을 요청해 주세요.</p>
          </section>
          {!d.teachers.length ? <Empty>선생님이 없어요.</Empty> : null}
        </>
      )}</Loading>
    </>
  );
}
