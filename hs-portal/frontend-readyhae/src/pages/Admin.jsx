// 학교관리자 화면: 시청 현황, 회원 관리, 내용 요약·느낀 점, 학생 3년 플랜, 영상 링크, 질문 답변, 공지·게시판
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, today, validUrl, ymd } from "../api";
import { useAuth } from "../App";
import {
  Attachments, checkFiles, Chip, DocButton, Drawer, Empty, FileField, Loading, MajorSelect, PageHead, Stat, Tabs, Text,
  useLoad, useToast,
} from "../ui";
import { PostList } from "./Student";
import { QaCard } from "./Qna";
import { DOW, dayLabel, evEnd, rangeLabel } from "./Plan";
import { EmptyGuide, GuideHost } from "../guide/Guide";
import { HELP, SVC, TEACHER_WELCOME } from "../guide/content";

export function useSchoolCtx() {
  return useLoad(() => api.get("/school/context"), []);
}

function MajorFilter({ ctx, value, onChange, id }) {
  if (!ctx.data) return null;
  return (
    <>
      <label className="small muted" htmlFor={id}>학과</label>
      <MajorSelect id={id} majors={ctx.data.majors} value={value} onChange={onChange} withAll={ctx.data.majors.length > 1} />
    </>
  );
}

// ── 학생 작성 내용 서랍 ──
function StudentDrawer({ id, onClose }) {
  const st = useLoad(() => api.get(`/school/students/${id}/work`), [id]);
  return (
    <Drawer title={st.data?.name || "학생"} sub={st.data?.major} onClose={onClose}
      actions={<DocButton sm path="/school/work/docx" params={{ student_id: id, plan: 1 }} label="Word 내려받기" />}>
      <Loading state={st}>{(d) => d.lessons.map((l) => (
        <article className="sub" key={l.n}>
          <div className="row" style={{ justifyContent: "space-between" }}><b>{l.n}차시. {l.title}</b>
            <span className="small muted">시청 {l.rate}%{l.submitted_at ? ` · ${fmtDate(l.submitted_at)} 제출` : ""}</span></div>
          {l.submitted_at ? (
            <>
              <div className="lbl">내용 요약</div><Text className="txt">{l.summary}</Text>
              <div className="lbl">느끼고 깨달은 점 및 실천</div><Text className="txt">{l.reflection}</Text>
            </>
          ) : <div className="small muted">아직 제출하지 않았어요.</div>}
        </article>
      ))}</Loading>
    </Drawer>
  );
}

