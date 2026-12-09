// 사진·파일 올리기: 여러 장 동시, 휴대폰 촬영, 사진첩, 드래그 앤 드롭, 진행률·취소·재시도,
// 미리보기, 순서 변경(끌기 + 위/아래 버튼), 대표 지정, 설명·대체 텍스트, 삭제.
import { useRef, useState } from "react";
import { Confirm, Lightbox, PfImg } from "./components";
import { fmtSize, pf, uploadMedia } from "./pfApi";

const IMG_EXT = ["jpg", "jpeg", "png", "webp"];

export default function MediaUploader({ activityId, ensureActivity, images, files, coverId, limits,
  onChange, onAiPhoto }) {
  const [queue, setQueue] = useState([]);   // {key, file, preview, progress, status, error, abort}
  const [drag, setDrag] = useState(false);
  const [dragId, setDragId] = useState(null);
  const [view, setView] = useState(-1);
  const [confirm, setConfirm] = useState(null);
  const [msg, setMsg] = useState("");
  const camRef = useRef(), picRef = useRef(), fileRef = useRef();

  const patch = (key, p) => setQueue((q) => q.map((x) => (x.key === key ? { ...x, ...p } : x)));

  const start = async (item, id) => {
    patch(item.key, { status: "uploading", progress: 0, error: "" });
    const up = uploadMedia({ file: item.file, activityId: id, onProgress: (p) => patch(item.key, { progress: p }) });
    patch(item.key, { abort: up.abort });
    try {
      await up.promise;
      setQueue((q) => q.filter((x) => x.key !== item.key));
      if (item.preview) URL.revokeObjectURL(item.preview);
      onChange();
    } catch (e) {
      patch(item.key, { status: e.aborted ? "cancelled" : "error", error: e.message });
    }
  };

  const addFiles = async (list) => {
    setMsg("");
    const arr = [...list];
    if (!arr.length) return;
    const maxImg = (limits?.image_max_mb || 15) * 1024 * 1024;
    const maxFile = (limits?.file_max_mb || 20) * 1024 * 1024;
    const allowed = [...IMG_EXT, ...(limits?.file_types || [])];
    const items = [];
    for (const f of arr) {
      const ext = (f.name.split(".").pop() || "").toLowerCase();
      const isImg = IMG_EXT.includes(ext) || (!f.name.includes(".") && f.type.startsWith("image/"));
      let error = "";
      if (!allowed.includes(ext) && !isImg) error = "지원하지 않는 형식입니다.";
      else if (f.size > (isImg ? maxImg : maxFile)) error = `${isImg ? limits?.image_max_mb : limits?.file_max_mb}MB를 넘습니다.`;
      items.push({ key: `${Date.now()}-${Math.random()}`, file: f, isImg, error,
        preview: isImg && !error ? URL.createObjectURL(f) : "", progress: 0,
        status: error ? "error" : "waiting" });
    }
    setQueue((q) => [...q, ...items]);
    let id = activityId;
    if (!id) {
      try { id = await ensureActivity(); } catch (e) {
        setMsg(e.message);
        setQueue((q) => q.map((x) => (items.some((i) => i.key === x.key) && x.status === "waiting"
          ? { ...x, status: "error", error: "먼저 제목을 입력해주세요." } : x)));
        return;
      }
    }
    // 동시에 3개씩 올린다(모바일 데이터에서 너무 많이 열지 않게).
    const waiting = items.filter((i) => i.status === "waiting");
    let idx = 0;
    const worker = async () => { while (idx < waiting.length) { const it = waiting[idx++]; await start(it, id); } };
    await Promise.all([worker(), worker(), worker()]);
  };

  const move = async (from, to) => {
    if (to < 0 || to >= images.length || from === to) return;
    const ids = images.map((m) => m.id);
    const [x] = ids.splice(from, 1);
    ids.splice(to, 0, x);
    await pf.reorder(activityId, ids);
    onChange();
  };

  const saveMeta = async (m, body) => { await pf.updateMedia(m.id, body); onChange(); };

  return (
    <div>
      <div className={`pfh-drop ${drag ? "on" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files); }}>
        <p><b>사진이나 파일을 여기로 끌어 놓으세요</b></p>
        <p className="meta">JPG·PNG·WEBP 사진 {limits?.image_max_mb || 15}MB, PDF·PPTX·DOCX·XLSX·ZIP {limits?.file_max_mb || 20}MB까지 ·
          위치 정보(EXIF)는 자동으로 지워져요</p>
        <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
          <button type="button" className="btn btn-primary" onClick={() => camRef.current.click()}>📷 촬영</button>
          <button type="button" className="btn" onClick={() => picRef.current.click()}>🖼 사진 선택</button>
          <button type="button" className="btn" onClick={() => fileRef.current.click()}>📎 파일 첨부</button>
        </div>
        <input ref={camRef} type="file" accept="image/*" capture="environment" hidden
          onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
        <input ref={picRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden
          onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
        <input ref={fileRef} type="file" accept=".pdf,.pptx,.docx,.xlsx,.zip" multiple hidden
          onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
      </div>
      {msg && <div className="notice notice-error">{msg}</div>}

      {queue.length > 0 && (
        <ul className="pfh-queue" aria-live="polite">
          {queue.map((it) => (
            <li key={it.key}>
              {it.preview ? <img src={it.preview} alt="" /> : <span className="pfh-file-ico">📎</span>}
              <div className="pfh-queue-main">
                <span className="pfh-ellipsis">{it.file.name}</span>
                {it.status === "uploading" && <progress max="100" value={it.progress} aria-label="올리는 중" />}
                {it.status === "waiting" && <span className="meta">대기 중</span>}
                {(it.status === "error" || it.status === "cancelled") && <span className="pfh-err">{it.error}</span>}
              </div>
              {it.status === "uploading" && <button type="button" className="btn btn-sm" onClick={() => it.abort?.()}>취소</button>}
              {(it.status === "error" || it.status === "cancelled") && !it.error.includes("형식") && !it.error.includes("MB") && (
                <button type="button" className="btn btn-sm" onClick={async () => {
                  let id = activityId;
                  try { if (!id) id = await ensureActivity(); start(it, id); } catch (e) { setMsg(e.message); }
                }}>다시 시도</button>
              )}
              {it.status !== "uploading" && (
                <button type="button" className="btn btn-sm btn-ghost" aria-label="목록에서 빼기"
                  onClick={() => setQueue((q) => q.filter((x) => x.key !== it.key))}>✕</button>
              )}
            </li>
          ))}
        </ul>
      )}

      {images.length > 0 && (
        <>
          <p className="meta" style={{ marginTop: 14 }}>사진 {images.length}장 · 끌어서 순서를 바꾸거나 ↑↓를 누르세요. ★ 표시가 대표 이미지입니다.</p>
          <ul className="pfh-media-list">
            {images.map((m, i) => (
              <li key={m.id} draggable onDragStart={() => setDragId(i)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => { e.preventDefault(); if (dragId != null) move(dragId, i); setDragId(null); }}
                className={m.id === coverId ? "is-cover" : ""}>
                <button type="button" className="pfh-thumb" onClick={() => setView(i)} aria-label="크게 보기">
                  <PfImg src={m.thumbnail_url} alt={m.alt_text || ""} />
                  {m.id === coverId && <span className="pfh-cover-star" aria-label="대표 이미지">★</span>}
                  {m.admin_hidden && <span className="badge badge-danger pfh-hidden-tag">관리자 숨김</span>}
                </button>
                <div className="pfh-media-meta">
                  <input className="input" defaultValue={m.caption} placeholder="사진 설명"
                    aria-label="사진 설명" onBlur={(e) => e.target.value !== m.caption && saveMeta(m, { caption: e.target.value })} />
                  <input className="input" defaultValue={m.alt_text} placeholder="대체 텍스트(화면 낭독용)"
                    aria-label="대체 텍스트" onBlur={(e) => e.target.value !== m.alt_text && saveMeta(m, { alt_text: e.target.value })} />
                  <div className="row" style={{ gap: 4 }}>
                    <button type="button" className="btn btn-sm" onClick={() => move(i, i - 1)} disabled={i === 0} aria-label="앞으로">↑</button>
                    <button type="button" className="btn btn-sm" onClick={() => move(i, i + 1)} disabled={i === images.length - 1} aria-label="뒤로">↓</button>
                    {m.id !== coverId && (
                      <button type="button" className="btn btn-sm" onClick={async () => { await pf.setCover(activityId, m.id); onChange(); }}>대표로</button>
                    )}
                    {onAiPhoto && <button type="button" className="btn btn-sm" onClick={() => onAiPhoto(m)}>✨ 설명 초안</button>}
                    <button type="button" className="btn btn-sm btn-danger" onClick={() => setConfirm(m)}>삭제</button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {files.length > 0 && (
        <>
          <p className="meta" style={{ marginTop: 14 }}>첨부 파일</p>
          <div className="notice" style={{ fontSize: 13 }}>
            ⚠ 학교·기관 내부 자료(과제 원본, 시험지, 다른 사람의 개인정보 등)는 외부에 공개하지 마세요.
            파일은 기본적으로 <b>공개 페이지에 나오지 않으며</b>, 아래에서 직접 켠 파일만 공개됩니다.
          </div>
          <ul className="pfh-file-list">
            {files.map((f) => (
              <li key={f.id}>
                <span className="pfh-file-ico">📎</span>
                <span className="pfh-ellipsis">{f.name}</span>
                <span className="meta">{fmtSize(f.size)}</span>
                <label className="pfh-switch"><input type="checkbox" checked={f.is_public}
                  onChange={(e) => {
                    if (e.target.checked && !window.confirm("이 파일을 공개 페이지·공유 링크에 내보낼까요? 기관 내부 자료가 아닌지 확인해주세요.")) return;
                    saveMeta(f, { is_public: e.target.checked });
                  }} /> 공개</label>
                <button type="button" className="btn btn-sm btn-danger" onClick={() => setConfirm(f)}>삭제</button>
              </li>
            ))}
          </ul>
        </>
      )}

      {view >= 0 && <Lightbox images={images} index={view} onClose={() => setView(-1)} />}
      {confirm && (
        <Confirm title="삭제할까요?" danger confirmLabel="삭제"
          message={`'${confirm.name || "사진"}'을(를) 지웁니다. 되돌릴 수 없어요.`}
          onCancel={() => setConfirm(null)}
          onConfirm={async () => { await pf.deleteMedia(confirm.id); setConfirm(null); onChange(); }} />
      )}
    </div>
  );
}
