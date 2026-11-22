import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Card, Empty, ErrorBox, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, qs, withTenant } from "../../lib/api";
import { dt, hms, LEVELS, minutes, won } from "../../lib/format";
import { Comments, Reflection, Satisfaction } from "./CourseFeedback";
import { InstructorGrid, InstructorMini, PopularStrip, RankingList, RANK_TABS, RelatedCourses } from "./Discover";

// 강의 목록 위 보기 고르기: 전체 · 인기 · 급상승 · 평점 높은 · 새 강의 · 강사
const VIEWS = [["all", "전체 강의"], ...RANK_TABS, ["instructors", "강사"]];

function Thumb({ c }) {
  return <div className="thumb">{c.thumbnail_url ? <img src={withTenant(c.thumbnail_url)} alt="" /> : c.title}</div>;
}

export function Catalog() {
  const [sp, setSp] = useSearchParams();
  const view = VIEWS.some(([k]) => k === sp.get("rank")) ? sp.get("rank") : "all";
  const setView = (k) => setSp(k === "all" ? {} : { rank: k }, { replace: true });
  return (
    <Page title="강의" desc="수강할 수 있는 강의입니다.">
      <div className="dc-views" role="tablist" aria-label="강의 보기">
        {VIEWS.map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={view === k} className={view === k ? "on" : ""} onClick={() => setView(k)}>{l}</button>)}
      </div>
      {view === "all" ? <AllCourses /> : view === "instructors" ? <InstructorGrid /> : <RankingList kind={view} />}
    </Page>
  );
}

