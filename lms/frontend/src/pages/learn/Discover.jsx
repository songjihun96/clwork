// 강의 찾기: 랭킹(인기·급상승·평점·새 강의), 강사 프로필·목록, 함께 들으면 좋은 강의.
// 숫자는 서버가 실제 기록(수강·시청·완강·후기)에서 계산한다. 다른 사람 이름은 나오지 않는다(후기 이름은 가림).
import { Link, useParams } from "react-router-dom";
import { Empty, ErrorBox, Loading, Page, useAsync } from "../../components/ui";
import { api, withTenant } from "../../lib/api";
import { LEVELS, num, rel, won } from "../../lib/format";

export const RANK_TABS = [["popular", "인기"], ["rising", "급상승"], ["rating", "평점 높은"], ["new", "새 강의"]];
const RANK_HELP = {
  popular: "수강생 수와 요즘 듣는 사람, 완강률·별점을 함께 봐서 매깁니다.",
  rising: "이번 주 새 수강생이 지난 3주 평균보다 많이 늘어난 강의입니다.",
  rating: "후기가 적은 강의는 평균 쪽으로 당겨 계산해서, 후기 1~2개짜리 만점이 위로 튀지 않습니다.",
  new: "최근 30일 안에 공개된 강의입니다.",
};

function Metric({ c, kind }) {
  const m = c.metrics || {};
  const bits = [];
  if (kind === "rising" && m.new_7d) bits.push(<span key="r" className="dc-up">이번 주 +{num(m.new_7d)}명</span>);
  if (m.learners) bits.push(<span key="l">수강생 {num(m.learners)}명</span>);
  if (m.rating) bits.push(<span key="s">★ {m.rating.toFixed(1)} <span className="muted">({num(m.reviews)})</span></span>);
  if (m.completion >= 0.5 && m.learners >= 3) bits.push(<span key="c">완강률 {Math.round(m.completion * 100)}%</span>);
  return bits.length ? <span className="dc-metrics">{bits}</span> : null;
}

function Thumb({ c, small }) {
  return <span className={`dc-thumb ${small ? "sm" : ""}`}>{c.thumbnail_url ? <img src={withTenant(c.thumbnail_url)} alt="" /> : <b aria-hidden="true">{c.title.slice(0, 1)}</b>}</span>;
}

export function RankingList({ kind }) {
  const { data, loading, error } = useAsync(() => api.get(`/api/rankings?kind=${kind}&limit=20`), [kind]);
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  return (
    <>
      <p className="small muted" style={{ margin: "0 0 10px" }}>{RANK_HELP[kind]}</p>
      {data.items.length === 0 ? <Empty title={kind === "rising" ? "이번 주에 크게 늘어난 강의가 아직 없어요" : kind === "rating" ? "후기가 달린 강의가 아직 없어요" : kind === "new" ? "최근 30일 안에 나온 강의가 없어요" : "강의가 없습니다"} />
        : <ol className="dc-rank">{data.items.map((c) => (
          <li key={c.id}>
            <Link to={`/courses/${c.id}`} className="dc-rank-row">
              <span className={`dc-no ${c.rank <= 3 ? "top" : ""}`}>{c.rank}</span>
              <Thumb c={c} />
              <span className="dc-body">
                <span className="dc-tags">{c.new && <span className="badge info">NEW</span>}{c.category && <span className="badge">{c.category}</span>}
                  <span className="badge">{LEVELS[c.level]}</span>{c.enrolled && <span className="badge good">수강 중</span>}</span>
                <b className="dc-title">{c.title}</b>
                <span className="small muted dc-sub">{c.instructors?.map((i) => i.name).join(", ")}{c.summary && ` · ${c.summary}`}</span>
                <Metric c={c} kind={kind} />
              </span>
              <span className="dc-price">{c.price > 0 ? won(c.price) : "무료"}</span>
            </Link>
          </li>))}</ol>}
    </>
  );
}

// 홈·강의 목록 위의 짧은 띠(상위 몇 개)
export function PopularStrip({ title = "지금 인기 있는 강의", kind = "popular", limit = 5 }) {
  const { data } = useAsync(() => api.get(`/api/rankings?kind=${kind}&limit=${limit}`), [kind, limit]);
  if (!data?.items?.length) return null;
  return (
    <section className="card dc-strip" aria-label={title}>
      <div className="card-head"><h3>{title}</h3><Link to={`/catalog?rank=${kind}`}>순위 전체</Link></div>
      <div className="dc-strip-row">{data.items.map((c) => (
        <Link key={c.id} to={`/courses/${c.id}`} className="dc-mini">
          <span className={`dc-no ${c.rank <= 3 ? "top" : ""}`}>{c.rank}</span>
          <Thumb c={c} small />
          <span className="dc-mini-t"><b>{c.title}</b><Metric c={c} kind={kind} /></span>
        </Link>))}</div>
    </section>
  );
}

function Avatar({ p, size = 56 }) {
  return <span className="dc-avatar" style={{ width: size, height: size, fontSize: size * 0.42 }}>{p.photo_url ? <img src={withTenant(p.photo_url)} alt="" /> : p.name.slice(0, 1)}</span>;
}

