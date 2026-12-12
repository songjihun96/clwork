import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Card, DataTable, Empty, ErrorBox, FormModal, Loading, Modal, Page, Pager, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs } from "../../lib/api";
import { dt, rel } from "../../lib/format";

export function Community() {
  const [sp] = useSearchParams();
  const course = sp.get("course");
  const [tab, setTab] = useState(course ? "boards" : "boards");
  const boards = useAsync(() => api.get(`/api/boards${qs({ course_id: course })}`), [course]);
  return (
    <Page title={course ? "강의 소통" : "커뮤니티"} desc="질문은 언제든 남기세요. 실시간 채팅은 제공하지 않습니다.">
      <Tabs value={tab} onChange={setTab} tabs={[["boards", "게시판"], ["inquiries", "1:1 문의"], ["surveys", "만족도 조사"]]} />
      {tab === "boards" && (boards.loading ? <Loading /> : <div className="grid auto">{boards.data.items.map((b) => (
        <Link key={b.id} to={`/boards/${b.id}`} className="card"><h3>{b.name}</h3><span className="muted small">{{ notice: "공지", qna: "질문과 답변", free: "자유" }[b.kind]}</span></Link>))}</div>)}
      {tab === "inquiries" && <MyInquiries />}
      {tab === "surveys" && <Surveys inline />}
    </Page>
  );
}

export function BoardPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const list = usePagedList((f) => api.get(`/api/boards/${id}/posts${qs({ ...f, size: 20 })}`), { q: "", answer_status: "" }, [id]);
  const [write, setWrite] = useState(false);
  const b = list.data?.board;
  return (
    <Page title={b?.name || "게시판"} actions={<button className="btn primary" onClick={() => setWrite(true)}>글쓰기</button>}>
      <div className="toolbar"><input className="input grow" placeholder="제목·내용 검색" aria-label="검색" value={list.filters.q} onChange={(e) => list.setFilters({ ...list.filters, q: e.target.value })} />
        {b?.kind === "qna" && <select className="input" value={list.filters.answer_status} onChange={(e) => list.setFilters({ ...list.filters, answer_status: e.target.value })} aria-label="답변 상태">
          <option value="">전체</option><option value="open">답변 대기</option><option value="answered">답변 완료</option><option value="resolved">해결</option></select>}</div>
      <ErrorBox error={list.error} />
      <DataTable rows={list.data?.items} onRowClick={(r) => nav(`/posts/${r.id}`)} columns={[
        { key: "title", label: "제목", render: (r) => <span>{r.pinned && <span className="badge brand">공지</span>} {r.hidden && <span className="badge warn">숨김</span>} {r.title} {r.comments_count > 0 && <span className="muted">[{r.comments_count}]</span>}</span> },
        ...(b?.kind === "qna" ? [{ key: "answer_status", label: "상태", render: (r) => <Status value={r.answer_status} /> }] : []),
        { key: "author", label: "작성자", render: (r) => r.author.name }, { key: "views", label: "조회", num: true }, { key: "likes", label: "추천", num: true },
        { key: "created_at", label: "작성", render: (r) => rel(r.created_at) }]} />
      {list.data && <Pager page={list.page} size={20} total={list.data.total} onPage={list.setPage} />}
      {write && <FormModal title="글쓰기" onClose={() => setWrite(false)} fields={[{ name: "title", label: "제목", required: true, full: true },
        { name: "body", label: "내용", type: "textarea", rows: 8, required: true, full: true }]}
        onSubmit={async (v) => { const p = await api.post(`/api/boards/${id}/posts`, v); nav(`/posts/${p.id}`); }} />}
    </Page>
  );
}

