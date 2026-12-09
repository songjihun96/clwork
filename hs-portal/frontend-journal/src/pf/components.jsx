// 포트폴리오 화면 공용 부품.
import { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { authedBlobUrl, VIS_LABEL } from "./pfApi";
import "./pf.css";

/** 사진. authed 이면 토큰을 붙여 받아오고(내 화면), 아니면 주소 그대로(공개 화면). */
export function PfImg({ src, alt = "", authed = true, className = "", style, onClick, lazy = true }) {
  const [url, setUrl] = useState(authed ? "" : src);
  const [err, setErr] = useState(false);
  useEffect(() => {
    let live = true;
    setErr(false);
    if (!src) return undefined;
    if (!authed) { setUrl(src); return undefined; }
    authedBlobUrl(src).then((u) => live && setUrl(u)).catch(() => live && setErr(true));
    return () => { live = false; };
  }, [src, authed]);
  if (!src || err) return <div className={`pfh-img-missing ${className}`} style={style} role="img" aria-label={alt || "사진 없음"}>사진</div>;
  if (!url) return <div className={`pfh-img-loading ${className}`} style={style} aria-busy="true" />;
  return <img src={url} alt={alt} className={className} style={style} onClick={onClick}
    loading={lazy ? "lazy" : "eager"} decoding="async" />;
}

/** 반응형 갤러리: 원본 비율 유지(세로 정렬 기둥), 클릭하면 확대 보기. */
export function Gallery({ images, authed = true, max }) {
  const [open, setOpen] = useState(-1);
  if (!images?.length) return null;
  const shown = max ? images.slice(0, max) : images;
  return (
    <>
      <div className="pfh-gallery" aria-label={`사진 ${images.length}장`}>
        {shown.map((m, i) => (
          <figure key={m.id} className="pfh-gallery-item">
            <button type="button" className="pfh-gallery-btn" onClick={() => setOpen(i)}
              aria-label={`${i + 1}번째 사진 크게 보기`}>
              <PfImg src={m.thumbnail_url || m.url} alt={m.alt_text || m.caption || ""} authed={authed}
                style={m.width && m.height ? { aspectRatio: `${m.width} / ${m.height}` } : undefined} />
            </button>
            {m.caption && <figcaption>{m.caption}</figcaption>}
          </figure>
        ))}
      </div>
      {max && images.length > max && (
        <button type="button" className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setOpen(max)}>
          사진 {images.length}장 모두 보기
        </button>
      )}
      {open >= 0 && <Lightbox images={images} index={open} authed={authed} onClose={() => setOpen(-1)} />}
    </>
  );
}

/** 확대 보기: 좌우 버튼·키보드·손가락 밀기, 전체 개수, 사진별 설명. */
export function Lightbox({ images, index, onClose, authed = true }) {
  const [i, setI] = useState(index);
  const touch = useRef(null);
  const n = images.length;
  const go = (d) => setI((v) => (v + d + n) % n);
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") go(1);
      if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [n]);
  const m = images[i];
  return (
    <div className="pfh-lightbox" role="dialog" aria-modal="true" aria-label="사진 크게 보기"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      onTouchStart={(e) => { touch.current = e.touches[0].clientX; }}
      onTouchEnd={(e) => {
        if (touch.current == null) return;
        const dx = e.changedTouches[0].clientX - touch.current;
        if (Math.abs(dx) > 40) go(dx < 0 ? 1 : -1);
        touch.current = null;
      }}>
      <div className="pfh-lb-top">
        <span>{i + 1} / {n}</span>
        <button type="button" className="pfh-lb-close" onClick={onClose} aria-label="닫기">✕</button>
      </div>
      <div className="pfh-lb-stage">
        {n > 1 && <button type="button" className="pfh-lb-nav prev" onClick={() => go(-1)} aria-label="이전 사진">‹</button>}
        <PfImg key={m.id} src={m.url} alt={m.alt_text || m.caption || ""} authed={authed} lazy={false} className="pfh-lb-img" />
        {n > 1 && <button type="button" className="pfh-lb-nav next" onClick={() => go(1)} aria-label="다음 사진">›</button>}
      </div>
      {(m.caption || m.activity_title) && (
        <div className="pfh-lb-caption">
          {m.activity_title && <b>{m.activity_title}</b>} {m.caption}
        </div>
      )}
    </div>
  );
}

export function VisBadge({ v }) {
  return <span className={`pfh-vis pfh-vis-${v}`}>{VIS_LABEL[v] || v}</span>;
}

export function Confirm({ title, message, confirmLabel = "확인", danger, onConfirm, onCancel, busy }) {
  return (
    <div className="veil" role="dialog" aria-modal="true" onClick={(e) => e.target === e.currentTarget && onCancel()}>
      <div className="modal">
        <h3 style={{ marginTop: 0 }}>{title}</h3>
        <p style={{ color: "var(--steel)", lineHeight: 1.7 }}>{message}</p>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
          <button type="button" className="btn" onClick={onCancel} disabled={busy}>취소</button>
          <button type="button" className={`btn ${danger ? "btn-danger" : "btn-primary"}`}
            onClick={onConfirm} disabled={busy}>{busy ? "처리 중…" : confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}

/** 포트폴리오 영역 상단 메뉴. 좁은 화면에서는 가로로 밀어 본다. */
export function PfNav() {
  const tabs = [["/pf", "대시보드", true], ["/pf/list", "목록"], ["/pf/timeline", "타임라인"],
    ["/pf/profile", "공개 페이지·공유"], ["/pf/export", "PDF"]];
  return (
    <nav className="pfh-tabs" aria-label="포트폴리오 메뉴">
      {tabs.map(([to, label, end]) => (
        <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? "on" : "")}>{label}</NavLink>
      ))}
    </nav>
  );
}

export function Section({ title, hint, children, defaultOpen = true, step }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className={`pfh-section ${open ? "open" : ""}`}>
      <button type="button" className="pfh-section-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        {step && <span className="pfh-step">{step}</span>}
        <span className="pfh-section-title">{title}</span>
        <span className="pfh-chev" aria-hidden>{open ? "−" : "+"}</span>
      </button>
      {open && (
        <div className="pfh-section-body">
          {hint && <p className="pfh-hint">{hint}</p>}
          {children}
        </div>
      )}
    </section>
  );
}

export function Loading({ text = "불러오는 중…" }) {
  return <div className="wrap page"><p role="status">{text}</p></div>;
}

export function ErrorBox({ error, onRetry }) {
  return (
    <div className="notice notice-error" role="alert">
      {error}
      {onRetry && <button type="button" className="btn btn-sm" style={{ marginLeft: 10 }} onClick={onRetry}>다시 시도</button>}
    </div>
  );
}

export function useIsMobile(width = 720) {
  const [m, setM] = useState(() => typeof window !== "undefined" && window.innerWidth < width);
  useEffect(() => {
    const f = () => setM(window.innerWidth < width);
    window.addEventListener("resize", f);
    return () => window.removeEventListener("resize", f);
  }, [width]);
  return m;
}
