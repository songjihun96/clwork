import { useEffect, useState } from "react";
import { GRADE_LABEL, clearSenior, dot, getSenior, pv, setSenior, whoLabel } from "../../previewApi";
import { errMsg, toast } from "../../toast";
import { StoryCard } from "./PublicStories";

const STATUS = {
  pending: ["badge-muted", "선생님 확인 중"], pub: ["badge-done", "공개 중"],
  revise: ["badge-important", "수정 요청 받음"], hidden: ["badge-muted", "학교에서 숨김"],
};
const BAD = /(씨발|시발|ㅅㅂ|ㅆㅂ|병신|ㅂㅅ|개새|좆|존나|ㅈㄴ|미친놈|미친년|꺼져|닥쳐)/;
const CONTACT = /(01[016789]|0\d{1,2})[\s.-]?\d{3,4}[\s.-]?\d{4}|[\w.+-]+@[\w-]+\.[\w.]+/;

/** 재학생·졸업생: 학교가 발급한 공용 아이디로 로그인 → 이야기 쓰기 / 내 글 수정·삭제.
 *  우동직 로그인과 따로다(이 아이디로는 우리 학교 선배 이야기 쓰기만 된다). */
export default function SeniorArea({ school }) {
  const [me, setMe] = useState(null);
  const [checking, setChecking] = useState(true);
  const [sub, setSub] = useState("write");

  useEffect(() => {
    const s = getSenior();
    if (!s?.token) { setChecking(false); return; }
    pv.seniorMe().then(setMe).catch(() => { clearSenior(); setMe(null); }).finally(() => setChecking(false));
  }, []);

  if (checking) return <div className="empty"><p>확인하는 중…</p></div>;
  if (!me) return <SeniorLogin school={school} onIn={(m) => { setMe(m); setSub("write"); }} />;
  if (me.school_id !== school.id) {
    return (
      <div className="panel">
        <h3>다른 학교 공용 아이디로 로그인돼 있어요</h3>
        <p style={{ margin: "0 0 12px" }}>지금 아이디는 <b>{me.school_name}</b> 아이디예요. 이 학교 선배 이야기는 이 학교에서 받은 아이디로 써 주세요.</p>
        <button className="btn btn-ghost btn-sm" onClick={() => { clearSenior(); setMe(null); }}>로그아웃</button>
      </div>
    );
  }
  const logout = () => { clearSenior(); setMe(null); toast("로그아웃했어요."); };

  return (
    <>
      <div className="pv-loginbar" style={{ marginTop: 0 }}>
        <span>로그인한 공용 아이디 <b>{me.login_id}</b> · 학교에서 받은 아이디 · 쓰기 기간 {me.start ? `${dot(me.start)} ~ ${dot(me.end)}` : "미정"}</span>
        <button className="btn btn-ghost btn-sm" onClick={logout}>로그아웃</button>
      </div>
      <div className="tabs" style={{ margin: "6px 0 0" }}>
        <button className={`tab ${sub === "write" ? "active" : ""}`} onClick={() => setSub("write")}>이야기 쓰기</button>
        <button className={`tab ${sub === "mine" ? "active" : ""}`} onClick={() => setSub("mine")}>내 글 수정·삭제</button>
      </div>
      {sub === "write" ? <SeniorWrite school={school} me={me} onDone={() => setSub("mine")} /> : <SeniorMine school={school} me={me} />}
    </>
  );
}

function SeniorLogin({ school, onIn }) {
  const [id, setId] = useState("");
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setMsg(null); setBusy(true);
    try {
      const r = await pv.seniorLogin(id.trim(), pw);
      setSenior({ token: r.token });
      onIn(r);
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setBusy(false); }
  };
  return (
    <div className="pv-grid2" style={{ alignItems: "start" }}>
      <form className="panel pv-form" onSubmit={submit}>
        <h3>재학생·졸업생 로그인</h3>
        <p style={{ margin: 0, fontSize: 13.5, color: "var(--steel)" }}>{school.name}에서 받은 <b>학교 공용 아이디</b>로 로그인해요. 우동직 회원 계정과는 달라요.</p>
        <div className="field"><label className="label" htmlFor="sn-id">공용 아이디</label><input id="sn-id" className="input" value={id} onChange={(e) => setId(e.target.value)} autoComplete="username" /></div>
        <div className="field"><label className="label" htmlFor="sn-pw">비밀번호</label><input id="sn-pw" className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" /></div>
        {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
        <div><button className="btn btn-signal" disabled={busy || !id || !pw}>{busy ? "확인 중…" : "로그인"}</button></div>
      </form>
      <div className="panel">
        <h3>선배 이야기를 기다려요</h3>
        <p className="prose" style={{ fontSize: 13.5, margin: 0 }}>
          중학교 때는 성적이 낮았거나 하고 싶은 게 없었는데, {school.short_name || school.name}에 와서 성적이 오르고 자격증·대회·취업·진학으로 좋은 결과를 내고 있는 재학생, 또는 이미 좋은 결과를 얻은 졸업생의 이야기를 기다려요.
          {"\n\n"}올린 글은 선생님이 사실인지 확인한 뒤 중학생에게 공개돼요. 이름은 선생님만 보고 중학생에게는 보이지 않아요.
          {"\n\n"}아이디가 없으면 학교 선생님께 물어보세요.
        </p>
      </div>
    </div>
  );
}

