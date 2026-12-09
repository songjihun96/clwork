// 관리자: 포트폴리오 현황·목록·신고·설정·조치 기록.
// 학생 이름은 서버에서 가린 채로 오고, 비공개 활동 본문은 서버가 내려주지 않는다. 열람·조치는 모두 기록된다.
import { useEffect, useState } from "react";
import { authedBlobUrl, pf, VIS_LABEL } from "../pf/pfApi";

const SUB = [["stats", "현황"], ["list", "포트폴리오"], ["reports", "신고"], ["settings", "설정"], ["logs", "조치 기록"]];
const REASON = { privacy: "개인정보 노출", inappropriate: "부적절", copyright: "저작권", false: "허위", other: "기타" };
const SETTING_LABEL = {
  "pf.image_max_mb": "사진 1장 최대 (MB)", "pf.file_max_mb": "파일 1개 최대 (MB)",
  "pf.max_media_per_activity": "활동당 사진·파일 수", "pf.user_quota_mb": "학생 1명 저장 용량 (MB)",
  "pf.ai_daily_limit": "AI 글 도움 하루 횟수", "pf.ai_photo_daily_limit": "AI 사진 설명 하루 횟수",
  "pf.pdf_daily_limit": "PDF 하루 횟수", "pf.uploads_enabled": "업로드 허용 (1=허용, 0=중지)",
};

export default function PortfolioAdmin() {
  const [sub, setSub] = useState("stats");
  return (
    <div>
      <div className="row" style={{ gap: 6, marginBottom: 12, flexWrap: "wrap" }}>
        {SUB.map(([k, l]) => <button key={k} type="button" className={`btn btn-sm ${sub === k ? "" : "btn-ghost"}`} onClick={() => setSub(k)}>{l}</button>)}
      </div>
      {sub === "stats" && <Stats />}
      {sub === "list" && <List />}
      {sub === "reports" && <Reports />}
      {sub === "settings" && <Settings />}
      {sub === "logs" && <Logs />}
    </div>
  );
}

function useLoad(fn, deps = []) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const reload = () => { setErr(""); fn().then(setData).catch((e) => setErr(e.message)); };
  useEffect(reload, deps);
  return [data, err, reload];
}

function Stats() {
  const [s, err] = useLoad(() => pf.admin.stats());
  if (err) return <div className="notice notice-error">{err}</div>;
  if (!s) return <p>불러오는 중…</p>;
  const box = (label, v) => <div className="panel" style={{ padding: 12 }}><div className="meta">{label}</div><b style={{ fontSize: 22 }}>{v}</b></div>;
  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 8 }}>
        {box("전체 포트폴리오", s.activities.total)}{box("작성 학생", s.activities.authors)}
        {box("전체 공개", s.activities.public)}{box("링크 공유", s.activities.link)}
        {box("공개 제한", s.activities.hidden)}{box("공개 페이지", s.profiles.public)}
        {box("사용 중 공유 링크", s.share_links.active)}{box("링크 열람", s.share_links.views)}
        {box("사진", s.storage.images)}{box("파일", s.storage.files)}{box("저장 용량", `${s.storage.total_mb}MB`)}
        {box("AI 사용 (30일)", s.ai_30d.total)}{box("PDF (30일)", s.pdf.last_30d)}{box("PDF 실패 (30일)", s.pdf.failed_30d)}
        {box("평균 PDF 쪽수", s.pdf.avg_pages)}{box("처리할 신고", s.reports_open)}
      </div>
      {Object.keys(s.ai_30d.by_kind).length > 0 && (
        <p className="meta" style={{ marginTop: 12 }}>AI 기능별: {Object.entries(s.ai_30d.by_kind).map(([k, v]) => `${k} ${v}`).join(" · ")}
          {" "}/ 상태별: {Object.entries(s.ai_30d.by_status).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>)}
      {s.storage.top_users.length > 0 && (<>
        <h4>저장 용량 많이 쓰는 학생</h4>
        <table className="table"><thead><tr><th>학생</th><th>학교</th><th>용량</th><th>개수</th></tr></thead>
          <tbody>{s.storage.top_users.map((u) => <tr key={u.owner_id}><td>{u.name}</td><td>{u.school}</td><td>{u.mb}MB</td><td>{u.count}</td></tr>)}</tbody></table>
      </>)}
    </div>
  );
}

