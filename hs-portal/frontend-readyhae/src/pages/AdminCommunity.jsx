// 학교 관리자: 기수 게시판 관리 + 학과별 자격증·취업처 고치기(2026-11-22)
// 게시판: 학과 담당 선생님도 학교의 모든 기수·학과 게시판을 관리한다(사용자 결정). 작성자 이름이 보인다.
// 2026-11-23: 최종관리자(SuperCommunity)는 같은 화면으로 모든 학교 글을 관리한다. 선생님 화면엔 우리 학교 글만.
// (다른 학교 학생 것이 섞이면 '다른 학교 학생'으로만 보인다 — 기수 전체를 같은 학교 안으로 정해 지금은 그럴 일이 없다)
import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../App";
import { when } from "./Community";
import { Chip, Drawer, Empty, Loading, PageHead, Seg, Text, useLoad, useToast } from "../ui";

const STATUS = { ok: ["", ""], reported: ["warn", "신고됨"], hidden: ["warn", "자동 숨김"], deleted: ["", "지움"] };

function StatusChip({ s, deletedBy }) {
  const [tone, label] = STATUS[s] || STATUS.ok;
  if (!label) return null;
  return <Chip tone={tone}>{s === "deleted" && deletedBy ? `${deletedBy}이(가) 지움` : label}</Chip>;
}

export function SuperCommunity() {
  return <AdminCommunity base="/super/community" superMode />;
}

export function AdminCommunity({ base = "/school/community", superMode = false }) {
  const { refreshBadges } = useAuth();
  const boards = useLoad(() => api.get(`${base}/boards`), [base]);
  const [f, setF] = useState({ entry_year: "", board: "", category: "", status: "all", q: "" });
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(null);
  const [scope, majorId] = f.board === "cohort" ? ["cohort", null] : f.board === "major" ? ["major", null]
    : f.board ? ["major", Number(f.board)] : ["", null];
  const st = useLoad(() => api.get(`${base}/posts`, {
    entry_year: f.entry_year, scope, major_id: majorId, category: f.category, status: f.status, q: f.q, page,
  }), [f, page]);
  useEffect(() => { setPage(1); }, [f]);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));

  return (
    <>
      <PageHead title={superMode ? "기수 게시판 관리(모든 학교)" : "기수 게시판 관리"}
        lead={superMode ? "모든 학교의 기수 게시판 글이에요. 작성자·학교가 보이고, 연 기록은 남아요. 공개 여부와 무료/이용권 회원 이용은 '이용권·기능 설정'에서 정해요."
          : "학생들이 기수·학과별로 쓰는 익명 게시판이에요. 학생끼리는 익명이지만 선생님은 작성자를 볼 수 있어요. 신고가 쌓인 글은 자동으로 숨겨지니 확인해 주세요."} />
      <Loading state={boards}>{(b) => (
        <section className="panel">
          <div className="row">
            <label className="small muted" htmlFor="cmYear">기수</label>
            <select id="cmYear" style={{ width: "auto" }} value={f.entry_year} onChange={(e) => set("entry_year", e.target.value)}>
              <option value="">전체 기수</option>
              {b.years.map((y) => <option key={y.entry_year} value={y.entry_year}>{y.label}{y.students !== undefined ? ` · 학생 ${y.students}명` : ""} · 글 {y.posts}개</option>)}
            </select>
            <label className="small muted" htmlFor="cmBoard">게시판</label>
            <select id="cmBoard" style={{ width: "auto" }} value={f.board} onChange={(e) => set("board", e.target.value)}>
              <option value="">모든 게시판</option>
              <option value="cohort">기수 전체</option>
              {superMode ? <option value="major">학과 게시판 모두</option> : null}
              {(b.majors || []).map((m) => <option key={m.id} value={m.id}>{m.name} 게시판</option>)}
            </select>
            <select aria-label="게시판 종류" style={{ width: "auto" }} value={f.category} onChange={(e) => set("category", e.target.value)}>
              <option value="">자유·정보공유</option>
              {b.categories.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
            </select>
          </div>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <Seg label="상태" value={f.status} onChange={(v) => set("status", v)}
              items={[["all", "모든 글"], ["reported", `확인할 신고${st.data?.pending ?? b.pending ? ` (${st.data?.pending ?? b.pending})` : ""}`], ["deleted", "지운 글"]]} />
            <form className="row" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
              <input type="search" aria-label="글 검색" placeholder="제목·내용 검색" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 180 }} />
              <button className="btn sm" type="submit">검색</button>
            </form>
          </div>
        </section>
      )}</Loading>
      <Loading state={st}>{(d) => (
        <section className="panel">
          <div className="panel-head"><h2>글 목록</h2><Chip>{d.total}개</Chip></div>
          {!d.items.length ? <Empty>{f.status === "reported" ? "확인할 신고가 없어요." : "글이 없어요."}</Empty> : (
            <div className="bposts">
              {d.items.map((p) => (
                <button type="button" className="bpost" key={p.id} onClick={() => setOpen(p.id)}>
                  <div className="row" style={{ gap: 6 }}>
                    <StatusChip s={p.status} deletedBy={p.deleted_by} />
                    {p.reported_comments ? <Chip tone="warn">신고된 댓글 {p.reported_comments}</Chip> : null}
                    <b className="bpost-title">{p.title}</b>
                  </div>
                  <span className="bpost-preview">{p.preview}</span>
                  <span className="bpost-meta">
                    <span><b>{p.author.name}</b>{p.author.school && superMode ? ` · ${p.author.school}` : ""}{p.author.major ? ` · ${p.author.major}` : ""}</span>
                    <span>{p.entry_year}년 입학 · {p.board}</span><span>{when(p.created_at)}</span>
                    <span>♥ {p.like_count}</span><span>💬 {p.comment_count}</span><span>조회 {p.view_count}</span>{p.report_count ? <span>신고 {p.report_count}</span> : null}
                  </span>
                </button>
              ))}
            </div>
          )}
          {d.pages > 1 ? (
            <div className="row" style={{ justifyContent: "center", marginTop: 12 }}>
              <button className="btn sm" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>이전</button>
              <span className="small muted">{page} / {d.pages}</span>
              <button className="btn sm" type="button" disabled={page >= d.pages} onClick={() => setPage(page + 1)}>다음</button>
            </div>
          ) : null}
        </section>
      )}</Loading>
      {open ? <PostDrawer base={base} superMode={superMode} id={open} onClose={() => setOpen(null)} onChanged={() => { st.reload(); boards.reload(); refreshBadges(); }} /> : null}
    </>
  );
}

