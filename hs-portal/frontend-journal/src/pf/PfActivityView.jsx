// 포트폴리오 상세(내 화면). 사진 갤러리·근거 기록·변경 이력·복제·삭제·공유를 한곳에서.
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ReviewList } from "./AiAssistant";
import { Confirm, ErrorBox, Gallery, Loading, PfNav, VisBadge } from "./components";
import { fmtPeriod, fmtSize, pf } from "./pfApi";

const REASON = { create: "처음 저장", update: "수정", restore: "복원", ai_apply: "AI 제안 반영", duplicate: "복제" };

export default function PfActivityView() {
  const { id } = useParams();
  const nav = useNavigate();
  const [a, setA] = useState(null);
  const [err, setErr] = useState("");
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [hist, setHist] = useState(null);
  const [review, setReview] = useState(null);
  const [share, setShare] = useState(null);

  const load = useCallback(() => {
    setErr("");
    pf.get(id).then(setA).catch((e) => setErr(e.message));
  }, [id]);
  useEffect(load, [load]);

  if (err) return <div className="wrap page"><PfNav /><ErrorBox error={err} onRetry={load} /></div>;
  if (!a) return <Loading />;

  const run = async (fn) => {
    setBusy(true);
    try { await fn(); } catch (e) { setErr(e.message); } finally { setBusy(false); setConfirm(null); }
  };

  const makeLink = () => run(async () => {
    if (a.visibility === "private") {
      await pf.update(a.id, { visibility: "link" });
    }
    const r = await pf.createLink({ scope: "activity", activity_id: a.id, expires_in_days: 30 });
    setShare(r); load();
  });

  const sections = [["description", "상세 설명"], ["role", "담당 역할"], ["process", "활동 과정"],
    ["outcome", "활동 결과"], ["achievements", "성과"]].filter(([k]) => a[k]);

  return (
    <div className="wrap page pfh">
      <PfNav />
      {a.admin_hidden && <div className="notice notice-error">관리자가 이 활동의 공개를 제한했어요: {a.hidden_reason}</div>}
      <div className="row" style={{ gap: 6, marginBottom: 8 }}>
        <span className="badge">{a.category_label}</span><VisBadge v={a.visibility} />
        {a.status === "draft" && <span className="badge badge-new">작성 중</span>}
        {a.is_featured && <span className="badge">대표 활동</span>}
        {a.ai_used && <span className="meta">AI 도움 사용</span>}
      </div>
      <h1 style={{ margin: "0 0 4px" }}>{a.title}</h1>
      <p className="meta">{fmtPeriod(a)}{a.grade ? ` · ${a.grade}학년` : ""}{a.semester ? ` ${a.semester}학기` : ""}</p>
      {a.summary && <p className="pfh-lead">{a.summary}</p>}

      <div className="pfh-actions" style={{ margin: "12px 0 20px" }}>
        <Link to={`/pf/${a.id}/edit`} className="btn btn-primary">수정</Link>
        <button type="button" className="btn" disabled={busy} onClick={makeLink}>공유 링크 만들기</button>
        <button type="button" className="btn" onClick={() => pf.quickReview(a.id).then(setReview).catch((e) => setErr(e.message))}>점검</button>
        <button type="button" className="btn" onClick={() => pf.history(a.id).then(setHist)}>변경 이력</button>
        <button type="button" className="btn" disabled={busy}
          onClick={() => run(async () => { const c = await pf.duplicate(a.id); nav(`/pf/${c.id}/edit`); })}>복제</button>
        <button type="button" className="btn btn-danger" onClick={() => setConfirm("delete")}>삭제</button>
      </div>

      {share && (
        <div className="notice notice-ok">
          공유 링크를 만들었어요 (30일 뒤 만료). 이 주소는 지금 한 번만 보여요.
          <div className="row" style={{ marginTop: 8 }}>
            <input className="input" style={{ flex: 1 }} readOnly value={share.url} onFocus={(e) => e.target.select()} />
            <button type="button" className="btn btn-sm" onClick={() => navigator.clipboard?.writeText(share.url)}>복사</button>
          </div>
        </div>
      )}

      {review && (
        <div className="panel" style={{ marginBottom: 16 }}>
          <div className="row"><b>점검 결과</b><div className="spacer" />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setReview(null)}>닫기</button></div>
          <ReviewList r={review} />
        </div>
      )}

      {a.images.length > 0 && (
        <section className="pfh-pub-section"><h2>사진 {a.images.length}장</h2><Gallery images={a.images} /></section>
      )}

      <div className="pfh-dl">
        {sections.map(([k, l]) => <div key={k}><h3>{l}</h3><p>{a[k]}</p></div>)}
        {a.skills.length > 0 && <div><h3>사용 기술 및 역량</h3>
          <div className="pfh-chips">{a.skills.map((s) => <span key={s} className="pfh-chip">{s}</span>)}</div></div>}
        {a.tags.length > 0 && <div><h3>태그</h3>
          <div className="pfh-chips">{a.tags.map((s) => <span key={s} className="pfh-chip">#{s}</span>)}</div></div>}
        {a.links.length > 0 && <div><h3>참고 링크</h3><ul>{a.links.map((l) => (
          <li key={l.url}><a href={l.url} target="_blank" rel="noopener noreferrer nofollow">{l.label}</a></li>))}</ul></div>}
        {a.files.length > 0 && <div><h3>첨부 파일</h3><ul className="pfh-file-list">{a.files.map((f) => (
          <li key={f.id}><span className="pfh-file-ico">📎</span><span className="pfh-ellipsis" style={{ flex: 1 }}>{f.name}</span>
            <span className="meta">{fmtSize(f.size)}{f.is_public ? " · 공개" : " · 비공개"}</span>
            <DownloadBtn f={f} /></li>))}</ul></div>}
        {a.references.length > 0 && <div><h3>근거가 되는 내 기록</h3><ul className="pfh-journals">{a.references.map((r) => (
          <li key={r.id}>{r.exists ? <><span className="meta">{r.entry_date}</span> <b>{r.title || "일지"}</b>
            <span className="meta" style={{ flexBasis: "100%" }}>{r.excerpt}</span></> : <span className="meta">삭제된 기록</span>}</li>))}
        </ul></div>}
        {a.share_links.filter((l) => !l.revoked).length > 0 && <div><h3>이 활동의 공유 링크</h3>
          <ul className="pfh-journals">{a.share_links.filter((l) => !l.revoked).map((l) => (
            <li key={l.id}><span>…{l.hint}</span><span className="meta">{l.expires_at ? `${String(l.expires_at).slice(0, 10)} 만료` : "만료 없음"}</span>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => pf.revokeLink(l.id).then(load)}>중지</button></li>))}
          </ul></div>}
      </div>

      {hist && (
        <div className="veil" role="dialog" aria-modal="true" onClick={(e) => e.target === e.currentTarget && setHist(null)}>
          <div className="modal pfh-modal-wide">
            <h3 style={{ marginTop: 0 }}>변경 이력</h3>
            <p className="pfh-hint">저장할 때마다 이전 내용이 남아요. 복원해도 지금 내용이 이력에 다시 남으니 안심하세요.</p>
            {hist.length === 0 ? <p className="meta">아직 이력이 없어요.</p> : (
              <ul className="pfh-journals">{hist.map((h) => (
                <li key={h.id}><span className="meta">{new Date(h.created_at + "Z").toLocaleString("ko-KR")}</span>
                  <span>{REASON[h.reason] || h.reason}</span> <b className="pfh-ellipsis" style={{ maxWidth: 220 }}>{h.snapshot.title}</b>
                  <button type="button" className="btn btn-sm" disabled={busy}
                    onClick={() => run(async () => { await pf.restore(a.id, h.id); setHist(null); load(); })}>이 내용으로 복원</button></li>))}
              </ul>
            )}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn" onClick={() => setHist(null)}>닫기</button></div>
          </div>
        </div>
      )}

      {confirm === "delete" && (
        <Confirm danger title="이 포트폴리오를 삭제할까요?" confirmLabel="삭제" busy={busy}
          message={`'${a.title}'와 사진 ${a.images.length}장, 파일 ${a.files.length}개, 공유 링크가 모두 삭제되고 되돌릴 수 없어요. 연결된 일지 원본은 지워지지 않아요.`}
          onCancel={() => setConfirm(null)}
          onConfirm={() => run(async () => { await pf.remove(a.id); nav("/pf/list"); })} />
      )}
    </div>
  );
}

function DownloadBtn({ f }) {
  const [busy, setBusy] = useState(false);
  return (
    <button type="button" className="btn btn-sm" disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        const { getToken } = await import("../api");
        const r = await fetch(`${f.url}&download=1`, { headers: { Authorization: `Bearer ${getToken()}` } });
        if (!r.ok) throw new Error();
        const u = URL.createObjectURL(await r.blob());
        const el = document.createElement("a"); el.href = u; el.download = f.name; document.body.appendChild(el); el.click(); el.remove();
        setTimeout(() => URL.revokeObjectURL(u), 2000);
      } catch { alert("내려받지 못했어요."); } finally { setBusy(false); }
    }}>받기</button>
  );
}
