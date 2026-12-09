import { useEffect, useRef, useState } from "react";
import { api } from "../api";

export const JOURNAL_PHOTO_LIMIT = 10;

/** 로그인해야 받는 사진. <img src> 는 Authorization 헤더를 못 붙이므로
 *  fetch 로 받아 blob 주소를 만들어 쓴다. 공유 화면처럼 주소에 토큰이 붙어
 *  있는 경우(auth=false)는 그냥 src 로 쓴다. */
function Photo({ src, auth, alt, ...rest }) {
  const [url, setUrl] = useState(auth ? "" : src);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!auth) { setUrl(src); return undefined; }
    let alive = true;
    let made = "";
    setFailed(false);
    api.loadImageUrl(src)
      .then((u) => { made = u; if (alive) setUrl(u); else URL.revokeObjectURL(u); })
      .catch(() => alive && setFailed(true));
    return () => { alive = false; if (made) URL.revokeObjectURL(made); };
  }, [src, auth]);
  if (failed) return <div className="journal-photo-broken" aria-label="사진을 불러오지 못했습니다">!</div>;
  if (!url) return <div className="journal-photo-loading" aria-hidden="true" />;
  return <img src={url} alt={alt} loading="lazy" {...rest} />;
}

/** 크게 보기. 아무 곳이나 누르거나 Esc 로 닫는다. */
function Viewer({ image, auth, onClose }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="veil journal-photo-viewer" role="dialog" aria-label="사진 크게 보기" onClick={onClose}>
      <Photo src={image.url} auth={auth} alt={image.caption || "활동 사진"} />
    </div>
  );
}

/** 읽기 전용 사진 묶음(선생님 열람·공유 화면). */
export function JournalPhotoGallery({ images, auth = true }) {
  const [open, setOpen] = useState(null);
  if (!images || images.length === 0) return null;
  return (
    <div className="journal-photos">
      <div className="label">활동 사진 {images.length}장</div>
      <div className="journal-photo-grid">
        {images.map((img) => (
          <button key={img.id} type="button" className="journal-photo" onClick={() => setOpen(img)}
            aria-label="사진 크게 보기">
            <Photo src={img.thumbnail_url} auth={auth} alt={img.caption || "활동 사진"} />
          </button>
        ))}
      </div>
      {open && <Viewer image={open} auth={auth} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** 일지 쓰는 화면의 사진 칸. 올리면 바로 서버에 보내 두고, 어떤 사진을
 *  붙일지는 일지를 저장할 때 확정된다(images 의 id 순서 그대로). */
export function JournalPhotoEditor({ images, onChange, onError }) {
  const input = useRef(null);
  const [uploading, setUploading] = useState(0);
  const [open, setOpen] = useState(null);
  const left = JOURNAL_PHOTO_LIMIT - images.length;

  const pick = async (e) => {
    const files = Array.from(e.target.files || []);
    e.target.value = "";   // 같은 사진을 다시 고를 수 있게
    if (!files.length) return;
    const take = files.slice(0, Math.max(0, left));
    if (files.length > take.length) {
      onError?.(`사진은 일지 한 건에 ${JOURNAL_PHOTO_LIMIT}장까지 붙일 수 있습니다.`);
    }
    setUploading((n) => n + take.length);
    // 한 장씩 차례로 올린다. 느린 데이터망에서 한꺼번에 보내면 모두 늦어진다.
    for (const f of take) {
      try {
        const img = await api.uploadJournalImage(f);
        onChange((list) => [...list, img]);
      } catch (err) {
        onError?.(err.message);
      } finally {
        setUploading((n) => n - 1);
      }
    }
  };

  const remove = (img) => {
    onChange((list) => list.filter((i) => i.id !== img.id));
    // 아직 저장 안 한 사진은 서버에서도 바로 지운다(저장된 사진은 서버가 무시하고,
    // 일지를 저장할 때 빠진다).
    api.deleteJournalImage(img.id).catch(() => {});
  };

  const move = (idx, dir) =>
    onChange((list) => {
      const next = [...list];
      const j = idx + dir;
      if (j < 0 || j >= next.length) return list;
      [next[idx], next[j]] = [next[j], next[idx]];
      return next;
    });

  return (
    <section className="journal-photos journal-section">
      <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
        <span className="label">활동 사진</span>
        <span className="meta">{images.length}/{JOURNAL_PHOTO_LIMIT}</span>
      </div>
      <div className="journal-photo-grid">
        {images.map((img, i) => (
          <div key={img.id} className="journal-photo">
            <button type="button" className="journal-photo-open" onClick={() => setOpen(img)}
              aria-label="사진 크게 보기">
              <Photo src={img.thumbnail_url} auth alt={`활동 사진 ${i + 1}`} />
            </button>
            <button type="button" className="journal-photo-x" onClick={() => remove(img)}
              aria-label="이 사진 빼기" title="빼기">×</button>
            {images.length > 1 && (
              <div className="journal-photo-move">
                <button type="button" onClick={() => move(i, -1)} disabled={i === 0}
                  aria-label="앞으로">‹</button>
                <button type="button" onClick={() => move(i, 1)} disabled={i === images.length - 1}
                  aria-label="뒤로">›</button>
              </div>
            )}
          </div>
        ))}
        {Array.from({ length: uploading }).map((_, i) => (
          <div key={`up${i}`} className="journal-photo"><div className="journal-photo-loading" /></div>
        ))}
        {left - uploading > 0 && (
          <button type="button" className="journal-photo-add" onClick={() => input.current?.click()}>
            <span aria-hidden="true">＋</span>
            사진 추가
          </button>
        )}
      </div>
      <input ref={input} type="file" accept="image/*" multiple hidden onChange={pick} />
      <p className="journal-group-hint" style={{ margin: "8px 0 0" }}>
        실습·행사·수업 활동 사진을 붙일 수 있습니다. 저장해야 일지에 붙습니다.
        선생님께 제출하거나 링크로 공유하면 사진도 함께 보입니다.
      </p>
      {open && <Viewer image={open} auth onClose={() => setOpen(null)} />}
    </section>
  );
}