function Stats({ s }) {
  if (!s) return null;
  return (
    <span className="dc-istats">
      <span><b>{num(s.learners)}</b>수강생</span><span><b>{num(s.courses)}</b>강의</span>
      <span><b>{s.rating ? `★ ${s.rating.toFixed(1)}` : "-"}</b>후기 {num(s.reviews)}</span>
    </span>
  );
}

export function InstructorGrid() {
  const { data, loading, error } = useAsync(() => api.get("/api/instructors"), []);
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  if (!data.items.length) return <Empty title="소개된 강사가 없어요" />;
  return (
    <div className="dc-igrid">{data.items.map((p) => (
      <Link key={p.id} to={`/instructors/${p.id}`} className="card dc-icard">
        <Avatar p={p} size={64} />
        <b>{p.name}</b>
        {p.headline && <span className="small muted">{p.headline}</span>}
        {p.specialties.length > 0 && <span className="dc-chips">{p.specialties.slice(0, 4).map((x) => <span key={x} className="badge">{x}</span>)}</span>}
        <Stats s={p.stats} />
      </Link>))}</div>
  );
}

// 강의 상세 옆의 강사 카드
export function InstructorMini({ id }) {
  const { data: p } = useAsync(() => api.get(`/api/instructors/${id}`).catch(() => null), [id]);
  if (!p) return null;
  return (
    <section className="card dc-imini" aria-label="강사">
      <div className="row" style={{ gap: 12, alignItems: "center" }}>
        <Avatar p={p} size={52} />
        <div style={{ minWidth: 0 }}><span className="small muted">강사</span><b style={{ display: "block" }}>{p.name}</b>
          {p.headline && <span className="small muted">{p.headline}</span>}</div>
      </div>
      <Stats s={p.stats} />
      <Link className="btn block" to={`/instructors/${p.id}`}>강사 프로필·다른 강의</Link>
    </section>
  );
}

export function RelatedCourses({ courseId }) {
  const { data } = useAsync(() => api.get(`/api/courses/${courseId}/related`), [courseId]);
  if (!data?.items?.length) return null;
  return (
    <section className="card dc-related" aria-label="함께 들으면 좋은 강의">
      <div className="card-head"><h3>함께 들으면 좋은 강의</h3></div>
      <div className="dc-rel-row">{data.items.map((c) => (
        <Link key={c.id} to={`/courses/${c.id}`} className="dc-rel">
          <Thumb c={c} />
          <b>{c.title}</b>
          <span className="small muted">{c.reason}</span>
          <Metric c={c} />
        </Link>))}</div>
    </section>
  );
}

const LINK_LABEL = { website: "웹사이트", youtube: "유튜브", instagram: "인스타그램", blog: "블로그", kakao: "카카오톡 채널" };

export function InstructorPage() {
  const { id } = useParams();
  const { data: p, loading, error } = useAsync(() => api.get(`/api/instructors/${id}`), [id]);
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const links = Object.entries(p.links || {});
  return (
    <Page>
      <section className="dc-phero">
        <Avatar p={p} size={104} />
        <div className="dc-phero-t">
          <span className="small muted">강사</span>
          <h1>{p.name}</h1>
          {p.headline && <p className="dc-headline">{p.headline}</p>}
          {p.specialties.length > 0 && <div className="dc-chips">{p.specialties.map((x) => <span key={x} className="badge brand">{x}</span>)}</div>}
          {links.length > 0 && <div className="dc-links">{links.map(([k, u]) => <a key={k} href={u} target="_blank" rel="noopener noreferrer">{LINK_LABEL[k] || k} ↗</a>)}</div>}
        </div>
        <Stats s={p.stats} />
      </section>
      <div className="grid c3">
        <div style={{ gridColumn: "span 2" }} className="stack">
          {(p.bio || p.career) && (
            <section className="card">
              <div className="card-head"><h3>소개</h3></div>
              {p.bio && <p style={{ whiteSpace: "pre-wrap", marginTop: 0 }}>{p.bio}</p>}
              {p.career && <><h4 style={{ marginBottom: 6 }}>경력</h4><ul className="dc-career">{p.career.split("\n").filter(Boolean).map((c) => <li key={c}>{c}</li>)}</ul></>}
            </section>)}
          <section className="card">
            <div className="card-head"><h3>강의 {p.courses.length}개</h3></div>
            {p.courses.length ? <div className="dc-rel-row wide">{p.courses.map((c) => (
              <Link key={c.id} to={`/courses/${c.id}`} className="dc-rel">
                <Thumb c={c} />
                <b>{c.title}</b>
                <span className="small muted">{c.price > 0 ? won(c.price) : "무료"}{c.enrolled && " · 수강 중"}</span>
                <Metric c={c} />
              </Link>))}</div> : <Empty title="지금 볼 수 있는 강의가 없어요" />}
          </section>
        </div>
        <div className="stack">
          <section className="card">
            <div className="card-head"><h3>수강생 후기</h3></div>
            {p.reviews.length ? <ul className="dc-reviews">{p.reviews.map((r, i) => (
              <li key={i}><span className="dc-stars" aria-label={`별점 ${r.rating}`}>{"★".repeat(r.rating)}{"☆".repeat(5 - r.rating)}</span>
                <p>{r.body}</p><span className="small muted">{r.name} · {r.course} · {rel(r.at)}</span></li>))}</ul>
              : <p className="small muted">아직 후기가 없어요.</p>}
          </section>
        </div>
      </div>
    </Page>
  );
}