const YEARS = Array.from({ length: 16 }, (_, i) => new Date().getFullYear() - i);
const empty = (depts) => ({ author_name: "", year: YEARS[0], grade: "3", department: depts[0] || "", gender: "", before: "", after: "", title: "", body: "", news_ok: false });

function checkStory(d) {
  if (d.author_name.trim().length < 2) return "이름을 써 주세요. 내 글을 찾을 때 쓰이고, 중학생에게는 보이지 않아요.";
  if (!d.before.trim() || !d.after.trim() || !d.title.trim()) return "중학교 때, 지금, 한마디를 모두 채워 주세요.";
  if (d.body.trim().length < 100) return `이야기를 100자 이상 써 주세요. (지금 ${d.body.trim().length}자)`;
  const all = d.before + d.after + d.title + d.body;
  if (CONTACT.test(all)) return "전화번호나 이메일 같은 연락처는 쓸 수 없어요.";
  if (BAD.test(all)) return "욕설이 들어 있어요. 고운 말로 고쳐 주세요.";
  return "";
}

/** 이야기 쓰기·고치기 공통 칸. */
function StoryFields({ d, set, me, school }) {
  const f = (k) => (e) => set({ ...d, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const n = d.body.trim().length;
  return (
    <>
      <div className="panel pv-form">
        <h3>1. 나는 누구인가요?</h3>
        <div className="field" style={{ maxWidth: 320 }}><label className="label" htmlFor="st-name">이름 · 선생님만 봐요, 중학생에게는 안 보여요</label>
          <input id="st-name" className="input" value={d.author_name} onChange={f("author_name")} placeholder="예: 김민지" maxLength={20} /></div>
        <div className="three" style={{ gridTemplateColumns: "repeat(4, 1fr)" }}>
          <div className="field"><label className="label" htmlFor="st-year">년도 (졸업생은 졸업년도)</label>
            <select id="st-year" className="select" value={d.year} onChange={(e) => set({ ...d, year: Number(e.target.value) })}>{YEARS.map((y) => <option key={y} value={y}>{y}년</option>)}</select></div>
          <div className="field"><label className="label" htmlFor="st-grade">학년</label>
            <select id="st-grade" className="select" value={d.grade} onChange={f("grade")}>{Object.entries(GRADE_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div className="field"><label className="label" htmlFor="st-dept">학과</label>
            <select id="st-dept" className="select" value={d.department} onChange={f("department")}>{me.depts.map((x) => <option key={x}>{x}</option>)}</select></div>
          <div className="field"><label className="label" htmlFor="st-gender">성별</label>
            <select id="st-gender" className="select" value={d.gender} onChange={f("gender")}><option value="">밝히지 않음</option><option value="남">남</option><option value="여">여</option></select></div>
        </div>
        <span className="pv-sub">이렇게 보여요: <b>{whoLabel(d)}</b> · 이름은 공개되지 않아요.</span>
      </div>
      <div className="panel pv-form">
        <h3>2. 나의 이야기</h3>
        <div className="two">
          <div className="field"><label className="label" htmlFor="st-before">중학교 때 나는 (한 줄)</label>
            <input id="st-before" className="input" value={d.before} onChange={f("before")} maxLength={200} placeholder="예: 중3 내신 6등급대, 공부에 관심이 없었어요" /></div>
          <div className="field"><label className="label" htmlFor="st-after">{school.short_name || school.name}에 와서 지금 나는 (한 줄)</label>
            <input id="st-after" className="input" value={d.after} onChange={f("after")} maxLength={200} placeholder="예: 학과 1등, 자격증 3개, 공기업 합격" /></div>
        </div>
        <div className="field"><label className="label" htmlFor="st-title">중학생에게 하고 싶은 한마디 (큰 글씨로 보여요)</label>
          <input id="st-title" className="input" value={d.title} onChange={f("title")} maxLength={200} placeholder="예: 잘하는 게 아직 안 나타난 것뿐이에요." /></div>
        <div className="field"><label className="label" htmlFor="st-body">내 이야기 (100자 이상, 300자 이상 권장)</label>
          <ol className="pv-guide">
            <li>중학교 때 나는 어땠나요?</li>
            <li>무엇이 계기가 되어 달라졌나요? (실습, 선생님 한마디, 자격증 …)</li>
            <li>지금 무엇을 이뤘나요? (성적·자격증·대회·취업·진학, 숫자로)</li>
            <li>성적 때문에 고민하는 중학생에게 한마디</li>
            <li>직업계고에 대한 인식 때문에 고민하는 중학생에게 한마디</li>
            <li>입학 전에 준비하면 좋은 것이 있다면</li>
          </ol>
          <textarea id="st-body" className="textarea" style={{ minHeight: 230 }} value={d.body} onChange={f("body")} maxLength={5000} />
          <div className={`pv-count ${n < 100 ? "bad" : ""}`}>{n}자{n < 100 ? ` · ${100 - n}자 더 써 주세요` : ""}</div>
        </div>
      </div>
    </>
  );
}

function Consent({ school, agree, setAgree, newsOk, setNewsOk, num }) {
  return (
    <div className="panel pv-form">
      <h3>{num}. 동의</h3>
      <div style={{ border: "1px solid var(--line)", borderRadius: 6, padding: 14, maxHeight: 260, overflow: "auto", fontSize: 13, lineHeight: 1.7, background: "var(--raised)" }} tabIndex={0}>
        <b>「선배 이야기」 글 게시 동의서 · {school.name}</b>
        <ol style={{ paddingLeft: 18, margin: "6px 0 0" }}>
          <li><b>어디에 쓰이나요?</b> 중학생과 학부모에게 학교생활과 진로를 알리기 위해, 우리동네 직업계고 「{school.name} 학교 미리보기」의 선배 이야기 메뉴에 게시합니다. <b>로그인 없이 누구나 인터넷으로 볼 수 있고, 검색엔진에 노출될 수 있습니다.</b></li>
          <li><b>누가 받고 관리하나요?</b> 개인정보 수집: 특성화고신문(우리동네 직업계고 운영) · 글 확인·관리: {school.name}</li>
          <li><b>무엇이 공개되나요?</b> 내가 쓴 글과 년도·학년(또는 졸업년도)·학과·성별만 공개됩니다. 성별은 「밝히지 않음」을 고를 수 있습니다. 이름은 학교 선생님이 글쓴이를 확인하고 내가 내 글을 찾는 데만 쓰며, 중학생에게는 공개하지 않습니다. 연락처, 사진, 다니는 회사·대학의 이름도 공개하지 않습니다.</li>
          <li><b>어떻게 게시되나요?</b> 학교 선생님이 내용을 확인한 뒤 공개합니다. 나나 다른 사람을 알아볼 수 있는 내용, 사실과 다른 내용은 고치거나 공개하지 않을 수 있습니다.</li>
          <li><b>사실만 썼나요?</b> 내가 직접 겪은 일만 썼고, 성적·자격증·대회·합격 같은 내용은 사실과 같습니다.</li>
          <li><b>언제까지 게시되나요?</b> 내가 직접 삭제하거나 학교에 삭제를 요청할 때까지 게시됩니다. 글 비밀번호로 언제든 고치거나 지울 수 있고, 동의도 언제든 철회할 수 있습니다. 글이 있는 동안 이름을 보관하고, 글을 지우면 이름도 함께 파기합니다.</li>
          <li><b>내 글의 저작권은?</b> 글의 저작권은 나에게 있습니다. 학교 미리보기 게시에만 쓰고, 아래 (선택)에 동의한 경우에만 특성화고신문 기사·학교 홍보물에 이름 없이 인용합니다. 동의를 철회하면 그 뒤로는 새로 쓰지 않습니다.</li>
          <li><b>동의하지 않으면?</b> 동의하지 않아도 아무 불이익이 없습니다. 다만 글은 게시되지 않습니다.</li>
          <li><b>문의:</b> {school.name}{school.phone ? ` (${school.phone})` : ""}</li>
        </ol>
      </div>
      <div className="pv-consent">
        <label><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span><b>(필수)</b> 위 내용을 읽었고, 내 글을 「선배 이야기」에 게시하는 데 동의합니다.</span></label>
        <label><input type="checkbox" checked={newsOk} onChange={(e) => setNewsOk(e.target.checked)} /><span>(선택) 내 글을 특성화고신문 기사와 학교 홍보물(리플렛 등)에 이름 없이 인용해도 좋습니다.</span></label>
      </div>
    </div>
  );
}

function SeniorWrite({ school, me, onDone }) {
  const [d, setD] = useState(() => empty(me.depts));
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [agree, setAgree] = useState(false);
  const [preview, setPreview] = useState(false);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  if (!me.open) {
    return (
      <div className="panel">
        <h3>지금은 글쓰기 기간이 아니에요</h3>
        <p style={{ margin: 0, color: "var(--steel)" }}>
          학교가 정한 쓰기 기간: {me.start ? `${dot(me.start)} ~ ${dot(me.end)}` : "아직 정하지 않았어요"}{me.is_open ? "" : " (지금은 학교에서 잠시 닫아 두었어요)"}.
          이미 쓴 글은 「내 글 수정·삭제」에서 고칠 수 있어요.
        </p>
      </div>
    );
  }

  const submit = async () => {
    setMsg(null);
    const e = checkStory(d) || (!/^\d{4,6}$/.test(pw) ? "글 비밀번호는 숫자 4~6자리로 정해 주세요." : pw !== pw2 ? "글 비밀번호가 서로 달라요." : !agree ? "필수 동의에 체크해야 올릴 수 있어요." : "");
    if (e) return setMsg(errMsg(e));
    setBusy(true);
    try {
      const r = await pv.seniorWrite({ ...d, news_ok: d.news_ok, password: pw, consent: agree });
      toast(r.message);
      setD(empty(me.depts)); setPw(""); setPw2(""); setAgree(false); setPreview(false);
      onDone();
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setBusy(false); }
  };

  return (
    <>
      <div className="pv-sec-title"><h2>선배 이야기 쓰기</h2><span className="pv-sub">쓰기 기간 {dot(me.start)} ~ {dot(me.end)}</span></div>
      <div className="notice">올린 글은 선생님이 사실을 확인한 뒤 중학생에게 공개돼요. 이름은 선생님만 봐요.</div>
      <StoryFields d={d} set={setD} me={me} school={school} />
      <div className="panel pv-form">
        <h3>3. 글 비밀번호</h3>
        <span className="pv-sub">공용 아이디라서, 내가 쓴 글을 나중에 고치거나 지울 때 이 비밀번호가 필요해요. 꼭 기억해 두세요.</span>
        <div className="two">
          <div className="field"><label className="label" htmlFor="st-pw">비밀번호 (숫자 4~6자리)</label><input id="st-pw" className="input" type="password" inputMode="numeric" maxLength={6} value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          <div className="field"><label className="label" htmlFor="st-pw2">한 번 더</label><input id="st-pw2" className="input" type="password" inputMode="numeric" maxLength={6} value={pw2} onChange={(e) => setPw2(e.target.value)} /></div>
        </div>
      </div>
      <Consent school={school} agree={agree} setAgree={setAgree} newsOk={d.news_ok} setNewsOk={(v) => setD({ ...d, news_ok: v })} num={4} />
      {preview && (
        <div style={{ display: "grid", gap: 8 }}>
          <span className="label">중학생에게 이렇게 보여요</span>
          <StoryCard s={{ id: 0, ...d }} schoolShort={school.short_name || school.name} open actions={false} />
        </div>
      )}
      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
      <div className="pv-row" style={{ justifyContent: "flex-end" }}>
        <button className="btn btn-ghost" onClick={() => setPreview(!preview)}>{preview ? "미리 보기 닫기" : "미리 보기"}</button>
        <button className="btn btn-signal" onClick={submit} disabled={busy}>{busy ? "보내는 중…" : "선생님께 보내기"}</button>
      </div>
    </>
  );
}

function SeniorMine({ school, me }) {
  const [list, setList] = useState(null);
  const [open, setOpen] = useState({});   // id → {pw, story, mode}
  const load = () => pv.seniorList().then(setList).catch(() => setList([]));
  useEffect(() => { load(); }, []);
  if (!list) return <div className="empty"><p>불러오는 중…</p></div>;
  return (
    <>
      <div className="pv-sec-title"><h2>내 글 수정·삭제</h2><span className="pv-sub">이 공용 아이디로 쓴 글 · 내 글은 글 비밀번호로 열어요</span></div>
      {list.length === 0 && <div className="empty" style={{ padding: 28 }}><p>아직 쓴 글이 없어요.</p></div>}
      {list.map((s) => <MineRow key={s.id} s={s} me={me} school={school} state={open[s.id]} setState={(v) => setOpen({ ...open, [s.id]: v })} reload={load} />)}
    </>
  );
}

function MineRow({ s, me, school, state, setState, reload }) {
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState(null);
  const [d, setD] = useState(null);
  const [newPw, setNewPw] = useState("");
  const [agree, setAgree] = useState(true);
  const [busy, setBusy] = useState(false);
  const st = STATUS[s.status] || STATUS.pending;

  const unlock = async (mode) => {
    setMsg(null);
    try {
      const x = await pv.seniorOpen(s.id, pw);
      setD({ author_name: x.author_name, year: x.year, grade: x.grade, department: x.department, gender: x.gender, before: x.before, after: x.after, title: x.title, body: x.body, news_ok: x.news_ok });
      setState({ mode, story: x });
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  const save = async () => {
    setMsg(null);
    const e = checkStory(d) || (newPw && !/^\d{4,6}$/.test(newPw) ? "새 글 비밀번호는 숫자 4~6자리예요." : !agree ? "필수 동의에 체크해 주세요." : "");
    if (e) return setMsg(errMsg(e));
    setBusy(true);
    try {
      const r = await pv.seniorEdit(s.id, { ...d, current_password: pw, password: newPw, consent: agree });
      toast(r.message); setState(null); reload();
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setBusy(false); }
  };
  const del = async () => {
    try { const r = await pv.seniorDelete(s.id, pw); toast(r.message); setState(null); reload(); }
    catch (e) { setMsg(errMsg(e.message)); }
  };

  return (
    <article className="pv-q">
      <div className="pv-row" style={{ fontSize: 12.5, color: "var(--steel)" }}>
        <span className={`badge ${st[0]}`}>{st[1]}</span>
        <span>{whoLabel(s)} · {dot(s.created)}</span>
      </div>
      <div style={{ fontWeight: 700 }}>“{s.title}”</div>
      {state?.story?.teacher_note && (s.status === "revise" || s.status === "hidden") && (
        <div className="a"><b>선생님 의견:</b> {state.story.teacher_note}</div>
      )}
      {!state ? (
        <div className="pv-row">
          <input className="input" type="password" inputMode="numeric" maxLength={6} placeholder="글 비밀번호" style={{ maxWidth: 160 }}
            aria-label="글 비밀번호" value={pw} onChange={(e) => setPw(e.target.value)} />
          <button className="btn btn-ghost btn-sm" disabled={!pw} onClick={() => unlock("edit")}>열어서 고치기</button>
          <button className="btn btn-ghost btn-sm" disabled={!pw} onClick={() => unlock("del")}>삭제</button>
        </div>
      ) : state.mode === "del" ? (
        <div className="notice notice-error pv-row" style={{ justifyContent: "space-between" }}>
          <span><b>이 글을 지울까요?</b> 이름도 함께 지워지고 되돌릴 수 없어요. 중학생 화면에서도 바로 사라져요.</span>
          <span className="pv-row"><button className="btn btn-ghost btn-sm" onClick={() => setState(null)}>취소</button><button className="btn btn-sm" onClick={del}>삭제하기</button></span>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 12, borderTop: "1px dashed var(--line)", paddingTop: 12 }}>
          {state.story.teacher_note && <div className="a"><b>선생님 의견:</b> {state.story.teacher_note}</div>}
          <StoryFields d={d} set={setD} me={me} school={school} />
          <div className="panel pv-form">
            <h3>글 비밀번호 바꾸기 (선택)</h3>
            <div className="field" style={{ maxWidth: 240 }}><label className="label" htmlFor={`np-${s.id}`}>새 비밀번호 (숫자 4~6자리)</label>
              <input id={`np-${s.id}`} className="input" type="password" inputMode="numeric" maxLength={6} value={newPw} onChange={(e) => setNewPw(e.target.value)} /></div>
          </div>
          <Consent school={school} agree={agree} setAgree={setAgree} newsOk={d.news_ok} setNewsOk={(v) => setD({ ...d, news_ok: v })} num={3} />
          <span className="pv-sub">고치면 선생님이 다시 확인한 뒤 공개돼요.</span>
          {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
          <div className="pv-row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" onClick={() => setState(null)}>취소</button>
            <button className="btn btn-signal" onClick={save} disabled={busy}>{busy ? "보내는 중…" : "고쳐서 다시 보내기"}</button>
          </div>
        </div>
      )}
      {!state && msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
    </article>
  );
}