function AllCourses() {
  const cats = useAsync(() => api.get("/api/categories"), []);
  const list = usePagedList((f) => api.get(`/api/catalog${qs({ ...f, size: 24 })}`), { q: "", category_id: "", level: "" });
  const f = list.filters;
  return (
    <>
      {!f.q && !f.category_id && !f.level && list.page === 1 && <PopularStrip title="이번 주 많이 듣는 강의" />}
      <div className="toolbar" role="search">
        <input className="input grow" placeholder="강의 이름 검색" aria-label="강의 검색" value={f.q} onChange={(e) => list.setFilters({ ...f, q: e.target.value })} />
        <select className="input" aria-label="분류" value={f.category_id} onChange={(e) => list.setFilters({ ...f, category_id: e.target.value })}>
          <option value="">모든 분류</option>{(cats.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <select className="input" aria-label="난이도" value={f.level} onChange={(e) => list.setFilters({ ...f, level: e.target.value })}>
          <option value="">모든 난이도</option>{Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading /> : list.data.items.length ? (
        <>
          <div className="grid auto">
            {list.data.items.map((c) => (
              <Link key={c.id} to={`/courses/${c.id}`} className="card course-card">
                <Thumb c={c} />
                <div className="meta">
                  <div className="row"><span className="badge">{LEVELS[c.level]}</span>{c.category && <span className="badge">{c.category}</span>}
                    {c.enrolled && <span className="badge info">수강 중</span>}{c.price > 0 && <span className="badge brand">{won(c.price)}</span>}</div>
                  <h3>{c.title}</h3>
                  <span className="muted small">{c.summary}</span>
                  <span className="muted small">{c.instructors?.length > 0 && `${c.instructors.map((i) => i.name).join(", ")} · `}차시 {c.lesson_count}개 · {minutes(c.total_seconds)}{c.rating && ` · ★ ${c.rating}`}{c.review_count > 0 && ` (${c.review_count})`}</span>
                </div>
              </Link>))}
          </div>
          <Pager page={list.page} size={24} total={list.data.total} onPage={list.setPage} />
        </>
      ) : <Empty title="강의가 없습니다" />}
    </>
  );
}

function MaterialPreview({ m, onClose }) {
  const t = useAsync(() => (m.preview === "text" ? api.get(`/api/materials/${m.id}/text`) : Promise.resolve(null)), [m.id]);
  const url = withTenant(`${m.download_url}?inline=1`);
  return (
    <Modal title={m.title} onClose={onClose} wide>
      {m.preview === "pdf" && <PdfFrame url={`${m.download_url}?inline=1`} />}
      {m.preview === "image" && <AuthImage url={`${m.download_url}?inline=1`} alt={m.title} />}
      {m.preview === "text" && (t.loading ? <Loading /> : <pre style={{ whiteSpace: "pre-wrap", maxHeight: "65vh", overflow: "auto" }}>{t.data?.text || "본문을 뽑지 못한 파일입니다."}</pre>)}
      {!m.preview && <p>이 형식은 미리보기를 지원하지 않습니다.</p>}
      <span className="sr-only">{url}</span>
    </Modal>
  );
}

// 인증 헤더가 필요한 파일을 blob 으로 받아 보여 준다
function useBlobUrl(url) {
  return useAsync(async () => {
    const { request } = await import("../../lib/api");
    const res = await request("GET", url, undefined, { raw: true });
    if (!res.ok) throw new Error("파일을 열 수 없습니다.");
    return URL.createObjectURL(await res.blob());
  }, [url]);
}
function PdfFrame({ url }) {
  const b = useBlobUrl(url);
  return b.loading ? <Loading /> : b.error ? <ErrorBox error={b.error} /> : <iframe title="PDF 미리보기" src={b.data} style={{ width: "100%", height: "70vh", border: 0 }} />;
}
function AuthImage({ url, alt }) {
  const b = useBlobUrl(url);
  return b.loading ? <Loading /> : <img src={b.data} alt={alt} style={{ maxWidth: "100%" }} />;
}

export function MaterialsList({ items }) {
  const [open, setOpen] = useState(null);
  const [run] = useAction();
  if (!items?.length) return <Empty title="첨부 자료가 없습니다" />;
  return (
    <>
      <ul className="timeline">{items.map((m) => (
        <li key={m.id}><time>{m.filename.split(".").pop().toUpperCase()}</time>
          <div className="row between"><span>{m.title} <span className="muted small">({Math.round(m.size / 1024)}KB)</span></span>
            <span className="row">{m.preview && <button className="btn sm" onClick={() => setOpen(m)}>미리보기</button>}
              {m.downloadable && <button className="btn sm" onClick={() => run(async () => (await import("../../lib/api")).download(m.download_url, m.filename))}>내려받기</button>}</span></div></li>))}</ul>
      {open && <MaterialPreview m={open} onClose={() => setOpen(null)} />}
    </>
  );
}

export function CourseDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: c, error, loading, reload } = useAsync(() => api.get(`/api/courses/${id}`), [id]);
  const [tab, setTab] = useState("lessons");
  const [run, busy] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const firstOpen = c.lessons.find((l) => !l.my.completed) || c.lessons[0];
  return (
    <Page title={c.title} desc={c.summary} actions={
      c.can_view ? firstOpen && <Link className="btn primary" to={`/learn/${firstOpen.id}`}>{c.progress.ratio > 0 ? "이어서 학습" : "학습 시작"}</Link>
        : c.can_self_enroll ? <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.post(`/api/courses/${id}/enroll`); reload(); }, "수강 신청했습니다.")}>수강 신청</button>
          : c.price > 0 && !c.enrollment ? <button className="btn primary" onClick={() => nav(`/store?course=${id}`)}>이용권 구매</button> : null}>
      {!c.can_view && c.blocked_reason && <div className="alert warn">{c.blocked_reason}{c.unmet_prerequisites.length > 0 &&
        <> 먼저: {c.unmet_prerequisites.map((p) => <Link key={p.course_id} to={`/courses/${p.course_id}`} style={{ marginLeft: 6 }}>{p.title}</Link>)}</>}</div>}
      <div className="grid c3">
        <div style={{ gridColumn: "span 2" }}>
          <Tabs value={tab} onChange={setTab} tabs={[["lessons", "목차"], ["about", "소개"], ["materials", "자료"], ["tasks", "시험·과제"], ["reviews", "만족도"], ["reflection", "기록지"], ["comments", "댓글"]]} />
          {tab === "lessons" && (
            <Card>
              <ol style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {c.lessons.map((l, i) => (
                  <li key={l.id} style={{ padding: "10px 0", borderBottom: "1px solid var(--border)" }}>
                    <div className="row between">
                      <div><b>{i + 1}. {l.title}</b> {!l.required && <span className="badge">선택</span>}
                        <div className="small muted">{{ video: "영상", external: "외부 영상", document: "문서", scorm: "SCORM" }[l.kind]}{l.seconds > 0 && ` · ${hms(l.seconds)}`}
                          {l.my.last_watched_at && ` · 최근 ${dt(l.my.last_watched_at)}`}</div></div>
                      <div className="row" style={{ minWidth: 200 }}>
                        <div style={{ flex: 1 }}><Progress value={l.my.ratio} label={`${l.title} 진행률`} /></div>
                        {c.can_view && <Link className="btn sm" to={`/learn/${l.id}`}>{l.my.completed ? "다시 보기" : l.my.position > 0 ? "이어보기" : "보기"}</Link>}
                      </div>
                    </div>
                  </li>))}
              </ol>
            </Card>)}
          {tab === "about" && <Card><p style={{ whiteSpace: "pre-wrap" }}>{c.description || "소개가 없습니다."}</p>
            {c.objectives?.length > 0 && <><h3>학습 목표</h3><ul>{c.objectives.map((o) => <li key={o}>{o}</li>)}</ul></>}
            <dl className="kv"><dt>난이도</dt><dd>{LEVELS[c.level]}</dd><dt>예상 시간</dt><dd>{c.estimated_minutes ? `${c.estimated_minutes}분` : minutes(c.total_seconds)}</dd>
              <dt>강사</dt><dd>{c.instructors.length ? c.instructors.map((i, k) => <span key={i.id}>{k > 0 && ", "}<Link to={`/instructors/${i.id}`}>{i.name}</Link></span>) : "-"}</dd><dt>허용 배속</dt><dd>최대 {c.max_playback_rate}배</dd>
              <dt>완료 기준</dt><dd>{c.completion_rule?.type === "coverage" ? `실제 시청 구간 ${Math.round((c.completion_rule.threshold || 0.9) * 100)}% 이상` : c.completion_rule?.type === "chapters" ? "필수 챕터 모두 시청" : "지정 구간 시청"}</dd></dl></Card>}
          {tab === "materials" && <Card><MaterialsList items={c.materials} /></Card>}
          {tab === "tasks" && <Card>
            <h3>시험</h3>{c.exams.length ? <ul>{c.exams.map((e) => <li key={e.id}><Link to={`/exams/${e.id}`}>{e.title}</Link> <span className="muted small">{e.close_at && `~${dt(e.close_at)}`}</span></li>)}</ul> : <p className="muted">없음</p>}
            <h3>과제</h3>{c.assignments.length ? <ul>{c.assignments.map((a) => <li key={a.id}><Link to={`/assignments/${a.id}`}>{a.title}</Link> <span className="muted small">{a.due_at && `마감 ${dt(a.due_at)}`}</span></li>)}</ul> : <p className="muted">없음</p>}
          </Card>}
          {tab === "reviews" && <Satisfaction courseId={id} canWrite={!!c.enrollment} />}
          {tab === "reflection" && <Reflection courseId={id} courseTitle={c.title} />}
          {tab === "comments" && <Comments courseId={id} />}
        </div>
        <div className="stack">
          <Card title="내 진행 상황">
            <Progress value={c.progress.ratio} label="강의 진행률" />
            <p className="small muted" style={{ marginTop: 8 }}>{c.progress.completed ? "✓ 수강 완료" : `남은 필수 차시 ${c.progress.remaining_required.length}개`} · 학습 시간 {minutes(c.progress.watched_seconds)}</p>
            {c.enrollment?.due_at && <p className="small">마감 {dt(c.enrollment.due_at)}</p>}
          </Card>
          {c.instructors.slice(0, 2).map((i) => <InstructorMini key={i.id} id={i.id} />)}
          {c.can_view && <Card title="강의 소통"><Link className="btn block" to={`/community?course=${id}`}>질문과 답변 · 게시판</Link></Card>}
        </div>
      </div>
      <div style={{ marginTop: 16 }}><RelatedCourses courseId={id} /></div>
    </Page>
  );
}

