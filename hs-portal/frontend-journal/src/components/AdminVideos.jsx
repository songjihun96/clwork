import { useEffect, useRef, useState } from "react";
import { api, uploadVideoChunk } from "../api";

/** 관리자 — 기록해 영상(2026-10-31).
 *  무료: 누구나 · 유료: 기록해 이용권 구매자만. 유료는 파일로만 올린다(유튜브 링크는 새면 못 막는다).
 *  큰 파일은 8MB 조각으로 나눠 올린다(기록해 nginx 가 요청 하나를 12MB 로 막는다). 끊기면 이어 올린다. */
const EMPTY = { title: "", description: "", tier: "free", source: "upload", youtube_url: "", is_published: false, sort_order: 0 };
const mb = (n) => (!n ? "" : n >= 1024 ** 3 ? `${+(n / 1024 ** 3).toFixed(1)}GB` : `${(n / 1024 / 1024).toFixed(1)}MB`);

export default function AdminVideos() {
  const [d, setD] = useState(null);
  const [form, setForm] = useState(null);       // 만들기·고치기
  const [msg, setMsg] = useState(null);
  const [up, setUp] = useState(null);           // { id, pct, name }
  const [file, setFile] = useState(null);       // 만들기·고치기 창에서 고른 영상 파일
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);
  const target = useRef(null);
  const resume = useRef({});                    // 영상 id → 멈춘 파일(이름·크기)
  const load = () => api.adminVideos().then(setD).catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { load(); }, []);

  // 만들기·고치기 창에서 파일까지 고르면 [만들기] 한 번으로 만들기 → 올리기 → (공개 체크 시) 공개까지 이어 간다.
  const save = async () => {
    setMsg(null);
    const wantPublic = !!form.is_published;
    const isUpload = form.source === "upload";
    if (isUpload && wantPublic && !file && !form.upload_done) {
      setMsg({ type: "error", text: "공개하려면 영상 파일을 골라 주세요. 파일 없이 저장하려면 '공개'를 끄세요." });
      return;
    }
    if (file && file.size > d.video_max) { setMsg({ type: "error", text: `영상은 ${mb(d.video_max)}까지 올릴 수 있어요.` }); return; }
    // 파일을 새로 올릴 때는 다 올라갈 때까지 비공개로 두고, 끝나면 공개로 바꾼다.
    const body = { ...form, sort_order: Number(form.sort_order) || 0, is_published: isUpload && file ? false : wantPublic };
    setBusy(true);
    try {
      let v = form.id ? await api.adminSaveVideo(form.id, body) : await api.adminCreateVideo(body);
      if (isUpload && file) {
        const ok = await uploadFile(v, file);
        if (!ok) { setForm({ ...form, ...v, youtube_url: form.youtube_url }); return; }
        if (wantPublic) v = await api.adminSaveVideo(v.id, { ...body, is_published: true });
      }
      setForm(null); setFile(null);
      setMsg({ type: "ok", text: v.is_published ? `'${v.title}' 영상을 공개했습니다.` : `'${v.title}' 영상을 저장했습니다(비공개).` });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
      load();
    }
  };

  const pick = (v) => { target.current = v; fileRef.current.value = ""; fileRef.current.click(); };

  /** 파일을 8MB 조각으로 차례로 올린다. 끝까지 올리면 true. */
  const uploadFile = async (v, file) => {
    const size = d.chunk_max;
    const total = Math.max(1, Math.ceil(file.size / size));
    // 같은 파일을 다시 고르면 받은 조각 다음부터 이어 올린다.
    const key = `${file.name}:${file.size}`;
    const start = v.upload_parts > 0 && !v.upload_done && resume.current[v.id] === key ? v.upload_parts : 0;
    try {
      for (let i = start; i < total; i += 1) {
        setUp({ id: v.id, pct: Math.round((i / total) * 100), name: file.name });
        let tries = 0;
        for (;;) {
          try {
            await uploadVideoChunk(v.id, i, total, file.name, file.slice(i * size, (i + 1) * size));
            break;
          } catch (e) {
            tries += 1;
            if (tries >= 3 || e.status === 400 || e.status === 413) throw e;
            await new Promise((r) => setTimeout(r, 1500 * tries));
          }
        }
      }
      delete resume.current[v.id];
      return true;
    } catch (e) {
      resume.current[v.id] = key;
      setMsg({ type: "error", text: `올리다 멈췄어요: ${e.message} 같은 파일을 다시 고르면 이어서 올립니다.` });
      return false;
    } finally {
      setUp(null);
    }
  };

  // 목록의 [파일 올리기/이어 올리기/파일 바꾸기]
  const upload = async (file) => {
    const v = target.current;
    if (!file || !v) return;
    if (file.size > d.video_max) { setMsg({ type: "error", text: `영상은 ${mb(d.video_max)}까지 올릴 수 있어요.` }); return; }
    setMsg(null); setBusy(true);
    if (await uploadFile(v, file)) {
      setMsg({ type: "ok", text: `${file.name} 올리기를 마쳤습니다.${v.is_published ? "" : " [고치기]에서 '공개'를 켜면 보입니다."}` });
    }
    setBusy(false);
    load();
  };

  const remove = async (v) => {
    if (!confirm(`'${v.title}' 영상을 지울까요? 올린 파일도 함께 지워집니다.`)) return;
    try { await api.adminDeleteVideo(v.id); load(); } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  if (!d) return msg ? <div className={`notice notice-${msg.type}`}>{msg.text}</div> : <p>불러오는 중…</p>;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  return (
    <div className="panel">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>영상</h3>
        {!form && <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => { setFile(null); setForm({ ...EMPTY }); }}>+ 영상 만들기</button>}
      </div>
      <p className="meta" style={{ fontSize: 13, lineHeight: 1.7 }}>
        무료 영상은 누구나(로그인 없이도), 유료 영상은 기록해 이용권 구매자만 봅니다. 이용권 구매자는 학교 좌석을 받은 학생,
        개인 이용권 학생, 이용권이 있는 학교의 선생님·학교 계정입니다(첫 달 무료 체험만 쓰는 학생은 제외).
        유료 영상은 시청 티켓으로만 재생되고 보는 사람 이름이 화면에 겹쳐 보입니다.
      </p>
      {msg && <div className={`notice notice-${msg.type}`} style={{ marginBottom: 12 }}>{msg.text}</div>}
      <input ref={fileRef} type="file" accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov,.m4v" hidden
        onChange={(e) => upload(e.target.files?.[0])} />

      {form && (
        <div className="notice" style={{ marginBottom: 14 }}>
          <div className="field"><label className="label">제목</label><input className="input" value={form.title} onChange={set("title")} maxLength={200} /></div>
          <div className="field"><label className="label">설명</label><textarea className="textarea" style={{ minHeight: 70 }} value={form.description} onChange={set("description")} maxLength={3000} /></div>
          <div className="row" style={{ gap: 16, flexWrap: "wrap" }}>
            <label className="field">구분
              <select className="select" value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value, source: e.target.value === "paid" ? "upload" : form.source })}>
                <option value="free">무료(누구나)</option><option value="paid">유료(이용권 구매자)</option>
              </select></label>
            <label className="field">영상 출처
              <select className="select" value={form.source} disabled={!!form.id} onChange={set("source")}>
                <option value="upload">파일 올리기</option>
                {form.tier === "free" && <option value="youtube">유튜브 링크</option>}
              </select></label>
            <label className="field">순서(작을수록 앞)
              <input className="input" type="number" style={{ width: 90 }} value={form.sort_order} onChange={set("sort_order")} /></label>
          </div>
          {form.source === "upload" && (
            <div className="field">
              <label className="label" htmlFor="vd-file">영상 파일 (mp4 권장 · {mb(d.video_max)}까지)</label>
              <input id="vd-file" type="file" disabled={busy}
                accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov,.m4v"
                onChange={(e) => setFile(e.target.files?.[0] || null)} />
              <div className="meta" style={{ fontSize: 12.5, marginTop: 4 }}>
                {file ? `고른 파일: ${file.name} (${mb(file.size)}) — [${form.id ? "저장" : "만들기"}]를 누르면 올라가요.`
                  : form.upload_done ? "올린 파일이 있어요. 바꾸려면 새 파일을 고르세요."
                    : form.upload_parts ? "올리다 멈춘 파일이 있어요. 같은 파일을 고르면 이어서 올라가요." : "아직 올린 파일이 없어요."}
              </div>
            </div>
          )}
          {form.source === "youtube" && (
            <div className="field"><label className="label">유튜브 주소</label>
              <input className="input" value={form.youtube_url} placeholder="https://youtu.be/…" onChange={set("youtube_url")} /></div>
          )}
          <label style={{ display: "block", margin: "6px 0 10px" }}>
            <input type="checkbox" checked={form.is_published} onChange={set("is_published")} /> 공개
            {form.source === "upload" && <span className="meta"> (파일 올리기가 끝나면 바로 공개돼요)</span>}
          </label>
          <div className="row" style={{ gap: 6 }}>
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={save}>
              {busy ? "올리는 중…" : file ? (form.id ? "저장하고 올리기" : "만들고 올리기") : (form.id ? "저장" : "만들기")}
            </button>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => { setForm(null); setFile(null); }}>닫기</button>
          </div>
          {up && busy && (
            <div className="vd-progress" role="progressbar" aria-valuenow={up.pct} aria-valuemin={0} aria-valuemax={100}
              aria-label="영상 올리는 중">
              <span style={{ width: `${up.pct}%` }} /> <em>{up.name} · {up.pct}% 올리는 중… 창을 닫지 마세요</em>
            </div>
          )}
        </div>
      )}

      {d.items.length === 0 ? <p className="meta">아직 영상이 없습니다.</p> : (
        <table className="table">
          <thead><tr><th>영상</th><th>구분</th><th>상태</th><th>조회</th><th /></tr></thead>
          <tbody>{d.items.map((v) => (
            <tr key={v.id}>
              <td><b>{v.title}</b><div className="meta" style={{ fontSize: 12 }}>
                {v.source === "youtube" ? `유튜브 ${v.youtube_id}` : v.upload_done ? `파일 ${mb(v.size_bytes)}` : v.upload_parts ? `올리다 멈춤(조각 ${v.upload_parts}개)` : "파일 없음"}
              </div>
                {up?.id === v.id && (
                  <div className="vd-progress" role="progressbar" aria-valuenow={up.pct} aria-valuemin={0} aria-valuemax={100}>
                    <span style={{ width: `${up.pct}%` }} /> <em>{up.pct}% 올리는 중…</em>
                  </div>
                )}
              </td>
              <td>{v.tier === "paid" ? "유료" : "무료"}</td>
              <td>{v.is_published ? (v.ready ? "공개" : "공개(파일 준비 전)") : "비공개"}</td>
              <td>{v.view_count}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                {v.source === "upload" && (
                  <button className="btn btn-sm" disabled={busy} onClick={() => pick(v)}>
                    {v.upload_done ? "파일 바꾸기" : v.upload_parts ? "이어 올리기" : "파일 올리기"}
                  </button>
                )}
                <button className="btn btn-sm btn-ghost" disabled={busy}
                  onClick={() => setFile(null) || setForm({ ...v, youtube_url: v.youtube_id ? `https://youtu.be/${v.youtube_id}` : "" })}>고치기</button>
                <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => remove(v)}>지우기</button>
              </td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}