function PostDrawer({ base, superMode, id, onClose, onChanged }) {
  const toast = useToast();
  const st = useLoad(() => api.get(`${base}/posts/${id}`), [id]);
  async function act(fn, msg) {
    try { st.setData(await fn()); toast(msg); onChanged(); } catch (e) { toast(e.message); }
  }
  return (
    <Loading state={st}>{(p) => (
      <Drawer title={p.title} sub={p.board} onClose={onClose}
        // 작성자가 직접 지운 글은 되살리지 않는다(2026-11-26)
        actions={!p.own ? null : p.status === "deleted" ? (p.deleted_by === "작성자" ? null :
          <button className="btn sm" type="button" onClick={() => act(() => api.post(`${base}/posts/${p.id}/restore`), "글을 되살렸어요.")}>되살리기</button>
        ) : (
          <>
            {p.status !== "ok" ? <button className="btn sm" type="button" onClick={() => act(() => api.post(`${base}/posts/${p.id}/restore`), "문제없음으로 처리했어요. 학생들에게 다시 보여요.")}>문제없음</button> : null}
            <button className="btn sm primary" type="button" onClick={() => window.confirm("이 글을 지울까요? 학생 화면에서 사라져요.") && act(() => api.del(`${base}/posts/${p.id}`), "글을 지웠어요.")}>글 지우기</button>
          </>
        )}>
        <div className="form">
          <div className="row" style={{ gap: 6 }}>
            <StatusChip s={p.status} deletedBy={p.deleted_by} />
            <span className="small"><b>{p.author.name}</b>{p.school ? ` · ${p.school}` : ""}{p.author.major ? ` · ${p.author.major}` : ""} · {when(p.created_at)} · ♥ {p.like_count} · 조회 {p.view_count}</span>
          </div>
          {!p.own ? <p className="small muted" style={{ margin: 0 }}>다른 학교 학생이 쓴 글이에요. 우리 학교 학생의 댓글만 관리할 수 있어요.</p> : null}
          {p.report_count ? <p className="preview-note" style={{ margin: 0 }}>신고 {p.report_count}건: {p.reasons.join(", ")}</p> : null}
          <Text className="bview-body">{p.body}</Text>
          <h3 style={{ margin: "8px 0 0" }}>댓글 {p.comments.length}개</h3>
          {p.comments.length ? (
            <div className="list">
              {p.comments.map((c) => (
                <div className="bcomment" key={c.id} style={c.parent_id ? { marginLeft: 20 } : undefined}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="row" style={{ gap: 6 }}>
                      {c.parent_id ? <span className="muted" aria-label="답글">↳</span> : null}
                      <b>{c.who}</b><span className="small">({c.author.name}{c.author.school && superMode ? ` · ${c.author.school}` : ""}{c.author.major ? ` · ${c.author.major}` : ""})</span>
                      <StatusChip s={c.status} deletedBy={c.deleted_by} />
                      <span className="small muted">{when(c.created_at)}</span>
                    </span>
                    <span className="row" style={{ gap: 4 }}>{!c.own ? null : <>
                      {c.status !== "ok" && c.deleted_by !== "작성자" ? <button className="btn sm" type="button" onClick={() => act(() => api.post(`${base}/comments/${c.id}/restore`), c.status === "deleted" ? "댓글을 되살렸어요." : "문제없음으로 처리했어요.")}>{c.status === "deleted" ? "되살리기" : "문제없음"}</button> : null}
                      {c.status !== "deleted" ? <button className="btn sm ghost" type="button" onClick={() => window.confirm("이 댓글을 지울까요?") && act(() => api.del(`${base}/comments/${c.id}`), "댓글을 지웠어요.")}>지우기</button> : null}
                    </>}</span>
                  </div>
                  {c.report_count ? <div className="small" style={{ color: "var(--warn)" }}>신고 {c.report_count}건: {c.reasons.join(", ")}</div> : null}
                  <Text>{c.body}</Text>
                </div>
              ))}
            </div>
          ) : <Empty>댓글이 없어요.</Empty>}
        </div>
      </Drawer>
    )}</Loading>
  );
}

