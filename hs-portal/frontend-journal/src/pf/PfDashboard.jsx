import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBox, Loading, PfImg, PfNav, VisBadge } from "./components";
import AiOrganize from "./AiOrganize";
import { fmtPeriod, pf } from "./pfApi";

export function ActivityCard({ a }) {
  return (
    <Link to={`/pf/${a.id}`} className="pfh-card">
      <div className="pfh-card-cover">
        {a.cover ? <PfImg src={a.cover.thumbnail_url} alt={a.cover.alt_text || a.title} />
          : <div className="pfh-card-empty" aria-hidden>{a.category_label?.slice(0, 2)}</div>}
        {a.image_count > 1 && <span className="pfh-count">사진 {a.image_count}</span>}
      </div>
      <div className="pfh-card-body">
        <div className="row" style={{ gap: 6 }}>
          <span className="badge">{a.category_label}</span>
          <VisBadge v={a.visibility} />
          {a.status === "draft" && <span className="badge badge-new">작성 중</span>}
          {a.admin_hidden && <span className="badge badge-danger">공개 제한</span>}
        </div>
        <b className="pfh-card-title">{a.title}</b>
        <span className="meta">{fmtPeriod(a)}</span>
        {a.summary && <p className="pfh-card-sum">{a.summary}</p>}
      </div>
    </Link>
  );
}

export default function PfDashboard() {
  const nav = useNavigate();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [showAi, setShowAi] = useState(false);
  const load = () => { setError(""); pf.dashboard().then(setD).catch((e) => setError(e.message)); };
  useEffect(load, []);

  if (error) return <div className="wrap page"><PfNav /><ErrorBox error={error} onRetry={load} /></div>;
  if (!d) return <Loading />;
  return (
    <div className="wrap page pfh">
      <PfNav />
      <div className="row pfh-head">
        <div>
          <span className="label">포트폴리오</span>
          <h1>활동을 기록하고, 사진으로 증명해요</h1>
        </div>
        <div className="spacer" />
        <button type="button" className="btn btn-primary" onClick={() => nav("/pf/new")}>+ 새 포트폴리오</button>
      </div>
      <p className="pfh-lead">제목과 사진만 있어도 시작할 수 있어요. 나머지는 천천히 채워도 됩니다.
        완성하면 공개 페이지와 PDF로 내보낼 수 있어요.</p>

      {d.has_new_draft && (
        <div className="notice" style={{ marginTop: 12 }}>
          쓰다 만 새 포트폴리오가 있어요. <Link to="/pf/new">이어서 쓰기</Link>
        </div>
      )}

      <div className="pfh-stats">
        <div><b>{d.total}</b><span>전체</span></div>
        <div><b>{d.published}</b><span>완성</span></div>
        <div><b>{d.drafts}</b><span>작성 중</span></div>
        <div><b>{d.image_count}</b><span>사진</span></div>
        <div><b>{d.by_visibility.public || 0}</b><span>공개</span></div>
      </div>

      <div className="pfh-quick">
        <Link to="/pf/timeline" className="panel">🗓 <b>타임라인</b><span>시간 순서로 보기</span></Link>
        <Link to="/pf/profile" className="panel">🌐 <b>내 공개 페이지</b>
          <span>{d.profile.page_visibility === "public" ? "공개 중" : d.profile.page_visibility === "link" ? "링크로만 공유 중" : "아직 비공개"}</span></Link>
        <Link to="/pf/export" className="panel">📄 <b>PDF 만들기</b><span>제출용 포트폴리오</span></Link>
        <button type="button" className="panel pfh-quick-btn" onClick={() => setShowAi(true)} disabled={!d.total}>
          ✨ <b>AI로 정리하기</b><span>요약·역량·대표 활동 추천</span></button>
      </div>

      <div className="row" style={{ marginTop: 28 }}>
        <h2 style={{ margin: 0 }}>최근 활동</h2>
        <div className="spacer" />
        <Link to="/pf/list" className="btn btn-sm btn-ghost">전체 보기 →</Link>
      </div>
      {d.recent.length === 0 ? (
        <div className="empty">
          <h3>첫 포트폴리오를 만들어 보세요</h3>
          <p>수업 시간에 만든 작품, 동아리 활동, 자격증 준비… 무엇이든 좋아요.</p>
          <div className="row" style={{ justifyContent: "center", marginTop: 12 }}>
            <Link to="/pf/new" className="btn btn-primary">새로 만들기</Link>
            <Link to="/pf/new?from=journal" className="btn">내 일지에서 가져오기</Link>
          </div>
        </div>
      ) : (
        <div className="pfh-grid">{d.recent.map((a) => <ActivityCard key={a.id} a={a} />)}</div>
      )}

      <p className="meta" style={{ marginTop: 28 }}>
        예전 방식(테마별 페이지 편집)의 포트폴리오는 <Link to="/portfolio">여기</Link>에서 계속 볼 수 있어요.
      </p>
      {showAi && <AiOrganize onClose={() => { setShowAi(false); load(); }} />}
    </div>
  );
}
