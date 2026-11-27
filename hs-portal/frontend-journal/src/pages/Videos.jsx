import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";

/** 기록해 영상(2026-10-31). 무료 영상은 누구나, 유료 영상은 기록해 이용권 구매자만 본다.
 *  구매자가 아니면 유료 영상은 목록에 나오지 않고 개수만 안내한다(서버가 거른다). */
export default function Videos() {
  const { user } = useAuth();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.videos().then(setD).catch((e) => setError(e.message)); }, []);

  return (
    <div className="wrap page" style={{ maxWidth: 1000 }}>
      <span className="label">영상</span>
      <h1 style={{ margin: "4px 0 16px" }}>기록해 영상</h1>
      {error && <div className="notice notice-error">{error}</div>}
      {!d && !error && <p className="meta">불러오는 중…</p>}
      {d && d.locked_count > 0 && (
        <div className="notice vd-lock">
          <b>이용권 전용 영상 {d.locked_count}개</b>가 더 있어요. 기록해 이용권이 있으면 볼 수 있어요.{" "}
          {!user ? <Link to="/login?next=/videos">로그인</Link>
            : user.role === "student" ? <Link to="/cover-letters">학교 코드 넣기·이용권 알아보기 →</Link> : null}
        </div>
      )}
      {d && d.items.length === 0 && <p className="meta">아직 올라온 영상이 없어요.</p>}
      {d && d.items.length > 0 && (
        <div className="vd-grid">
          {d.items.map((v) => (
            <Link key={v.id} to={`/videos/${v.id}`} className="vd-card">
              <div className="vd-thumb">
                {v.thumbnail ? <img src={v.thumbnail} alt="" loading="lazy" /> : <span aria-hidden="true">▶</span>}
                <span className={`vd-badge${v.tier === "paid" ? " paid" : ""}`}>{v.tier === "paid" ? "이용권 전용" : "무료"}</span>
              </div>
              <b className="vd-title">{v.title}</b>
              {v.description && <span className="vd-desc">{v.description}</span>}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function VideoView() {
  const { id } = useParams();
  const { user } = useAuth();
  const [v, setV] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    setV(null); setError(null);
    api.video(id).then(setV).catch((e) => setError({ text: e.message, status: e.status }));
  }, [id]);

  return (
    <div className="wrap page" style={{ maxWidth: 960 }}>
      <Link to="/videos" className="btn btn-sm btn-ghost">← 영상 목록</Link>
      {error && (
        <div className="notice" style={{ marginTop: 12 }}>
          {error.text}{" "}
          {error.status === 402 && user?.role === "student" && <Link to="/cover-letters">학교 코드 넣기·이용권 알아보기 →</Link>}
          {error.status === 404 && !user && <Link to={`/login?next=/videos/${id}`}>로그인</Link>}
        </div>
      )}
      {!v && !error && <p className="meta">불러오는 중…</p>}
      {v && (
        <>
          <div className="vd-player">
            {v.youtube_id ? (
              <iframe title={v.title} src={`https://www.youtube-nocookie.com/embed/${v.youtube_id}?rel=0`}
                allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen" allowFullScreen />
            ) : (
              // 유료 영상은 내려받기 메뉴를 숨긴다(녹화는 웹에서 못 막아 이름을 겹쳐 띄운다).
              <video src={v.src} controls preload="metadata" playsInline
                controlsList={v.tier === "paid" ? "nodownload" : undefined}
                onContextMenu={v.tier === "paid" ? (e) => e.preventDefault() : undefined} />
            )}
            {v.watermark && <span className="vd-watermark" aria-hidden="true">{v.watermark}</span>}
          </div>
          <div className="row" style={{ gap: 8, marginTop: 12 }}>
            <span className={`vd-badge static${v.tier === "paid" ? " paid" : ""}`}>{v.tier === "paid" ? "이용권 전용" : "무료"}</span>
            <h1 style={{ margin: 0, fontSize: 20 }}>{v.title}</h1>
          </div>
          {v.description && <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.8, color: "var(--steel)" }}>{v.description}</p>}
          {v.tier === "paid" && (
            <p className="fg-small">이용권 구매자 전용 영상이에요. 녹화하거나 다른 곳에 올리지 말아 주세요.</p>
          )}
        </>
      )}
    </div>
  );
}