// ── 학과별 자격증·취업처 ──

const lines = (arr) => (arr || []).join("\n");
const unlines = (s) => String(s || "").split("\n").map((x) => x.trim()).filter(Boolean);

export function AdminCareer() {
  const list = useLoad(() => api.get("/school/career"), []);
  const [mid, setMid] = useState(null);
  useEffect(() => { if (!mid && list.data?.length) setMid(list.data[0].id); }, [list.data, mid]);
  return (
    <>
      <PageHead title="학과 자격증·취업처" lead="입학전 공부하기의 '자격증'과 '전공관련직업'을 우리 학교 학과에 맞게 고쳐요. 고치지 않은 학과는 계열 공통 내용이 그대로 보여요." />
      <Loading state={list}>{(d) => !d.length ? <Empty>학과가 없어요. 학교 정보에서 학과를 먼저 만들어 주세요.</Empty> : (
        <>
          <section className="panel row">
            <label className="small muted" htmlFor="crMajor">학과</label>
            <select id="crMajor" style={{ width: "auto" }} value={mid || ""} onChange={(e) => setMid(Number(e.target.value))}>
              {d.map((m) => <option key={m.id} value={m.id}>{m.name}{m.custom_certs || m.custom_jobs ? " · 학교가 고침" : ""}</option>)}
            </select>
          </section>
          {mid ? <CareerEditor key={mid} id={mid} onSaved={list.reload} /> : null}
        </>
      )}</Loading>
    </>
  );
}