export function PostPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: p, error, loading, reload } = useAsync(() => api.get(`/api/posts/${id}`), [id]);
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [report, setReport] = useState(null);
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const top = p.comments.filter((c) => !c.parent_id);
  const kids = (cid) => p.comments.filter((c) => c.parent_id === cid);
  const Comment = ({ c, child }) => (
    <div className="card" style={{ padding: 10, marginLeft: child ? 28 : 0, borderColor: p.accepted_comment_id === c.id ? "var(--good)" : undefined }}>
      <div className="row between"><b>{c.author.name} {c.is_staff_answer && <span className="badge info">강사 답변</span>} {p.accepted_comment_id === c.id && <span className="badge good">✓ 채택</span>}</b>
        <span className="muted small">{rel(c.created_at)}</span></div>
      <div style={{ whiteSpace: "pre-wrap" }}>{c.body}</div>
      <div className="row" style={{ marginTop: 4 }}>
        {!child && <button className="btn ghost sm" onClick={() => setReplyTo(c)}>답글</button>}
        {p.board.kind === "qna" && (p.is_author || p.can_moderate) && !p.accepted_comment_id && !child &&
          <button className="btn ghost sm" onClick={() => run(async () => { await api.post(`/api/posts/${id}/accept/${c.id}`); reload(); }, "답변을 채택했습니다.")}>채택</button>}
        <button className="btn ghost sm" onClick={() => setReport({ target_type: "comment", target_id: c.id })}>신고</button>
      </div>
    </div>);
  return (
    <Page>
      <Link to={`/boards/${p.board.id}`} className="small">← {p.board.name}</Link>
      <Card>
        <div className="row between"><h1 style={{ margin: 0 }}>{p.title}</h1>{p.answer_status && <Status value={p.answer_status} />}</div>
        <p className="muted small">{p.author.name} · {dt(p.created_at)} · 조회 {p.views}</p>
        <div style={{ whiteSpace: "pre-wrap", minHeight: 80 }}>{p.body}</div>
        {p.attachments.length > 0 && <div className="row">{p.attachments.map((a) => <button key={a.id} className="btn sm" onClick={() => run(() => download(a.url, a.filename))}>📎 {a.filename}</button>)}</div>}
        <hr />
        <div className="row">
          <button className={`btn sm ${p.liked ? "primary" : ""}`} aria-pressed={p.liked} onClick={() => run(async () => { await api.post(`/api/posts/${id}/like`); reload(); })}>👍 추천 {p.likes}</button>
          <button className="btn sm" onClick={() => setReport({ target_type: "post", target_id: p.id })}>신고</button>
          {p.is_author && <label className="btn sm">첨부<input type="file" hidden onChange={(e) => { const fd = new FormData(); fd.append("file", e.target.files[0]); run(async () => { await api.post(`/api/posts/${id}/attachments`, fd); reload(); }, "첨부했습니다."); }} /></label>}
          {(p.is_author || p.can_moderate) && <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/posts/${id}`); nav(`/boards/${p.board.id}`); }, "삭제했습니다.")}>삭제</button>}
        </div>
      </Card>
      <Card title={`댓글 ${p.comments.length}`}>
        <div className="stack">{top.map((c) => <div key={c.id} className="stack"><Comment c={c} />{kids(c.id).map((k) => <Comment key={k.id} c={k} child />)}</div>)}</div>
        <form className="stack" style={{ marginTop: 12 }} onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post(`/api/posts/${id}/comments`, { body: text, parent_id: replyTo?.id || null }); setText(""); setReplyTo(null); reload(); }); }}>
          {replyTo && <div className="small">↳ {replyTo.author.name}님에게 답글 <button type="button" className="btn ghost sm" onClick={() => setReplyTo(null)}>취소</button></div>}
          <textarea className="input" rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="댓글" required />
          <div><button className="btn primary">댓글 달기</button></div>
        </form>
      </Card>
      {report && <FormModal title="신고" onClose={() => setReport(null)} fields={[{ name: "reason", label: "신고 이유", required: true, full: true }]}
        onSubmit={(v) => api.post("/api/reports", { ...report, ...v })} submitLabel="신고하기" />}
    </Page>
  );
}

function MyInquiries() {
  const { data, loading, reload } = useAsync(() => api.get("/api/inquiries"), []);
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  return (
    <Card title="1:1 문의" actions={<button className="btn primary sm" onClick={() => setOpen(true)}>문의하기</button>}>
      {loading ? <Loading /> : <DataTable rows={data.items} onRowClick={(r) => nav(`/inquiries/${r.id}`)} columns={[
        { key: "title", label: "제목" }, { key: "category", label: "유형" }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
        { key: "created_at", label: "등록", render: (r) => dt(r.created_at) }]} empty="문의한 내역이 없습니다" />}
      {open && <FormModal title="1:1 문의" onClose={() => setOpen(false)} onSubmit={async (v) => { await api.post("/api/inquiries", v); reload(); }}
        initial={{ category: "general" }} fields={[{ name: "category", label: "유형", type: "select", placeholder: false,
          options: [["general", "일반"], ["course", "강의"], ["technical", "기술 문제"], ["payment", "결제"], ["account", "계정"]] },
          { name: "title", label: "제목", required: true }, { name: "body", label: "내용", type: "textarea", rows: 6, required: true, full: true }]} />}
    </Card>
  );
}

export function InquiryPage() {
  const { id } = useParams();
  const { data: q, loading, error, reload } = useAsync(() => api.get(`/api/inquiries/${id}`), [id]);
  const [text, setText] = useState("");
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={q.title} actions={<Status value={q.status} />}>
      <Card><p style={{ whiteSpace: "pre-wrap" }}>{q.body}</p><p className="muted small">{q.user.name} · {dt(q.created_at)}</p>
        {q.attachments.map((a) => <button key={a.id} className="btn sm" onClick={() => run(() => download(a.url, a.filename))}>📎 {a.filename}</button>)}
        <label className="btn sm">파일 첨부<input type="file" hidden onChange={(e) => { const fd = new FormData(); fd.append("file", e.target.files[0]); run(async () => { await api.post(`/api/inquiries/${id}/attachments`, fd); reload(); }); }} /></label></Card>
      {q.replies.map((r) => <Card key={r.id}><b>{r.staff ? "담당자 답변" : r.author.name}</b> <span className="muted small">{dt(r.created_at)}</span><p style={{ whiteSpace: "pre-wrap" }}>{r.body}</p></Card>)}
      {q.status !== "closed" && <Card><form className="stack" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post(`/api/inquiries/${id}/replies`, { body: text }); setText(""); reload(); }); }}>
        <textarea className="input" value={text} onChange={(e) => setText(e.target.value)} aria-label="추가 내용" required /><div><button className="btn primary">보내기</button></div></form></Card>}
    </Page>
  );
}

export function Surveys({ inline }) {
  const { data, loading, reload } = useAsync(() => api.get("/api/surveys"), []);
  const [open, setOpen] = useState(null);
  const body = loading ? <Loading /> : data.items.length ? (
    <div className="grid auto">{data.items.map((s) => (
      <div key={s.id} className="card"><h3>{s.title}</h3><p className="muted small">{s.description}{s.anonymous && " · 익명"}{s.close_at && ` · ${dt(s.close_at)}까지`}</p>
        {s.responded ? <span className="badge good">✓ 응답 완료</span> : <button className="btn primary sm" onClick={() => setOpen(s)}>응답하기</button>}</div>))}</div>
  ) : <Empty title="진행 중인 설문이 없습니다" />;
  return (
    <>{inline ? body : <Page title="만족도 조사">{body}</Page>}
      {open && <SurveyForm s={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); reload(); }} />}</>
  );
}

function SurveyForm({ s, onClose, onDone }) {
  const [ans, setAns] = useState({});
  const [run, busy] = useAction();
  const set = (k, v) => setAns({ ...ans, [k]: v });
  return (
    <Modal title={s.title} onClose={onClose} footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.post(`/api/surveys/${s.id}/responses`, { answers: ans }); onDone(); }, "응답했습니다.")}>제출</button></>}>
      {s.anonymous && <div className="alert info">익명 설문입니다. 응답자와 답이 연결되지 않습니다.</div>}
      {s.questions.map((q, i) => (
        <fieldset key={q.id} className="field" style={{ border: 0, padding: 0 }}>
          <legend style={{ fontWeight: 600 }}>{i + 1}. {q.text}{q.required && " *"}</legend>
          {q.type === "scale" && <div className="row">{Array.from({ length: q.scale }, (_, n) => n + 1).map((n) =>
            <button key={n} type="button" className={`btn sm ${ans[q.id] === n ? "primary" : ""}`} aria-pressed={ans[q.id] === n} onClick={() => set(q.id, n)}>{n}</button>)}</div>}
          {q.type === "single" && q.options.map((o) => <label key={o} className="check"><input type="radio" name={q.id} checked={ans[q.id] === o} onChange={() => set(q.id, o)} />{o}</label>)}
          {q.type === "multi" && q.options.map((o) => <label key={o} className="check"><input type="checkbox" checked={(ans[q.id] || []).includes(o)}
            onChange={(e) => set(q.id, e.target.checked ? [...(ans[q.id] || []), o] : (ans[q.id] || []).filter((x) => x !== o))} />{o}</label>)}
          {q.type === "text" && <textarea className="input" value={ans[q.id] || ""} onChange={(e) => set(q.id, e.target.value)} />}
        </fieldset>))}
    </Modal>
  );
}