function List() {
  const [f, setF] = useState({ q: "", school: "", visibility: "", hidden: "", page: 1 });
  const [data, err, reload] = useLoad(() => pf.admin.activities(f), [f.page, f.visibility, f.hidden]);
  const [open, setOpen] = useState(null);
  return (
    <div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
        <input className="input" style={{ flex: "2 1 160px" }} placeholder="제목·학생 이름" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })}
          onKeyDown={(e) => e.key === "Enter" && reload()} />
        <input className="input" style={{ flex: "1 1 120px" }} placeholder="학교" value={f.school} onChange={(e) => setF({ ...f, school: e.target.value })}
          onKeyDown={(e) => e.key === "Enter" && reload()} />
        <select className="select" value={f.visibility} onChange={(e) => setF({ ...f, visibility: e.target.value, page: 1 })}>
          <option value="">모든 공개 범위</option>{Object.entries(VIS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select className="select" value={f.hidden} onChange={(e) => setF({ ...f, hidden: e.target.value, page: 1 })}>
          <option value="">제한 여부 전체</option><option value="1">공개 제한됨</option><option value="0">정상</option></select>
        <button type="button" className="btn btn-sm" onClick={reload}>검색</button>
      </div>
      {err && <div className="notice notice-error">{err}</div>}
      {data && (<>
        <div style={{ overflowX: "auto" }}><table className="table">
          <thead><tr><th>#</th><th>제목</th><th>학생</th><th>공개</th><th>사진</th><th>상태</th><th /></tr></thead>
          <tbody>{data.items.map((a) => (
            <tr key={a.id}><td>{a.id}</td><td>{a.title}</td><td>{a.owner.name} <span className="meta">{a.owner.school}</span></td>
              <td>{VIS_LABEL[a.visibility]}</td><td>{a.media_count}</td>
              <td>{a.admin_hidden ? <span className="badge badge-danger">제한</span> : a.status === "draft" ? "작성 중" : "완성"}</td>
              <td><button type="button" className="btn btn-sm" onClick={() => setOpen(a.id)}>확인</button></td></tr>))}
            {data.items.length === 0 && <tr><td colSpan={7} className="meta">없음</td></tr>}</tbody></table></div>
        <div className="row" style={{ justifyContent: "center", marginTop: 8 }}>
          <button type="button" className="btn btn-sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>이전</button>
          <span className="meta">{data.page} / {data.pages} (총 {data.total})</span>
          <button type="button" className="btn btn-sm" disabled={f.page >= data.pages} onClick={() => setF({ ...f, page: f.page + 1 })}>다음</button>
        </div></>)}
      {open && <Detail id={open} onClose={() => { setOpen(null); reload(); }} />}
    </div>
  );
}

function AdminThumb({ url }) {
  const [src, setSrc] = useState("");
  useEffect(() => { authedBlobUrl(url).then(setSrc).catch(() => {}); }, [url]);
  return src ? <img src={src} alt="" style={{ width: 96, height: 96, objectFit: "cover", borderRadius: 6 }} /> : <div style={{ width: 96, height: 96, background: "var(--raised)" }} />;
}

function Detail({ id, onClose }) {
  const [a, err, reload] = useLoad(() => pf.admin.activity(id), [id]);
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState("");
  const act = async (fn) => { setMsg(""); try { await fn(); reload(); setMsg("처리했습니다."); } catch (e) { setMsg(e.message); } };
  return (
    <div className="veil" role="dialog" aria-modal="true" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" style={{ width: "min(720px, calc(100vw - 24px))", maxHeight: "90vh", overflowY: "auto" }}>
        {err && <div className="notice notice-error">{err}</div>}
        {!a ? <p>불러오는 중…</p> : (<>
          <h3 style={{ marginTop: 0 }}>{a.title}</h3>
          <p className="meta">{a.category_label} · {VIS_LABEL[a.visibility]} · 이 열람은 기록됩니다.</p>
          {a.notice && <div className="notice">{a.notice}</div>}
          {a.summary && <p>{a.summary}</p>}
          {a.description && <p style={{ whiteSpace: "pre-wrap" }}>{a.description}</p>}
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            {a.images_admin.map((m) => (
              <div key={m.id} style={{ textAlign: "center" }}><AdminThumb url={m.thumbnail_url} />
                <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => act(() => pf.admin.hideMedia(m.id, { hidden: !m.admin_hidden, reason }))}>
                  {m.admin_hidden ? "숨김 해제" : "사진 숨김"}</button></div></div>))}
          </div>
          <label className="field" style={{ marginTop: 12 }}><span className="label">사유 (학생에게 보입니다)</span>
            <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="예) 다른 학생 얼굴이 보이는 사진" /></label>
          {msg && <p className="meta">{msg}</p>}
          <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
            <button type="button" className="btn" onClick={onClose}>닫기</button>
            {a.admin_hidden
              ? <button type="button" className="btn" onClick={() => act(() => pf.admin.restrict(id, { hidden: false }))}>공개 제한 해제</button>
              : <button type="button" className="btn btn-danger" disabled={!reason.trim()} onClick={() => act(() => pf.admin.restrict(id, { hidden: true, reason }))}>공개 제한</button>}
          </div>
        </>)}
      </div>
    </div>
  );
}