function CareerEditor({ id, onSaved }) {
  const toast = useToast();
  const st = useLoad(() => api.get(`/school/career/${id}`), [id]);
  const [certs, setCerts] = useState(null);
  const [jobs, setJobs] = useState(null);
  useEffect(() => {
    if (!st.data) return;
    const d = st.data;
    setCerts(Object.fromEntries(d.cert_levels.map((lv) => [lv.key, lines(d.certs[lv.key])])));
    setJobs(Object.fromEntries(d.job_cats.map((c) => {
      const j = d.jobs[c.key] || {};
      return [c.key, { jobs: lines(j.jobs), where: j.where || "", prep: j.prep || "" }];
    })));
  }, [st.data]);

  async function save(body, msg) {
    try { st.setData(await api.put(`/school/career/${id}`, body)); toast(msg); onSaved(); } catch (e) { toast(e.message); }
  }
  const stamp = (k) => (st.data?.edits?.[k] ? `${st.data.edits[k].by} 선생님 · ${st.data.edits[k].at}` : "");

  return (
    <Loading state={st}>{(d) => !certs || !jobs ? null : (
      <>
        <section className="panel">
          <div className="panel-head">
            <h2>자격증 {d.custom.certs ? <Chip tone="yellow">학교가 고침 · {stamp("certs")}</Chip> : <Chip>{d.content_name ? `${d.content_name} 계열 공통` : "계열 미정"}</Chip>}</h2>
            <div className="row">
              {d.custom.certs ? <button className="btn sm ghost" type="button" onClick={() => window.confirm("계열 공통 자격증으로 되돌릴까요? 학교가 적은 내용은 지워져요.") && save({ reset_certs: true }, "계열 기본으로 되돌렸어요.")}>계열 기본으로 되돌리기</button> : null}
              <button className="btn sm primary" type="button" onClick={() => save({ certs: Object.fromEntries(Object.entries(certs).map(([k, v]) => [k, unlines(v)])) }, "자격증을 저장했어요. 학생 화면에 바로 보여요.")}>자격증 저장</button>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: 0 }}>한 줄에 자격증 하나씩 적어 주세요(단계마다 20개까지).</p>
          <div className="career-grid">
            {d.cert_levels.map((lv) => (
              <label className="field" key={lv.key} htmlFor={`cert-${lv.key}`}>{lv.name} <span className="small muted">{lv.when}</span>
                <textarea id={`cert-${lv.key}`} rows={6} value={certs[lv.key]} onChange={(e) => setCerts({ ...certs, [lv.key]: e.target.value })} placeholder="예: 전기기능사" />
              </label>
            ))}
          </div>
        </section>
        <section className="panel">
          <div className="panel-head">
            <h2>전공관련직업·취업처 {d.custom.jobs ? <Chip tone="yellow">학교가 고침 · {stamp("jobs")}</Chip> : <Chip>{d.content_name ? `${d.content_name} 계열 공통` : "계열 미정"}</Chip>}</h2>
            <div className="row">
              {d.custom.jobs ? <button className="btn sm ghost" type="button" onClick={() => window.confirm("계열 공통 취업처로 되돌릴까요? 학교가 적은 내용은 지워져요.") && save({ reset_jobs: true }, "계열 기본으로 되돌렸어요.")}>계열 기본으로 되돌리기</button> : null}
              <button className="btn sm primary" type="button" onClick={() => save({ jobs: Object.fromEntries(Object.entries(jobs).map(([k, v]) => [k, { jobs: unlines(v.jobs), where: v.where, prep: v.prep }])) }, "취업처를 저장했어요. 학생 화면에 바로 보여요.")}>취업처 저장</button>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: 0 }}>분야마다 직업은 한 줄에 하나씩, '이런 곳'에는 우리 학교 졸업생이 많이 가는 회사·기관을 적어 주세요. 직업과 '이런 곳'을 모두 비운 분야는 학생 화면에서 빠져요.</p>
          <div className="form">
            {d.job_cats.map((c) => (
              <fieldset className="career-job" key={c.key}>
                <legend>{c.name}</legend>
                <label className="field" htmlFor={`job-${c.key}`}>직업
                  <textarea id={`job-${c.key}`} rows={3} value={jobs[c.key].jobs} onChange={(e) => setJobs({ ...jobs, [c.key]: { ...jobs[c.key], jobs: e.target.value } })} placeholder="예: 생산기술직" />
                </label>
                <label className="field" htmlFor={`where-${c.key}`}>이런 곳(취업처)
                  <input id={`where-${c.key}`} type="text" maxLength={400} value={jobs[c.key].where} onChange={(e) => setJobs({ ...jobs, [c.key]: { ...jobs[c.key], where: e.target.value } })} placeholder="예: ○○전자, △△중공업(최근 3년 졸업생 취업)" />
                </label>
                <label className="field" htmlFor={`prep-${c.key}`}>준비할 것
                  <input id={`prep-${c.key}`} type="text" maxLength={400} value={jobs[c.key].prep} onChange={(e) => setJobs({ ...jobs, [c.key]: { ...jobs[c.key], prep: e.target.value } })} placeholder="예: 기능사 2개, 출결, 면접" />
                </label>
              </fieldset>
            ))}
          </div>
        </section>
      </>
    )}</Loading>
  );
}