export function CurriculumDetail() {
  const { id } = useParams();
  const { data: c, error, loading } = useAsync(() => api.get(`/api/curricula/${id}`), [id]);
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={c.title} desc={c.description}>
      <div className="grid c3">
        <Card title="구성 강의" className="span2">
          <ol style={{ paddingLeft: 18 }}>
            {c.items.map((it) => {
              const p = c.progress.courses[it.course_id] || {};
              return (
                <li key={it.id} style={{ marginBottom: 10 }}>
                  <div className="row between"><span>{it.stage && <span className="badge">{it.stage}</span>} <Link to={`/courses/${it.course_id}`}>{it.title}</Link> {!it.required && <span className="badge">선택</span>}</span>
                    {p.completed ? <Status value="completed" /> : null}</div>
                  <Progress value={p.ratio || 0} label={`${it.title} 진행률`} />
                </li>);
            })}
          </ol>
          {c.sequential && <p className="small muted">앞 강의를 완료해야 다음 강의를 들을 수 있습니다.</p>}
        </Card>
        <Card title="교육과정 진행">
          <Progress value={c.progress.ratio} label="교육과정 진행률" />
          {c.enrollment && <dl className="kv" style={{ marginTop: 10 }}><dt>상태</dt><dd><Status value={c.enrollment.status} /></dd>
            <dt>마감</dt><dd>{dt(c.enrollment.due_at)}</dd><dt>시작</dt><dd>{dt(c.enrollment.started_at)}</dd><dt>완료</dt><dd>{dt(c.enrollment.completed_at)}</dd></dl>}
        </Card>
      </div>
    </Page>
  );
}