function Reports() {
  const [status, setStatus] = useState("open");
  const [rows, err, reload] = useLoad(() => pf.admin.reports(status), [status]);
  const [open, setOpen] = useState(null);
  const handle = async (r, st) => {
    const note = window.prompt("처리 메모 (선택)") ?? null;
    if (note === null) return;
    await pf.admin.handleReport(r.id, { status: st, note }).catch((e) => alert(e.message));
    reload();
  };
  return (
    <div>
      <select className="select" value={status} onChange={(e) => setStatus(e.target.value)} style={{ marginBottom: 8 }}>
        <option value="open">처리 대기</option><option value="resolved">조치함</option><option value="dismissed">기각</option><option value="">전체</option></select>
      {err && <div className="notice notice-error">{err}</div>}
      {rows && (rows.length === 0 ? <p className="meta">신고가 없습니다.</p> : (
        <div style={{ overflowX: "auto" }}><table className="table">
          <thead><tr><th>일시</th><th>대상</th><th>사유</th><th>내용</th><th>상태</th><th /></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}><td>{String(r.created_at).slice(0, 16).replace("T", " ")}</td>
              <td>{r.target_type} #{r.target_id}</td><td>{REASON[r.reason] || r.reason}</td><td>{r.detail}</td>
              <td>{r.status}{r.handled_note ? ` — ${r.handled_note}` : ""}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                {r.target_type === "activity" && <button type="button" className="btn btn-sm" onClick={() => setOpen(r.target_id)}>확인</button>}
                {r.target_type === "profile" && r.owner_id && <button type="button" className="btn btn-sm" onClick={() => {
                  const reason = window.prompt("공개 페이지 제한 사유 (학생에게 보입니다)");
                  if (reason) pf.admin.restrictProfile(r.owner_id, { hidden: true, reason }).then(reload).catch((e) => alert(e.message));
                }}>페이지 제한</button>}
                {r.status === "open" && <><button type="button" className="btn btn-sm" onClick={() => handle(r, "resolved")}>조치함</button>
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => handle(r, "dismissed")}>기각</button></>}
              </td></tr>))}</tbody></table></div>))}
      {open && <Detail id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Settings() {
  const [d, err] = useLoad(() => pf.admin.settings());
  const [vals, setVals] = useState(null);
  const [cats, setCats] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (d) { setVals(d.settings); setCats(d.categories); } }, [d]);
  if (err) return <div className="notice notice-error">{err}</div>;
  if (!vals) return <p>불러오는 중…</p>;
  const save = async () => {
    setMsg("");
    try {
      const r = await pf.admin.saveSettings({ settings: vals, categories: cats });
      setVals(r.settings); setCats(r.categories); setMsg("저장했습니다.");
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 8 }}>
        {Object.keys(SETTING_LABEL).map((k) => (
          <label key={k} className="field"><span className="label">{SETTING_LABEL[k]}</span>
            <input className="input" type="number" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></label>))}
      </div>
      <h4>카테고리 (이름 바꾸기·숨기기)</h4>
      {cats.map((c, i) => (
        <div key={c.key} className="row" style={{ gap: 8, marginBottom: 4 }}>
          <input className="input" style={{ maxWidth: 200 }} value={c.label} maxLength={20}
            onChange={(e) => setCats(cats.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
          <label className="meta"><input type="checkbox" checked={c.enabled}
            onChange={(e) => setCats(cats.map((x, j) => (j === i ? { ...x, enabled: e.target.checked } : x)))} /> 사용</label>
          <span className="meta">{c.key}</span>
        </div>))}
      <p className="meta">숨긴 카테고리는 새 활동에서 고를 수 없을 뿐, 이미 쓴 활동은 그대로 남습니다.</p>
      <button type="button" className="btn btn-primary" onClick={save}>저장</button> {msg && <span className="meta">{msg}</span>}
    </div>
  );
}

function Logs() {
  const [rows, err] = useLoad(() => pf.admin.logs());
  if (err) return <div className="notice notice-error">{err}</div>;
  if (!rows) return <p>불러오는 중…</p>;
  return rows.length === 0 ? <p className="meta">기록이 없습니다.</p> : (
    <div style={{ overflowX: "auto" }}><table className="table">
      <thead><tr><th>일시</th><th>관리자</th><th>조치</th><th>대상</th><th>내용</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.id}><td>{String(r.created_at).slice(0, 16).replace("T", " ")}</td><td>{r.actor}</td>
          <td>{r.action.replace("pf.admin.", "")}</td><td>{r.target_type} #{r.target_id}</td><td>{r.detail}</td></tr>))}</tbody></table></div>
  );
}
