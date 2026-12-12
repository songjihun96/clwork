// 최종관리자(운영사): 전체 현황, 차시 콘텐츠 관리, 학과 학습 콘텐츠, 학교·관리자 계정, 컨설팅 신청
import { Fragment, useEffect, useState } from "react";
import { api, download, fmtDate, fmtFull, fmtSize, LINKS, normPhone, validEmail, validUrl } from "../api";
import { Attachments, Chip, Empty, FILE_ACCEPT, Loading, PageHead, Seg, Stat, Tabs, useLoad, useToast } from "../ui";
import { TeacherEditRow } from "./AdminSchool";
import { LicenseChip } from "./SuperLicense";

const period = (s) => (s.period_start || s.period_end ? `${fmtFull(s.period_start)} ~ ${fmtFull(s.period_end)}` : "정하지 않음");

export function SuperDashboard() {
  const st = useLoad(() => api.get("/super/dashboard"), []);
  return (
    <>
      <PageHead title="전체 현황" lead="준비해를 쓰는 모든 학교의 시청과 작성 상황입니다. 학생 개인 자료는 보이지 않고 학교별 통계만 보여요." />
      <Loading state={st}>{(d) => {
        const total = d.schools.reduce((a, s) => a + s.students, 0);
        const avg = total ? Math.round(d.schools.reduce((a, s) => a + s.write_rate * s.students, 0) / total) : 0;
        return (
          <>
            <section className="grid4">
              <Stat k="참여 학교" v={d.schools.length} unit="곳" />
              <Stat k="전체 합격생" v={total} unit="명" />
              <Stat k="평균 작성률" v={avg + "%"} />
              <Stat k="새 컨설팅 신청" v={d.consults_new} unit="건" />
            </section>
            <section className="panel">
              <div className="panel-head"><h2>학교별 현황</h2></div>
              {d.schools.length ? (
                <div className="table-wrap"><table>
                  <thead><tr><th>학교</th><th>계열</th><th>총괄</th><th className="r">합격생</th><th>시청률</th><th>작성률</th><th className="r">질문</th><th>이용권</th></tr></thead>
                  <tbody>{d.schools.map((s) => (
                    <tr key={s.id}>
                      <td><b>{s.name}</b></td><td>{s.field}</td><td>{s.chief || <span className="muted">없음</span>}</td>
                      <td className="r">{s.students}명</td>
                      {[s.watch_rate, s.write_rate].map((p, i) => (
                        <td key={i} style={{ minWidth: 130 }}><div className="row" style={{ flexWrap: "nowrap" }}>
                          <div className={"bar" + (p >= 100 ? " done" : "")} style={{ flex: 1 }}><i style={{ width: p + "%" }} /></div>
                          <span className="small" style={{ fontVariantNumeric: "tabular-nums" }}>{p}%</span></div></td>
                      ))}
                      <td className="r">{s.questions}</td>
                      <td className="small" style={{ whiteSpace: "nowrap" }}><LicenseChip state={s.license?.state} /> <span className="muted">{period(s)}</span></td>
                    </tr>
                  ))}</tbody>
                </table></div>
              ) : <Empty>아직 등록한 학교가 없어요. &lsquo;학교·관리자 계정&rsquo;에서 학교를 등록해 주세요.</Empty>}
            </section>
          </>
        );
      }}</Loading>
    </>
  );
}