// ── 시청 현황 ──
export function AdminProgress() {
  const { user } = useAuth();
  const ctx = useSchoolCtx();
  const [major, setMajor] = useState(null);
  const [open, setOpen] = useState(null);
  const st = useLoad(() => api.get("/school/progress", { major_id: major }), [major]);
  return (
    <>
      <GuideHost svc={SVC} uid={user.id} steps={TEACHER_WELCOME} enabled />
      <PageHead title="시청 현황" lead="합격생이 1~4차시를 어디까지 봤는지, 내용 요약과 느낀 점을 작성했는지 확인합니다." help={HELP.progress}>
        <MajorFilter ctx={ctx} value={major} onChange={setMajor} id="pMajor" />
        <DocButton path="/school/work/docx" params={{ major_id: major, plan: 1 }} label="학생 기록 Word 내려받기" />
      </PageHead>
      <Loading state={st}>{(d) => {
        const L = d.lessons.length;
        const allDone = d.students.filter((s) => s.lessons.every((c) => c.rate >= d.done_rate)).length;
        const subs = d.students.reduce((a, s) => a + s.lessons.filter((c) => c.submitted).length, 0);
        const none = d.students.filter((s) => s.lessons.every((c) => c.rate === 0)).length;
        return (
          <>
            <section className="grid4">
              <Stat k="합격생" v={d.students.length} unit="명" />
              <Stat k={`${L}차시 모두 시청`} v={allDone} unit="명" />
              <Stat k="작성 완료(차시)" v={subs} unit={` / ${d.students.length * L}`} />
              <Stat k="아직 시작 안 함" v={none} unit="명" />
            </section>
            <section className="panel">
              <div className="panel-head"><h2>학생별 진행 상황</h2><span className="small muted">초록 = 시청 완료 · 노랑 = 시청 중</span></div>
              {d.students.length ? (
                <div className="table-wrap"><table>
                  <thead><tr><th>이름</th><th>학과</th><th><span className="mini-legend">{d.lessons.map((l) => <span key={l.n}>{l.n}</span>)}</span></th><th>작성</th><th /></tr></thead>
                  <tbody>{d.students.map((s) => {
                    const n = s.lessons.filter((c) => c.submitted).length;
                    return (
                      <tr key={s.id}>
                        <td><b>{s.name}</b></td><td>{s.major}</td>
                        <td><span className="mini">{s.lessons.map((c) => <span key={c.n} className={c.rate >= d.done_rate ? "done" : ""} title={c.rate + "%"}><i style={{ width: c.rate + "%" }} /></span>)}</span></td>
                        <td style={{ whiteSpace: "nowrap" }}><Chip tone={n === L ? "good" : n ? "yellow" : ""}>{n} / {L}</Chip></td>
                        <td><button className="btn sm" type="button" onClick={() => setOpen(s.id)}>작성 내용 보기</button></td>
                      </tr>
                    );
                  })}</tbody>
                </table></div>
              ) : <EmptyGuide title={major ? "이 학과에 가입한 학생이 아직 없어요" : "아직 가입한 학생이 없어요"}
                desc="회원 관리에서 학교 코드와 안내 문구를 복사해 학생들에게 보내 주세요. 학생이 가입하면 여기에 차시별 시청 상황이 보여요."
                action={{ to: "/admin/members", label: "학교 코드 보러 가기" }} />}
            </section>
            {ctx.data?.waiting_questions ? (
              <section className="panel row" style={{ justifyContent: "space-between" }}>
                <span>답변을 기다리는 질문이 <b>{ctx.data.waiting_questions}건</b> 있어요.</span>
                <Link className="btn primary sm" to="/admin/qna">답변하러 가기</Link>
              </section>
            ) : null}
          </>
        );
      }}</Loading>
      {open ? <StudentDrawer id={open} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

// ── 회원 관리·학교 코드(2026-11-24 학교마다 코드 하나, 학생이 학과·학년을 고름) ──
function inviteText(school, c) {
  const site = window.location.origin;
  return `[${school}] 준비해 가입 안내\n`
    + `1. 준비해 가입 화면에 접속하세요: ${site}/join?code=${c.code}\n`
    + `2. 학교 코드 ${c.code} 를 넣고, 학과·학년을 골라 가입하세요. (합격생은 학년에서 '예비 신입생'을 고르세요)\n`
    + (c.expires_on ? `가입 기한: ${fmtDate(c.expires_on)}까지\n` : "")
    + `우리동네 직업계고·기록해 계정이 이미 있다면 가입하지 말고 여기에서 로그인하세요: ${site}/login?code=${c.code}`;
}

export function AdminMembers() {
  const toast = useToast();
  const ctx = useSchoolCtx();
  const [major, setMajor] = useState(null);
  const [copyText, setCopyText] = useState("");
  const codes = useLoad(() => api.get("/school/codes"), []);
  const members = useLoad(() => api.get("/school/members", { major_id: major }), [major]);

  async function copy(c) {
    const text = inviteText(codes.data.school, c);
    try { await navigator.clipboard.writeText(text); setCopyText(""); toast("안내 문구를 복사했어요. 문자나 카카오톡에 붙여 넣으세요."); } catch { setCopyText(text); }
  }
  async function patch(c, body, msg) {
    try { codes.setData(await api.patch(`/school/codes/${c.id}`, body)); if (msg) toast(msg); } catch (ex) { toast(ex.message); }
  }
  async function renew() {
    if (!window.confirm("학교 코드를 새 코드로 바꿀까요?\n지금 코드는 바로 막혀요. 이미 가입한 학생은 그대로예요. 새 코드를 학생들에게 다시 보내 주세요.")) return;
    try { codes.setData(await api.post("/school/codes/renew")); toast("새 학교 코드로 바꿨어요. '안내 문구 복사'로 다시 보내 주세요."); } catch (ex) { toast(ex.message); }
  }
  // 가입한 학생 지우기(2026-11-26) — 학생 탈퇴와 같다. 우리동네 직업계고·기록해 계정은 남는다
  async function remove(s) {
    if (!window.confirm(`${s.name} 학생을 준비해에서 지울까요?\n시청 기록·내용 요약·3년 플랜·질문·게시판 글이 모두 지워지고 되돌릴 수 없어요.\n우리동네 직업계고·기록해 계정은 그대로라, 학교 코드로 다시 가입할 수 있어요.`)) return;
    try { await api.del(`/school/members/${s.id}`); toast(`${s.name} 학생을 지웠어요.`); members.reload(); codes.reload(); } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="회원 관리" lead="학교 코드를 신입생·재학생에게 보내면, 학생이 가입할 때 학과·학년을 골라 우리 학교 학생으로 등록됩니다." help={HELP.members} />
      <section className="panel">
        <div className="panel-head"><h2>학교 코드</h2><span className="small muted">학교마다 코드 하나예요. 학생이 가입 화면에서 코드를 넣고 학과·학년을 직접 골라요.</span></div>
        <Loading state={codes}>{(d) => {
          const c = d.code || d.codes?.[0];
          if (!c) return <Empty>학교 코드를 불러오지 못했어요.</Empty>;
          return (
            <>
              <div className="row" style={{ alignItems: "center", gap: 14 }}>
                <span className="code-big">{c.code}</span>
                {c.active && !c.expired ? <Chip tone="good">사용 중</Chip> : <Chip>{c.active ? "기한 지남" : "사용 중지"}</Chip>}
                <span className="small muted">가입한 학생 {c.used}명 · 가입 기한 {c.expires_on ? `${fmtDate(c.expires_on)}까지` : "없음"}</span>
              </div>
              <div className="row" style={{ marginTop: 12 }}>
                <button className="btn sm primary" type="button" onClick={() => copy(c)}>안내 문구 복사</button>
                {d.can_edit ? (
                  <>
                    <button className="btn sm" type="button" onClick={() => patch(c, { active: !c.active }, c.active ? "학교 코드를 사용 중지했어요. 새 학생이 가입할 수 없어요." : "학교 코드를 다시 쓸 수 있어요.")}>{c.active ? "사용 중지" : "다시 사용"}</button>
                    <label className="row small" htmlFor="codeExp" style={{ gap: 6 }}>가입 기한
                      <input type="date" id="codeExp" min={today()} value={c.expires_on || ""} onChange={(e) => patch(c, { expires_on: e.target.value || "" }, e.target.value ? "가입 기한을 정했어요." : "가입 기한을 없앴어요.")} />
                    </label>
                    <button className="btn sm ghost" type="button" onClick={renew}>새 코드로 바꾸기</button>
                  </>
                ) : <span className="small muted">학교 코드는 학교 전체를 맡은 선생님이 바꿀 수 있어요.</span>}
              </div>
            </>
          );
        }}</Loading>
        {copyText ? (
          <label className="field" htmlFor="copyBox" style={{ marginTop: 12 }}>복사가 막혀 있어요. 아래 문구를 선택해 직접 복사해 주세요.
            <textarea id="copyBox" readOnly value={copyText} onFocus={(e) => e.target.select()} />
          </label>
        ) : null}
      </section>
      <section className="panel">
        <div className="panel-head"><h2>가입한 학생</h2>
          <div className="row"><Chip>{members.data?.length ?? 0}명</Chip><MajorFilter ctx={ctx} value={major} onChange={setMajor} id="mMajor" /></div>
        </div>
        <Loading state={members}>{(list) => list.length ? (
          <div className="table-wrap"><table>
            <thead><tr><th>이름</th><th>학과</th><th>학년</th><th>기수(입학 연도)</th><th>연락처</th><th>이메일 (알림)</th><th>가입일</th><th>가입 코드</th><th></th></tr></thead>
            <tbody>{list.map((s) => (
              <tr key={s.id}>
                <td style={{ whiteSpace: "nowrap" }}><b>{s.name}</b></td><td style={{ whiteSpace: "nowrap" }}>{s.major}</td><td style={{ whiteSpace: "nowrap" }}>{s.grade}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {s.entry_year ? `${s.entry_year}년` : "-"}{" "}
                  {/* 유급·전학으로 기수와 실제 학년이 어긋난 학생(2026-11-23). 학년 표시·우리 기수 게시판이 따른다 */}
                  <button className="btn sm ghost" type="button" title="유급·전학 등으로 기수가 다를 때 고쳐요" onClick={async () => {
                    const v = window.prompt(`${s.name} 학생의 입학 연도(기수)를 적어 주세요.\n유급·전학으로 실제 학년과 다를 때만 고쳐요. 학년 표시와 우리 기수 게시판이 이 값을 따라요.`, s.entry_year || "");
                    if (!v || Number(v) === s.entry_year) return;
                    try {
                      await api.put(`/school/members/${s.id}/entry-year`, { entry_year: Number(v) });
                      toast(`${s.name} 학생의 기수를 ${v}년 입학으로 고쳤어요.`);
                      members.reload();
                    } catch (e) { toast(e.message); }
                  }}>고치기</button>
                </td>
                <td className="small" style={{ whiteSpace: "nowrap" }}>{s.phone || "-"}</td>
                <td className="small">{s.email}{s.notify ? "" : " (알림 끔)"}</td>
                <td style={{ whiteSpace: "nowrap" }}>{fmtDate(s.joined_at)}</td>
                <td><code>{s.join_code}</code></td>
                <td><button className="btn sm ghost" type="button" onClick={() => remove(s)}>지우기</button></td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Empty>아직 가입한 학생이 없어요.</Empty>}</Loading>
      </section>
    </>
  );
}

// ── 내용 요약·느낀 점 ──
export function AdminWork() {
  const ctx = useSchoolCtx();
  const [major, setMajor] = useState(null);
  const [lesson, setLesson] = useState(1);
  const st = useLoad(() => api.get("/school/work", { lesson, major_id: major }), [lesson, major]);
  return (
    <>
      <PageHead title="내용 요약·느낀 점" lead="차시별로 학생이 쓴 내용 요약과 느끼고 깨달은 점 및 실천을 읽어 봅니다." help={HELP.work}>
        <MajorFilter ctx={ctx} value={major} onChange={setMajor} id="wMajor" />
        <DocButton path="/school/work/docx" params={{ major_id: major }} label="1~4차시 일괄 내려받기" />
      </PageHead>
      <Loading state={st}>{(d) => {
        const got = d.students.filter((s) => s.submitted_at);
        return (
          <>
            <Tabs value={lesson} onChange={setLesson} items={d.lessons.map((x) => [x.n, `${x.n}차시${x.n === lesson ? ` (${got.length})` : ""}`])} />
            {got.length ? (
              <div className="grid2">
                {got.map((s) => (
                  <article className="sub" key={s.id}>
                    <div className="row" style={{ justifyContent: "space-between" }}><b>{s.name} <span className="muted small">{s.major}</span></b>
                      <span className="row"><span className="small muted">{fmtDate(s.submitted_at)}</span>
                        <DocButton sm path="/school/work/docx" params={{ student_id: s.id }} label="Word" /></span></div>
                    <div className="lbl">내용 요약</div><Text className="txt">{s.summary}</Text>
                    <div className="lbl">느끼고 깨달은 점 및 실천</div><Text className="txt">{s.reflection}</Text>
                  </article>
                ))}
              </div>
            ) : <Empty>아직 제출한 학생이 없어요.</Empty>}
            {d.students.length > got.length ? <p className="small muted" style={{ margin: 0 }}>아직 안 낸 학생: {d.students.filter((s) => !s.submitted_at).map((s) => s.name).join(", ")}</p> : null}
          </>
        );
      }}</Loading>
    </>
  );
}

// ── 학생 3년 플랜 ──
const hasPlan = (p) => !!(p.goal3 || Object.values(p.half || {}).some((v) => v));
function addDays(ds, n) { const [y, m, d] = ds.split("-").map(Number); return ymd(new Date(y, m - 1, d + n)); }
function sundayOf(d = new Date()) { return ymd(new Date(d.getFullYear(), d.getMonth(), d.getDate() - d.getDay())); }

function WeekTable({ list }) {
  const [key, setKey] = useState(sundayOf());
  const days = Array.from({ length: 7 }, (_, i) => addDays(key, i));
  const rows = list.map((s) => {
    const inWeek = s.events.filter((e) => e.date <= days[6] && evEnd(e) >= days[0]);
    return { s, n: inWeek.length, done: inWeek.filter((e) => e.done).length, goal: (s.weeks || {})[key] };
  }).sort((a, b) => (b.n + (b.goal ? 1 : 0)) - (a.n + (a.goal ? 1 : 0)));
  const active = rows.filter((r) => r.n || r.goal).length;
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="row">
          <button className="btn sm" type="button" onClick={() => setKey(addDays(key, -7))}>◀ 이전 주</button>
          <b style={{ fontVariantNumeric: "tabular-nums" }}>{dayLabel(days[0])} ~ {dayLabel(days[6])}</b>
          <button className="btn sm" type="button" onClick={() => setKey(addDays(key, 7))}>다음 주 ▶</button>
        </div>
        <span className="small muted">{list.length}명 중 <b>{active}명</b>이 이번 주 목표나 일정을 적었어요</span>
      </div>
      <section className="panel" style={{ padding: 0 }}>
        <div className="table-wrap"><table className="wk">
          <thead><tr><th>학생</th><th>주간 목표</th>{days.map((d, i) => <th key={d} className={i === 0 ? "sun" : i === 6 ? "sat" : ""}>{DOW[i]} {Number(d.slice(8))}</th>)}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.s.id}>
              <td style={{ whiteSpace: "nowrap" }}><b>{r.s.name}</b><div className="small muted">{r.s.major}</div><div className="small muted">일정 {r.n} · 완료 {r.done}</div></td>
              <td className="wk-goal">{r.goal || <span className="muted small">없음</span>}</td>
              {days.map((d) => (
                <td className="wk-day" key={d}>{r.s.events.filter((e) => e.date <= d && evEnd(e) >= d).map((e) => (
                  <span key={e.id} className={"wk-ev" + (e.done ? " done" : "")} title={e.text + (rangeLabel(e) ? ` (${rangeLabel(e)})` : "")}>{e.text}</span>
                ))}</td>
              ))}
            </tr>
          ))}</tbody>
        </table></div>
      </section>
      <p className="small muted" style={{ margin: 0 }}>노란색은 할 일, 초록색 줄긋기는 학생이 완료로 체크한 일정입니다. 여러 날 이어지는 일정은 해당 날짜마다 표시됩니다.</p>
    </>
  );
}

export function AdminPlans() {
  const ctx = useSchoolCtx();
  const [major, setMajor] = useState(null);
  const [tab, setTab] = useState("goals");
  const st = useLoad(() => api.get("/school/plans", { major_id: major }), [major]);
  return (
    <>
      <PageHead title="학생 3년 플랜" lead="학생이 3년 플랜 메뉴에 적은 목표와 주간 일정입니다. 진로 상담에 참고하세요.">
        <MajorFilter ctx={ctx} value={major} onChange={setMajor} id="plMajor" />
        <DocButton path="/school/work/docx" params={{ major_id: major, plan: 1 }} label="학생 기록 Word 내려받기" />
      </PageHead>
      <Tabs value={tab} onChange={setTab} items={[["goals", "3년·학년 목표"], ["week", "주간 일정"]]} />
      <Loading state={st}>{(list) => {
        if (!list.length) return <Empty>아직 가입한 학생이 없어요.</Empty>;
        if (tab === "week") return <WeekTable list={list} />;
        const sorted = [...list].sort((a, b) => Number(hasPlan(b)) - Number(hasPlan(a)));
        return (
          <>
            <p className="small muted" style={{ margin: 0 }}>{list.length}명 중 <b>{list.filter(hasPlan).length}명</b>이 목표를 작성했어요.</p>
            <div className="form">
              {sorted.map((s) => (
                <article className="sub" key={s.id}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <b>{s.name} <span className="muted small">{s.major}</span></b>
                    <span className="row">{hasPlan(s) ? <Chip tone="good">작성함</Chip> : <Chip>아직 작성 안 함</Chip>}
                      <DocButton sm path="/school/work/docx" params={{ student_id: s.id, plan: 1 }} label="Word" /></span>
                  </div>
                  {hasPlan(s) ? (
                    <>
                      <div className="lbl">3년 목표</div><Text className="txt goal3">{s.goal3 || "비어 있음"}</Text>
                      <div className="years">{[1, 2, 3].map((y) => (
                        <div className="year-card" key={y}>
                          <div className="yr">{y}학년</div>
                          {[["g", "최종 목표"], ["a", "상반기 3~8월"], ["b", "하반기 9~2월"]].map(([k, l]) => (
                            <div key={k}><div className="half-lbl">{l}</div><Text className="txt">{s.half[`${y}${k}`] || "비어 있음"}</Text></div>
                          ))}
                        </div>
                      ))}</div>
                    </>
                  ) : null}
                </article>
              ))}
            </div>
          </>
        );
      }}</Loading>
    </>
  );
}

// ── 영상 링크 관리 ──
function SlotEditor({ majorId }) {
  const toast = useToast();
  const st = useLoad(() => api.get("/school/videos", { major_id: majorId }), [majorId]);
  const [rows, setRows] = useState(null);
  const items = rows || Array.from({ length: 10 }, (_, i) => st.data?.[i] || { title: "", url: "" });
  const set = (i, k, v) => setRows(items.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  async function save(e) {
    e.preventDefault();
    const filled = items.filter((r) => r.title.trim() || r.url.trim());
    if (filled.some((r) => !r.title.trim() || !validUrl(r.url.trim()))) return toast("영상마다 제목과 http(s)로 시작하는 주소를 모두 넣어 주세요.");
    try {
      const out = await api.put("/school/videos", { major_id: majorId, items: filled.map((r) => ({ title: r.title.trim(), url: r.url.trim() })) });
      st.setData(out); setRows(null);
      toast("영상 링크를 저장했어요. 학생 화면에 바로 보여요.");
    } catch (ex) { toast(ex.message); }
  }
  if (st.loading && !st.data) return <Empty>불러오는 중이에요…</Empty>;
  return (
    <form className="form" onSubmit={save}>
      {items.map((v, i) => (
        <div className="slot" key={i}>
          <span className="no">{i + 1}</span>
          <input type="text" maxLength={40} placeholder="영상 제목" aria-label={`${i + 1}번 영상 제목`} value={v.title} onChange={(e) => set(i, "title", e.target.value)} />
          <input type="url" placeholder="https://www.youtube.com/watch?v=..." aria-label={`${i + 1}번 영상 주소`} value={v.url} onChange={(e) => set(i, "url", e.target.value)} />
          <button className="btn sm" type="button" onClick={() => setRows(items.map((r, j) => (j === i ? { title: "", url: "" } : r)))}>비우기</button>
        </div>
      ))}
      <div className="row"><button className="btn primary" type="submit">저장하기</button><span className="small muted">제목과 주소를 모두 넣은 칸만 학생에게 보입니다.</span></div>
    </form>
  );
}

export function AdminVideos() {
  const { user } = useAuth();
  const ctx = useSchoolCtx();
  const [major, setMajor] = useState(null);
  const mid = major || ctx.data?.majors[0]?.id;
  return (
    <>
      <PageHead title="영상 링크 관리" lead="유튜브 주소를 붙여 넣으면 학생 화면의 추천 영상에 바로 나타납니다. 학교 10개, 학과별 10개까지 올릴 수 있어요." />
      {!user.scope_major ? (
        <section className="panel"><div className="panel-head"><h2>학교 추천 영상</h2></div><SlotEditor majorId={null} /></section>
      ) : null}
      {ctx.data ? (
        <section className="panel">
          <div className="panel-head"><h2>학과 추천 영상</h2>
            <div className="row"><label className="small muted" htmlFor="vaMajor">학과</label>
              <MajorSelect id="vaMajor" majors={ctx.data.majors} value={mid} onChange={setMajor} /></div>
          </div>
          {mid ? <SlotEditor key={mid} majorId={mid} /> : <Empty>학과가 없어요.</Empty>}
        </section>
      ) : null}
    </>
  );
}

// ── 질문 답변 ──
export function AdminQna() {
  const toast = useToast();
  const { refreshBadges } = useAuth();
  const ctx = useSchoolCtx();
  const [filter, setFilter] = useState("wait");
  const [major, setMajor] = useState(null);
  const st = useLoad(() => api.get("/school/questions"), []);
  async function answer(q, text) {
    if (!text.trim()) return toast("답변을 적어 주세요.");
    try { st.setData(await api.post(`/school/questions/${q.id}/answer`, { answer: text })); toast("답변을 등록했어요."); refreshBadges(); } catch (ex) { toast(ex.message); }
  }
  return (
    <>
      <PageHead title="질문 답변" lead="학생이 올린 질문에 답합니다. 질문과 답변은 질문한 학생 본인과 관리자만 볼 수 있어요." />
      <Loading state={st}>{(all) => {
        const majors = ctx.data?.majors || [];
        const mid = major || majors[0]?.id;
        const wait = all.filter((q) => !q.answer).length;
        const qs = all.filter((q) => filter === "all" || (filter === "wait" ? !q.answer : filter === "school" ? q.kind === "school" : q.kind === "major" && q.major_id === mid));
        return (
          <>
            <Tabs value={filter} onChange={setFilter} items={[["wait", `답변 대기 (${wait})`], ["school", "학교 질문"], ["major", "학과 질문"], ["all", "전체"]]} />
            {filter === "major" ? (
              <div className="row" style={{ marginBottom: 12 }}>
                <label className="row" htmlFor="qaMajor"><b>학과</b>
                  <MajorSelect id="qaMajor" majors={majors} value={mid} onChange={setMajor} suffix={(m) => {
                    const mq = all.filter((q) => q.kind === "major" && q.major_id === m.id), mw = mq.filter((q) => !q.answer).length;
                    return ` (질문 ${mq.length}${mw ? ` · 대기 ${mw}` : ""})`;
                  }} />
                </label>
              </div>
            ) : null}
            {qs.length ? <div className="form">{qs.map((q) => <QaCard key={q.id + (q.answered_at || "")} q={q} admin onAnswer={answer} />)}</div>
              : <Empty>{filter === "wait" ? "모든 질문에 답변했어요." : "질문이 없어요."}</Empty>}
          </>
        );
      }}</Loading>
    </>
  );
}

// ── 공지·게시판 ──
function PostEditor({ board, majorId, label, placeholder, onDone }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    const fd = new FormData(e.target);
    const err = checkFiles(fd.getAll("files"));
    if (err) return toast(err);
    fd.set("board", board);
    if (majorId) fd.set("major_id", String(majorId));
    fd.set("notify", fd.get("mail") ? "true" : "false");
    fd.delete("mail");
    if (!fd.getAll("files").some((f) => f && f.name)) fd.delete("files");
    setBusy(true);
    try {
      const p = await api.form("/school/posts", fd);
      e.target.reset();
      toast(p.notified ? `글을 올리고 학생 ${p.notified}명에게 알림 메일을 보내고 있어요.` : "글을 올렸어요.");
      onDone();
    } catch (ex) { toast(ex.message); }
    setBusy(false);
  }
  return (
    <form className="form" onSubmit={submit}>
      <label className="field" htmlFor="pTitle">제목<input type="text" id="pTitle" name="title" required maxLength={60} placeholder={placeholder} /></label>
      <label className="field" htmlFor="pBody">내용<textarea id="pBody" name="body" required /></label>
      <FileField id="pFiles" />
      <label className="check" htmlFor="sendMail"><input type="checkbox" id="sendMail" name="mail" defaultChecked />
        <span>가입한 학생{majorId ? `(${label} 학생만)` : ""}에게 이메일로 알리기</span></label>
      <div className="row"><button className="btn primary" type="submit" disabled={busy}>{busy ? "올리는 중…" : "글 올리기"}</button></div>
    </form>
  );
}

function MailLog({ mails, ready }) {
  return (
    <section className="panel">
      <div className="panel-head"><h2>보낸 알림 메일</h2>{!ready ? <span className="small" style={{ color: "var(--warn)" }}>메일 발송이 아직 설정되지 않아 실제로 나가지 않아요.</span> : null}</div>
      {mails.length ? (
        <div className="list">{mails.map((m) => (
          <div className="row" style={{ justifyContent: "space-between" }} key={m.id}>
            <span><b>{m.subject}</b></span>
            <span className="small muted">{fmtDate(m.created_at)} · 학생 {m.recipients}명{m.failed ? ` · 실패 ${m.failed}` : ""}</span>
          </div>
        ))}</div>
      ) : <Empty>아직 보낸 알림 메일이 없어요.</Empty>}
    </section>
  );
}

function PostAdminList({ board, majorId, reloadKey }) {
  const toast = useToast();
  const st = useLoad(() => api.get("/school/posts", { board, major_id: majorId }), [board, majorId, reloadKey]);
  async function del(p) {
    if (!window.confirm(`'${p.title}' 글을 지울까요? 첨부 파일도 함께 지워져요.`)) return;
    try { await api.del(`/school/posts/${p.id}`); st.reload(); toast("글을 지웠어요."); } catch (ex) { toast(ex.message); }
  }
  return (
    <Loading state={st}>{(d) => (
      <>
        <section className="panel">
          <div className="panel-head"><h2>올린 글</h2><Chip>{d.posts.length}건</Chip></div>
          {d.posts.length ? (
            <div className="form">{d.posts.map((p) => (
              <details className="notice" key={p.id}>
                <summary><span className="row" style={{ minWidth: 0 }}><b>{p.title}</b>{p.files.length ? <Chip>첨부 {p.files.length}</Chip> : null}</span>
                  <span className="small muted">{p.author} · {fmtDate(p.created_at)}{p.notified ? ` · 알림 ${p.notified}명` : ""}</span></summary>
                <Text className="nb">{p.body}</Text>
                <div style={{ padding: "0 16px 16px" }}><Attachments files={p.files} /><button className="btn sm" type="button" onClick={() => del(p)}>글 삭제</button></div>
              </details>
            ))}</div>
          ) : <Empty>아직 올린 글이 없어요.</Empty>}
        </section>
        <MailLog mails={d.mails} ready={d.mail_ready} />
      </>
    )}</Loading>
  );
}

export function AdminNotice() {
  const [k, setK] = useState(0);
  return (
    <>
      <PageHead title="공지 관리" lead="여기서 올린 공지는 학생 화면의 공지사항과 홈에 바로 보입니다." />
      <section className="panel"><h2 style={{ marginBottom: 12 }}>새 공지 쓰기</h2>
        <PostEditor board="notice" placeholder="예: 반 배정 결과 안내" onDone={() => setK(k + 1)} />
      </section>
      <PostAdminList board="notice" reloadKey={k} />
    </>
  );
}

export function AdminBoard() {
  const { user } = useAuth();
  const ctx = useSchoolCtx();
  const [key, setKey] = useState(user.scope_major ? `m${user.scope_major.id}` : "info");
  const [k, setK] = useState(0);
  const majorId = key.startsWith("m") ? Number(key.slice(1)) : null;
  const majors = ctx.data?.majors || [];
  const label = majorId ? `${majors.find((m) => m.id === majorId)?.name || ""} 게시판` : "학교정보게시판";
  return (
    <>
      <PageHead title="게시판 관리" lead="학교정보게시판에는 학교 전반의 안내를, 학과별 게시판에는 학과 소식을 올립니다. 학생 화면의 게시판 메뉴에 바로 보입니다.">
        <label className="small muted" htmlFor="boardAdminKey">게시판</label>
        <select id="boardAdminKey" style={{ width: "auto" }} value={key} onChange={(e) => setKey(e.target.value)}>
          {!user.scope_major ? <option value="info">학교정보게시판</option> : null}
          {majors.map((m) => <option key={m.id} value={`m${m.id}`}>{m.name} 게시판</option>)}
        </select>
      </PageHead>
      <section className="panel"><h2 style={{ marginBottom: 12 }}>{label}에 글쓰기</h2>
        <PostEditor key={key} board={majorId ? "major" : "info"} majorId={majorId} label={label.replace(" 게시판", "")}
          placeholder={majorId ? "예: 실습실 이용 규칙" : "예: 학교 시설 안내"} onDone={() => setK(k + 1)} />
      </section>
      <PostAdminList board={majorId ? "major" : "info"} majorId={majorId} reloadKey={k} />
    </>
  );
}