// ── 차시 콘텐츠 ──
function LessonForm({ l, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const [removed, setRemoved] = useState([]);
  useEffect(() => {
    setF({ title: l.title, url: l.url, source: l.source, minutes: l.minutes, topics: l.topics.join("\n"), task: l.task, description: l.description });
    setRemoved([]);
  }, [l]);
  if (!f) return null;

  async function submit(e) {
    e.preventDefault();
    const fd = new FormData(e.target);
    if (f.source === "youtube" && f.url && !validUrl(f.url)) return toast("유튜브 주소는 https:// 로 시작해야 해요.");
    const files = fd.getAll("files").filter((x) => x && x.name);
    const video = fd.get("video");
    const body = new FormData();
    Object.entries(f).forEach(([k, v]) => body.set(k, String(v ?? "")));
    body.set("remove_files", removed.join(","));
    files.forEach((x) => body.append("files", x));
    if (video && video.name) body.set("video", video);
    setBusy(true);
    try {
      onSaved(await api.form(`/super/lessons/${l.n}`, body, "PUT"));
      e.target.reset();
      toast(`${l.n}차시를 저장했어요. 모든 학교 학생 화면에 반영돼요.`);
    } catch (ex) { toast(ex.message); }
    setBusy(false);
  }

  return (
    <form className="form" onSubmit={submit}>
      <label className="field" htmlFor="slTitle">차시 제목<input type="text" id="slTitle" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
      <div className="field"><span>영상 올리는 방법</span>
        <Seg label="영상 올리는 방법" value={f.source} onChange={(v) => setF({ ...f, source: v })} items={[["youtube", "유튜브 링크"], ["file", "영상 파일 업로드"]]} />
      </div>
      {f.source === "youtube" ? (
        <label className="field" htmlFor="slUrl">유튜브 영상 주소
          <input type="url" id="slUrl" placeholder="https://www.youtube.com/watch?v=..." value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
          <span className="small muted">&lsquo;일부 공개&rsquo; 영상도 넣을 수 있어요. 학생 화면에 바로 재생되고, 실제로 본 구간만 시청률로 기록돼요.</span>
        </label>
      ) : (
        <div className="field">
          <label htmlFor="slVideo">영상 파일 <span className="muted small">(mp4 권장)</span></label>
          {l.video ? <div className="row"><span className="file">{l.video.name}</span><span className="small muted">{fmtSize(l.video.size)}</span><Chip tone="good">업로드됨</Chip></div> : null}
          <input type="file" id="slVideo" name="video" accept="video/mp4,video/webm,video/quicktime" />
          <span className="small muted">{l.video ? "다른 파일을 고르면 영상이 바뀝니다. " : ""}올린 영상은 학생 화면에서 바로 재생되고, 실제로 본 구간만 시청률로 기록됩니다.</span>
        </div>
      )}
      <label className="field" htmlFor="slMin" style={{ maxWidth: 220 }}>영상 길이(분)<input type="number" id="slMin" min={1} max={180} required value={f.minutes} onChange={(e) => setF({ ...f, minutes: e.target.value })} /></label>
      <label className="field" htmlFor="slDesc">설명 <span className="muted small">(선택)</span><textarea id="slDesc" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      <label className="field" htmlFor="slTopics">배우는 내용 <span className="muted small">(한 줄에 하나씩)</span><textarea id="slTopics" required value={f.topics} onChange={(e) => setF({ ...f, topics: e.target.value })} /></label>
      <div className="field">
        <span>첨부 자료 <span className="muted small">(최대 5개, 파일당 20MB)</span></span>
        {l.files.filter((x) => !removed.includes(x.id)).map((x) => (
          <div className="row" key={x.id} style={{ justifyContent: "space-between" }}>
            <span className="row"><span className="file">{x.name}</span><span className="small muted">{fmtSize(x.size)}</span></span>
            <button className="btn sm ghost" type="button" onClick={() => setRemoved([...removed, x.id])}>빼기</button>
          </div>
        ))}
        {removed.length ? <span className="small muted">저장하면 뺀 파일 {removed.length}개가 지워져요.</span> : null}
        <input type="file" name="files" multiple accept={FILE_ACCEPT} aria-label="첨부 자료 추가" />
      </div>
      <div className="row"><button className="btn primary" type="submit" disabled={busy}>{busy ? "저장하는 중…" : "저장하기"}</button></div>
    </form>
  );
}

export function SuperLessons() {
  const st = useLoad(() => api.get("/super/lessons"), []);
  const [n, setN] = useState(1);
  return (
    <>
      <PageHead title="차시 콘텐츠 관리" lead="여기서 고친 영상, 배우는 내용, 자료는 모든 학교 학생 화면의 같은 차시에 반영됩니다." />
      <Loading state={st}>{(list) => {
        const l = list.find((x) => x.n === n) || list[0];
        return (
          <>
            <Tabs value={l.n} onChange={setN} items={list.map((x) => [x.n, `${x.n}차시${x.url || x.video ? "" : " · 영상 없음"}`])} />
            <section className="panel"><h2 style={{ marginBottom: 12 }}>{l.n}차시 영상과 배우는 내용</h2><LessonForm l={l} onSaved={(d) => st.setData(d)} /></section>
            {l.files.length ? <section className="panel"><div className="panel-head"><h2>학생에게 보이는 자료</h2></div><Attachments files={l.files} /></section> : null}
          </>
        );
      }}</Loading>
    </>
  );
}

// ── 학과 학습 콘텐츠 ──
export function SuperStudy() {
  const toast = useToast();
  const st = useLoad(() => api.get("/super/content"), []);
  const [view, setView] = useState(null);
  const detail = useLoad(() => (view ? api.get(`/super/content/${view}`) : Promise.resolve(null)), [view]);
  const [nf, setNf] = useState({ key: "", name: "" });

  async function upload(key, file) {
    if (!file) return;
    const fd = new FormData();
    fd.set("file", file);
    try {
      const r = await api.form(`/super/content/${key}/excel`, fd);
      toast(`${r.changed.join("·")}을(를) 엑셀 내용으로 바꿨어요.`);
      st.reload(); if (view === key) detail.reload();
    } catch (ex) { toast(ex.message); }
  }
  async function create(e) {
    e.preventDefault();
    try { st.setData(await api.post("/super/content", nf)); setNf({ key: "", name: "" }); toast("새 계열을 만들었어요. 엑셀로 내용을 올려 주세요."); } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="학과 학습 콘텐츠" lead="입학전 공부하기 콘텐츠는 계열별로 한 벌 만들고, 학교의 학과를 계열에 연결해 보여 줘요. 연결된 계열이 없는 학과는 '준비 중'으로 보여요." />
      <Loading state={st}>{(d) => (
        <>
          <section className="panel">
            <div className="table-wrap"><table>
              <thead><tr><th>계열</th><th className="r">영어단어</th><th>기초수학</th><th className="r">전공용어</th><th className="r">자격증</th><th className="r">직업 분야</th><th>연결된 학과</th><th /></tr></thead>
              <tbody>{d.sets.map((c) => (
                <tr key={c.key}>
                  <td><b>{c.name}</b> <span className="small muted">{c.key}</span></td>
                  <td className="r">{c.words}개</td>
                  <td>{c.has_math ? <Chip tone="good">문제 생성기</Chip> : <Chip>준비 중</Chip>}</td>
                  <td className="r">{c.terms}개</td><td className="r">{c.certs}개</td><td className="r">{c.jobs}칸</td>
                  <td className="small">{c.majors.join(", ") || <span className="muted">없음</span>}</td>
                  <td><div className="row" style={{ flexWrap: "nowrap" }}>
                    <button className="btn sm" type="button" onClick={() => setView(view === c.key ? null : c.key)}>{view === c.key ? "닫기" : "내용 보기"}</button>
                    <button className="btn sm" type="button" onClick={() => download(`/super/content/${c.key}/excel`, null, `${c.name}.xlsx`).catch((ex) => toast(ex.message))}>엑셀 받기</button>
                    <label className="btn sm primary" style={{ cursor: "pointer" }}>엑셀 올리기
                      <input type="file" accept=".xlsx" hidden onChange={(e) => { upload(c.key, e.target.files[0]); e.target.value = ""; }} /></label>
                  </div></td>
                </tr>
              ))}</tbody>
            </table></div>
            {d.unlinked.length ? <p className="small muted" style={{ margin: "12px 0 0" }}>계열에 연결되지 않은 학과(준비 중으로 보임): {d.unlinked.join(", ")}</p> : null}
            <p className="small muted" style={{ margin: "8px 0 0" }}>엑셀은 &lsquo;엑셀 받기&rsquo;로 받은 파일 양식 그대로 고쳐서 올리면 돼요(시트: 영어단어·전공용어·자격증·전공관련직업). 영어단어·전공용어는 묶음 번호 순서대로 이어 붙여 학생 화면에서 100개씩 넘겨 봐요. 올린 시트만 바뀝니다.</p>
          </section>
          {view ? (
            <section className="panel">
              <Loading state={detail}>{(c) => c ? (
                <>
                  <div className="panel-head"><h2>{c.name} 계열 내용</h2></div>
                  <div className="grid2">
                    <div><h3>영어단어</h3>{c.words.map((lv, i) => <p className="small" key={i}><b>묶음 {i + 1} ({lv.length})</b> {lv.slice(0, 12).map((w) => w[0]).join(", ")}{lv.length > 12 ? " …" : ""}</p>)}</div>
                    <div><h3>전공용어</h3>{c.terms.map((lv, i) => <p className="small" key={i}><b>묶음 {i + 1} ({lv.length})</b> {lv.slice(0, 10).map((w) => w[0]).join(", ")}{lv.length > 10 ? " …" : ""}</p>)}</div>
                    <div><h3>자격증</h3>{c.cert_levels.map((lv) => <p className="small" key={lv.key}><b>{lv.name}</b> {(c.certs[lv.key] || []).join(", ") || "-"}</p>)}</div>
                    <div><h3>전공관련직업</h3>{c.job_cats.map((cat) => <p className="small" key={cat.key}><b>{cat.name}</b> {c.jobs[cat.key]?.jobs.join(", ")}</p>)}</div>
                  </div>
                </>
              ) : null}</Loading>
            </section>
          ) : null}
          <section className="panel">
            <h2 style={{ marginBottom: 12 }}>새 계열 만들기</h2>
            <form className="row" onSubmit={create}>
              <input type="text" required placeholder="계열 이름 (예: 상업)" aria-label="계열 이름" style={{ maxWidth: 200 }} value={nf.name} onChange={(e) => setNf({ ...nf, name: e.target.value })} />
              <input type="text" required placeholder="영문 키 (예: biz)" aria-label="계열 키" style={{ maxWidth: 160 }} value={nf.key} onChange={(e) => setNf({ ...nf, key: e.target.value })} />
              <button className="btn primary" type="submit">만들기</button>
            </form>
            <p className="small muted" style={{ margin: "8px 0 0" }}>기초수학은 기계·전기·전자·소프트웨어 4개 계열만 문제 생성 규칙이 있어요. 새 계열의 수학 유형은 개발이 필요해요.</p>
          </section>
        </>
      )}</Loading>
    </>
  );
}

// ── 학교·관리자 계정 ──
// 이용권 기간 끝: 시작일 + months 개월 - 1일(서버 licensing.period_for 와 같은 규칙)
export function periodEnd(start, months) {
  if (!start) return "";
  const [y, m, d] = start.split("-").map(Number);
  const t = new Date(y, m - 1 + Number(months || 12), 1);
  const last = new Date(t.getFullYear(), t.getMonth() + 1, 0).getDate();
  const e = new Date(t.getFullYear(), t.getMonth(), Math.min(d, last) - 1);
  return `${e.getFullYear()}-${String(e.getMonth() + 1).padStart(2, "0")}-${String(e.getDate()).padStart(2, "0")}`;
}

// prefill: 이용권 신청서(학교·담당자·요금제·희망 시작일)를 받으면 그 값으로 채워 둔다
export function RegisterSchool({ onDone, prefill, months = 12 }) {
  const toast = useToast();
  const [q, setQ] = useState(prefill?.school_name || "");
  const [hits, setHits] = useState(null);
  const [pick, setPick] = useState(null);
  const [pub, setPub] = useState(null);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const sets = useLoad(() => api.get("/super/content"), []);
  useEffect(() => {
    if (prefill?.udj_school_id) choose({ id: prefill.udj_school_id, name: prefill.school_name });
  }, [prefill?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function search(e) {
    e.preventDefault();
    if (q.trim().length < 2) return toast("학교 이름을 두 글자 이상 넣어 주세요.");
    try { setHits(await api.get("/super/udj-schools", { q: q.trim() })); } catch (ex) { toast(ex.message); }
  }
  async function choose(h) {
    setPick(h); setPub(null);
    try {
      const p = await api.get(`/super/udj-schools/${h.id}`);
      setPub(p);
      const start = prefill?.start_wish || (prefill ? new Date().toISOString().slice(0, 10) : "");
      setF({ name: p.name, field: "", period_start: start, period_end: start ? periodEnd(start, months) : "", code_prefix: "", majors: p.majors,
        plan: prefill?.plan || "", seats: prefill?.students || "",
        chief: prefill ? { name: prefill.contact_name, email: prefill.contact_email || "", phone: prefill.contact_phone || "", dept: prefill.contact_title || "" }
          : { name: "", email: "", phone: "", dept: "" } });
    } catch (ex) { toast(ex.message); }
  }
  async function submit(e) {
    e.preventDefault();
    const phone = normPhone(f.chief.phone);
    if (!/^[A-Z0-9]{3}$/.test(f.code_prefix)) return toast("학교 코드 접두어는 영문 대문자·숫자 3글자로 정해 주세요.");
    if (!f.majors.filter((m) => m.name.trim()).length) return toast("학과를 하나 이상 넣어 주세요.");
    if (!validEmail(f.chief.email)) return toast("총괄 관리자 이메일을 확인해 주세요.");
    if (!phone) return toast("총괄 관리자 연락처는 꼭 넣어야 해요(010-1234-5678).");
    setBusy(true);
    try {
      const list = await api.post("/super/schools", { udj_school_id: pick.id, ...f, majors: f.majors.filter((m) => m.name.trim()),
        period_start: f.period_start || null, period_end: f.period_end || null, chief: { ...f.chief, phone },
        seats: f.plan === "per_student" && f.seats ? Number(f.seats) : null });
      toast(`${f.name}을(를) 등록하고 총괄 관리자에게 비밀번호 설정 메일을 보냈어요.`);
      onDone(list.find((s) => s.code_prefix === f.code_prefix));
    } catch (ex) { toast(ex.message); }
    setBusy(false);
  }
  const setMajor = (i, k, v) => setF({ ...f, majors: f.majors.map((m, j) => (j === i ? { ...m, [k]: v } : m)) });

  return (
    <section className="panel">
      <h2 style={{ marginBottom: 12 }}>학교 등록</h2>
      <div className="school-search">
        <form className="row" onSubmit={search}>
          <label className="sr-only" htmlFor="ssQ">학교 이름</label>
          <input id="ssQ" type="text" placeholder="학교 이름으로 찾기 (예: ○○공업고)" style={{ flex: 1, minWidth: 200 }} value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn primary" type="submit">찾기</button>
        </form>
        <p className="small muted" style={{ margin: "8px 0 0" }}>우리동네 직업계고에 모아 둔 나이스 학교 목록에서 찾아요. 고르면 기본정보·학과·학사일정을 공공데이터로 채워요.</p>
        {hits ? (hits.length ? (
          <div className="list" style={{ marginTop: 10 }}>{hits.map((h) => (
            <div className="row" style={{ justifyContent: "space-between" }} key={h.id}>
              <span><b>{h.name}</b> <span className="small muted">{h.category} · {h.address}</span></span>
              {h.registered ? <Chip>이미 등록됨</Chip> : <button className="btn sm" type="button" aria-pressed={pick?.id === h.id} onClick={() => choose(h)}>이 학교 고르기</button>}
            </div>
          ))}</div>
        ) : <Empty>찾는 학교가 없어요.</Empty>) : null}
      </div>
      {pick && !pub ? <Empty>공공데이터를 불러오는 중이에요…</Empty> : null}
      {pub && f ? (
        <form className="form" onSubmit={submit}>
          <div className="pub-card">
            <div className="row" style={{ justifyContent: "space-between" }}><b>{pub.name}</b><Chip>{pub.basic.kind}</Chip></div>
            <div className="pub-grid">
              <div><h4>나이스 · 학교 기본정보</h4><ul><li>주소 {pub.basic.address}</li><li>전화 {pub.basic.phone || "-"}</li><li>홈페이지 {pub.basic.homepage || "-"}</li></ul></div>
              <div><h4>나이스 · 학사일정</h4>{pub.schedule.length ? <ul>{pub.schedule.slice(0, 6).map(([d, n]) => <li key={d + n}>{fmtDate(d)} {n}</li>)}{pub.schedule.length > 6 ? <li>외 {pub.schedule.length - 6}개</li> : null}</ul>
                : <p className="small muted">{pub.neis_ready ? "받아온 학사일정이 없어요." : "NEIS_API_KEY 가 없어 학사일정을 못 받았어요. 등록 뒤 총괄 선생님이 넣을 수 있어요."}</p>}</div>
              <div><h4>학교알리미 · 공시 정보</h4><ul><li>학생 {pub.disclosure.students || "-"}명</li><li>졸업생 취업률 {pub.disclosure.job_rate || "-"}%</li><li>기숙사 {pub.disclosure.dormitory || "-"}</li></ul>
                {!pub.schoolinfo_ready ? <p className="small muted" style={{ margin: 0 }}>학교알리미 키가 아직 없어 우리동네 직업계고 자료로 채웠어요.</p> : null}</div>
            </div>
          </div>
          <div className="grid2">
            <label className="field" htmlFor="rsName">학교 이름<input id="rsName" type="text" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
            <label className="field" htmlFor="rsField">계열 <span className="muted small">(예: 공업, 상업)</span><input id="rsField" type="text" value={f.field} onChange={(e) => setF({ ...f, field: e.target.value })} /></label>
            <label className="field" htmlFor="rsStart">이용권 시작<input id="rsStart" type="date" value={f.period_start}
              onChange={(e) => setF({ ...f, period_start: e.target.value, period_end: e.target.value ? periodEnd(e.target.value, months) : f.period_end })} /></label>
            <label className="field" htmlFor="rsEnd">이용권 끝 <span className="muted small">(시작일을 넣으면 {months}개월로 채워져요)</span><input id="rsEnd" type="date" value={f.period_end} onChange={(e) => setF({ ...f, period_end: e.target.value })} /></label>
            <label className="field" htmlFor="rsPlan">요금제
              <select id="rsPlan" value={f.plan} onChange={(e) => setF({ ...f, plan: e.target.value })}>
                <option value="">정하지 않음</option><option value="flat">학교 정액제</option><option value="per_student">학생 인원제</option>
              </select></label>
            {f.plan === "per_student" ? (
              <label className="field" htmlFor="rsSeats">가입할 수 있는 학생 수<input id="rsSeats" type="number" min={1} value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} /></label>
            ) : <span />}
            <label className="field" htmlFor="rsPre">학교 코드 접두어 <span className="muted small">(영문·숫자 3글자, 학교마다 다르게)</span>
              <input id="rsPre" type="text" required maxLength={3} style={{ textTransform: "uppercase", letterSpacing: ".1em", fontWeight: 700 }} value={f.code_prefix}
                onChange={(e) => setF({ ...f, code_prefix: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") })} /></label>
          </div>
          <div className="field"><span>학과와 학습 콘텐츠 계열 <span className="muted small">(학과 이름으로 자동 연결했어요. 확인하고 고쳐 주세요)</span></span>
            {f.majors.map((m, i) => (
              <div className="row" key={i} style={{ flexWrap: "nowrap" }}>
                <input type="text" aria-label="학과 이름" value={m.name} onChange={(e) => setMajor(i, "name", e.target.value)} />
                <select aria-label="콘텐츠 계열" style={{ width: "auto" }} value={m.content_key} onChange={(e) => setMajor(i, "content_key", e.target.value)}>
                  <option value="">준비 중</option>
                  {(sets.data?.sets || []).map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
                </select>
                <button className="btn sm ghost" type="button" onClick={() => setF({ ...f, majors: f.majors.filter((_, j) => j !== i) })}>빼기</button>
              </div>
            ))}
            <button className="btn sm" type="button" style={{ alignSelf: "flex-start" }} onClick={() => setF({ ...f, majors: [...f.majors, { name: "", content_key: "" }] })}>학과 추가</button>
          </div>
          <h3>총괄 관리자(학교 담당 선생님)</h3>
          <div className="grid2">
            {[["name", "이름", "text", true], ["dept", "부서·직책", "text", false], ["email", "이메일 (로그인 아이디)", "email", true], ["phone", "연락처 (필수)", "tel", true]].map(([k, l, t, req]) => (
              <label className="field" htmlFor={`rc-${k}`} key={k}>{l}<input id={`rc-${k}`} type={t} required={req} value={f.chief[k]} onChange={(e) => setF({ ...f, chief: { ...f.chief, [k]: e.target.value } })} /></label>
            ))}
          </div>
          <div className="row"><button className="btn primary" type="submit" disabled={busy}>{busy ? "등록하는 중…" : "학교 등록하고 총괄 계정 만들기"}</button>
            <span className="small muted">총괄 관리자 이메일로 비밀번호 설정 메일이 가요.</span></div>
        </form>
      ) : null}
    </section>
  );
}

function SchoolTeachers({ s, onChange }) {
  const toast = useToast();
  const [edit, setEdit] = useState(null);
  const [add, setAdd] = useState(null);
  async function call(p) {
    try { onChange(await p); setEdit(null); setAdd(null); toast("저장했어요."); } catch (ex) { toast(ex.message); }
  }
  return (
    <section className="panel">
      <div className="panel-head"><h2>{s.name} 선생님 정보</h2><Chip>{s.teachers.length}명</Chip></div>
      <p className="small muted" style={{ margin: "0 0 10px" }}>총괄 관리자를 포함한 모든 선생님 정보를 고칠 수 있어요. 학교 담당 선생님이 바뀌면 새 담당 선생님 줄에서 &lsquo;총괄로 지정&rsquo;을 누르세요. 기존 총괄은 일반 선생님(전체 학과)이 돼요.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>이름</th><th>부서·직책</th><th>이메일 (로그인 아이디)</th><th>연락처</th><th>볼 수 있는 학생</th><th /></tr></thead>
        <tbody>{s.teachers.map((t) => (
          <Fragment key={t.id}>
            <tr>
              <td><b>{t.name}</b> {t.is_chief ? <Chip tone="yellow">총괄</Chip> : null}</td>
              <td>{t.dept || <span className="muted">-</span>}</td><td className="small">{t.email}</td>
              <td className="small" style={{ whiteSpace: "nowrap" }}>{t.phone || <span className="muted">-</span>}</td>
              <td>{t.is_chief ? "학교 전체" : t.scope}</td>
              <td><div className="row" style={{ flexWrap: "nowrap" }}>
                <button className="btn sm" type="button" onClick={() => setEdit(edit === t.id ? null : t.id)}>{edit === t.id ? "닫기" : "수정"}</button>
                {!t.is_chief ? <button className="btn sm ghost" type="button" onClick={() => window.confirm(`${t.name} 선생님을 총괄 관리자로 지정할까요?`) && call(api.post(`/super/schools/${s.id}/teachers/${t.id}/chief`))}>총괄로 지정</button> : null}
              </div></td>
            </tr>
            {edit === t.id ? <TeacherEditRow t={t} majors={s.majors} cols={6} canScope onSave={(b) => call(api.put(`/super/schools/${s.id}/teachers/${t.id}`, b))} onCancel={() => setEdit(null)} /> : null}
          </Fragment>
        ))}</tbody>
      </table></div>
      {add ? (
        <form className="form" style={{ marginTop: 12 }} onSubmit={(e) => {
          e.preventDefault();
          const phone = add.phone ? normPhone(add.phone) : "";
          if (add.phone && !phone) return toast("연락처 형식을 확인해 주세요.");
          call(api.post(`/super/schools/${s.id}/teachers`, { ...add, phone: phone || "" }));
        }}>
          <div className="grid2">
            {[["name", "이름", "text"], ["dept", "부서·직책", "text"], ["email", "이메일", "email"], ["phone", "연락처", "tel"]].map(([k, l, t]) => (
              <label className="field" htmlFor={`sa-${k}`} key={k}>{l}<input id={`sa-${k}`} type={t} required={k === "name" || k === "email"} value={add[k]} onChange={(e) => setAdd({ ...add, [k]: e.target.value })} /></label>
            ))}
          </div>
          <div className="row"><button className="btn primary sm" type="submit">추가</button><button className="btn sm" type="button" onClick={() => setAdd(null)}>취소</button>
            <span className="small muted">총괄이 없는 학교면 이 선생님이 총괄이 돼요.</span></div>
        </form>
      ) : <div className="row" style={{ marginTop: 12 }}><button className="btn sm" type="button" onClick={() => setAdd({ name: "", dept: "", email: "", phone: "" })}>선생님 추가</button></div>}
    </section>
  );
}

function SchoolEditRow({ s, onSave, onCancel }) {
  const [f, setF] = useState({ name: s.name, field: s.field, period_start: s.period_start || "", period_end: s.period_end || "",
    plan: s.license?.plan || "", seats: s.license?.seats || "" });
  return (
    <tr className="edit-row"><td colSpan={8}>
      <form className="form" onSubmit={(e) => { e.preventDefault(); onSave(f); }}>
        <div className="grid4">
          <label className="field" htmlFor={`se-n-${s.id}`}>학교 이름<input id={`se-n-${s.id}`} type="text" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field" htmlFor={`se-f-${s.id}`}>계열<input id={`se-f-${s.id}`} type="text" value={f.field} onChange={(e) => setF({ ...f, field: e.target.value })} /></label>
          <label className="field" htmlFor={`se-s-${s.id}`}>이용권 시작<input id={`se-s-${s.id}`} type="date" value={f.period_start} onChange={(e) => setF({ ...f, period_start: e.target.value })} /></label>
          <label className="field" htmlFor={`se-e-${s.id}`}>이용권 끝<input id={`se-e-${s.id}`} type="date" value={f.period_end} onChange={(e) => setF({ ...f, period_end: e.target.value })} /></label>
          <label className="field" htmlFor={`se-p-${s.id}`}>요금제
            <select id={`se-p-${s.id}`} value={f.plan} onChange={(e) => setF({ ...f, plan: e.target.value })}>
              <option value="">정하지 않음</option><option value="flat">학교 정액제</option><option value="per_student">학생 인원제</option>
            </select></label>
          {f.plan === "per_student" ? <label className="field" htmlFor={`se-t-${s.id}`}>가입할 수 있는 학생 수 <span className="muted small">(지금 {s.license?.used ?? 0}명)</span>
            <input id={`se-t-${s.id}`} type="number" min={1} value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} /></label> : null}
        </div>
        <div className="row"><button className="btn primary sm" type="submit">저장</button><button className="btn sm" type="button" onClick={onCancel}>취소</button>
          <span className="small muted">이용권 기간 안이면 그 학교 학생은 '이용권 결제 완료 회원', 기간 밖이면 '무료 회원' 기능만 써요. 기간이 끝나면 새 가입도 막혀요.</span></div>
      </form>
    </td></tr>
  );
}

export function SuperSchools() {
  const toast = useToast();
  const st = useLoad(() => api.get("/super/schools"), []);
  const [reg, setReg] = useState(false);
  const [open, setOpen] = useState(null);
  const [edit, setEdit] = useState(null);
  async function saveSchool(s, f) {
    try {
      const { plan, seats, ...rest } = f;
      await api.patch(`/super/schools/${s.id}/license`, { plan, seats: seats ? Number(seats) : null });
      st.setData(await api.patch(`/super/schools/${s.id}`, rest)); setEdit(null); toast("학교 정보를 저장했어요.");
    } catch (ex) { toast(ex.message); }
  }
  return (
    <>
      <PageHead title="학교·관리자 계정" lead="참여 학교를 등록하고(공공데이터 자동 채우기) 총괄 관리자 계정을 만듭니다. 학교 이름과 이용 기간은 여기서만 바꿀 수 있어요.">
        <button className="btn primary" type="button" onClick={() => setReg(!reg)}>{reg ? "등록 닫기" : "학교 등록"}</button>
      </PageHead>
      {reg ? <RegisterSchool onDone={() => { setReg(false); st.reload(); }} /> : null}
      <Loading state={st}>{(list) => (
        <>
          <section className="panel">
            {list.length ? (
              <div className="table-wrap"><table>
                <thead><tr><th>학교</th><th>학과</th><th>총괄 관리자</th><th>연락처</th><th className="r">선생님</th><th className="r">학생</th><th>이용권</th><th /></tr></thead>
                <tbody>{list.map((s) => {
                  const head = s.teachers.find((t) => t.is_chief) || {};
                  return (
                    <Fragment key={s.id}>
                      <tr>
                        <td><b>{s.name}</b> <span className="small muted">{s.code_prefix}</span>{s.linked ? <div className="small muted">공공데이터 {fmtDate(s.fetched_at)}</div> : null}</td>
                        <td className="small">{s.majors.map((m) => m.name).join(", ")}</td>
                        <td>{head.name || <span className="muted">없음</span>}<div className="small muted">{head.dept || ""}</div></td>
                        <td className="small" style={{ whiteSpace: "nowrap" }}>{head.phone || "-"}</td>
                        <td className="r">{s.teachers.length}명</td><td className="r">{s.students}명</td>
                        <td className="small" style={{ whiteSpace: "nowrap" }}><LicenseChip state={s.license?.state} />{s.license?.plan_label ? ` ${s.license.plan_label}` : ""}{s.license?.seats ? ` ${s.license.used}/${s.license.seats}명` : ""}<div className="muted">{period(s)}</div></td>
                        <td><div className="row" style={{ flexWrap: "nowrap" }}>
                          <button className="btn sm" type="button" aria-pressed={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>{open === s.id ? "선생님 닫기" : "선생님 정보"}</button>
                          <button className="btn sm ghost" type="button" onClick={() => setEdit(edit === s.id ? null : s.id)}>학교 수정</button>
                        </div></td>
                      </tr>
                      {edit === s.id ? <SchoolEditRow s={s} onSave={(f) => saveSchool(s, f)} onCancel={() => setEdit(null)} /> : null}
                    </Fragment>
                  );
                })}</tbody>
              </table></div>
            ) : <Empty>아직 등록한 학교가 없어요. 오른쪽 위 &lsquo;학교 등록&rsquo;을 눌러 주세요.</Empty>}
          </section>
          {open && list.find((s) => s.id === open) ? <SchoolTeachers s={list.find((s) => s.id === open)} onChange={(d) => st.setData(d)} /> : null}
        </>
      )}</Loading>
    </>
  );
}

// ── 컨설팅 신청 ──
export function SuperConsult() {
  const toast = useToast();
  const st = useLoad(() => api.get("/super/consults"), []);
  return (
    <>
      <PageHead title="컨설팅 신청" lead={`학생 화면의 컨설팅 배너는 신청 페이지(${LINKS.consult.replace("https://", "")})로 연결됩니다. 신청 내역을 이 화면으로 받을지는 운영 미팅에서 정해요.`} />
      <Loading state={st}>{(list) => {
        const cnt = (s) => list.filter((c) => c.status === s).length;
        return (
          <>
            <section className="grid4">
              <Stat k="전체 신청" v={list.length} unit="건" /><Stat k="새 신청" v={cnt("신청")} unit="건" />
              <Stat k="상담 예정" v={cnt("상담 예정")} unit="건" /><Stat k="상담 완료" v={cnt("상담 완료")} unit="건" />
            </section>
            <section className="panel">
              {list.length ? (
                <div className="table-wrap"><table>
                  <thead><tr><th>신청일</th><th>학생</th><th>학교</th><th>상담 내용</th><th>하고 싶은 말</th><th>상태</th></tr></thead>
                  <tbody>{list.map((c) => (
                    <tr key={c.id}>
                      <td style={{ whiteSpace: "nowrap" }}>{fmtDate(c.created_at)}</td><td><b>{c.name}</b></td><td>{c.school}</td><td>{c.topic}</td>
                      <td className="small">{c.memo || <span className="muted">없음</span>}</td>
                      <td><select aria-label={`${c.name} 상담 상태`} style={{ width: "auto" }} value={c.status}
                        onChange={async (e) => { try { st.setData(await api.patch(`/super/consults/${c.id}`, { status: e.target.value })); } catch (ex) { toast(ex.message); } }}>
                        {["신청", "상담 예정", "상담 완료"].map((s) => <option key={s}>{s}</option>)}
                      </select></td>
                    </tr>
                  ))}</tbody>
                </table></div>
              ) : <Empty>준비해 안에서 받은 컨설팅 신청이 아직 없어요. 지금은 학생이 외부 신청 페이지로 신청합니다.</Empty>}
            </section>
          </>
        );
      }}</Loading>
    </>
  );
}
