import { useEffect, useState } from "react";
import { api } from "../api";
import { when } from "../pages/Community";

/** 관리자 — 전국·지역 익명 게시판 관리(2026-11-23).
 *  신고가 3번 쌓이면 자동으로 숨겨진다. 운영자가 글을 열어(작성자 확인은 활동 기록에 남는다)
 *  지우거나 '문제없음'으로 되살린다. 이용 범위(누구나 / 정한 날부터 이용권 학생만)도 여기서 정한다. */
const STATUS = [["all", "올라간 글"], ["reported", "확인할 신고"], ["deleted", "지운 글"]];
const TAG = { hidden: ["badge-danger", "숨김"], reported: ["badge-new", "신고"], deleted: ["", "지움"] };

function StatusTag({ status }) {
  if (!TAG[status]) return null;
  const [cls, label] = TAG[status];
  return <span className={`badge ${cls}`}>{label}</span>;
}

function plusYear(iso) {
  const d = new Date(`${iso}T00:00:00`);
  d.setFullYear(d.getFullYear() + 1);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

// 공개 스위치: 켜기 전엔 학생 메뉴에 게시판이 없고 아무도 못 쓴다. 미리 볼 학생 메일만 예외.
function Launch({ rules, onSaved, setMsg }) {
  const [emails, setEmails] = useState((rules.preview_emails || []).join(", "));
  const [busy, setBusy] = useState(false);
  const save = async (body, done) => {
    setBusy(true);
    try {
      const r = await api.adminCommunitySettings({ enabled: rules.enabled, paid_from: rules.paid_from || "", ...body });
      setEmails((r.preview_emails || []).join(", "));
      onSaved(r);
      setMsg({ type: "ok", text: done });
    } catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(false); }
  };
  return (
    <div className="cm-admin-box" style={{ marginBottom: 10, borderColor: rules.visible ? undefined : "var(--color-accent)" }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <b>학생에게 공개</b>{" "}
          {rules.visible ? <span className="badge">공개 중</span> : <span className="badge badge-new">공개 전</span>}
          <p className="meta" style={{ margin: "4px 0 0", fontSize: 13 }}>
            {rules.visible ? "학생 메뉴에 '소통게시판'이 보이고 누구나 씁니다(아래 이용 범위에 따라)."
              : "학생 메뉴에 '소통게시판'이 없고 아무도 쓸 수 없습니다. 아래 미리 볼 학생만 써 볼 수 있습니다."}
          </p>
        </div>
        {rules.visible ? (
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => {
            if (window.confirm("게시판을 다시 숨길까요? 학생 메뉴에서 사라지고 아무도 쓸 수 없습니다.")) save({ visible: false }, "게시판을 숨겼습니다.");
          }}>다시 숨기기</button>
        ) : (
          <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => {
            if (window.confirm("게시판을 학생에게 공개할까요? 바로 모든 학생 메뉴에 '소통게시판'이 생깁니다.")) save({ visible: true }, "게시판을 학생에게 공개했습니다.");
          }}>학생에게 공개하기</button>
        )}
      </div>
      {!rules.visible ? (
        <div className="row" style={{ gap: 8, marginTop: 10 }}>
          <input className="input" style={{ flex: "1 1 320px" }} value={emails} onChange={(e) => setEmails(e.target.value)}
            placeholder="공개 전에 써 볼 학생 메일(쉼표로 나눔, 예: a@school.kr, b@gmail.com)" aria-label="미리 볼 학생 메일" />
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy}
            onClick={() => save({ preview_emails: emails }, "미리 볼 학생을 저장했습니다.")}>미리 볼 학생 저장</button>
        </div>
      ) : null}
    </div>
  );
}

function Rules({ rules, onSaved, setMsg }) {
  const [enabled, setEnabled] = useState(rules.enabled);
  const [paidFrom, setPaidFrom] = useState(rules.paid_from || "");
  const [busy, setBusy] = useState(false);
  const today = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
  const save = async (next) => {
    setBusy(true);
    try {
      const r = await api.adminCommunitySettings(next);
      setEnabled(r.enabled); setPaidFrom(r.paid_from || "");
      onSaved(r);
      setMsg({ type: "ok", text: "이용 범위를 저장했습니다." });
    } catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(false); }
  };
  const now = !rules.visible ? "공개하면 아래 설정대로 씁니다. 지금은 공개 전이라 아무도 쓸 수 없습니다."
    : !rules.enabled ? "게시판을 닫았습니다(학생에게 '잠시 닫았어요' 안내)."
    : rules.paid_only_now ? `지금은 이용권이 있는 학생(무료 체험 중 포함)만 씁니다(${rules.paid_from}부터).`
      : rules.paid_from ? `지금은 누구나 씁니다. ${rules.paid_from}부터 이용권 학생만 씁니다.`
        : "지금은 기록해 학생 누구나 씁니다(무료 학생 포함).";
  return (
    <div className="cm-admin-box">
      <b>이용 범위</b>
      <p className="meta" style={{ margin: "4px 0 10px", fontSize: 13 }}>{now}</p>
      <div className="row" style={{ gap: 12 }}>
        <label className="row cm-radio">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />게시판 열기
        </label>
        <label className="row cm-radio">
          유료만 시작하는 날
          <input className="input" type="date" value={paidFrom} onChange={(e) => setPaidFrom(e.target.value)} style={{ width: 160 }} />
        </label>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPaidFrom(plusYear(today))}>오늘부터 1년 뒤</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPaidFrom("")}>날짜 지우기(계속 누구나)</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy}
          onClick={() => save({ enabled, paid_from: paidFrom })}>저장</button>
      </div>
      <p className="meta" style={{ margin: "8px 0 0", fontSize: 12.5 }}>
        날짜를 정하면 학생 게시판 화면에 'O월 O일부터는 이용권이 있는 학생만' 안내가 미리 뜹니다.
      </p>
    </div>
  );
}

function PostSheet({ id, onClose, onChanged, setMsg }) {
  const [p, setP] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.adminCommunityPost(id).then(setP).catch((e) => setMsg({ type: "error", text: e.message })); }, [id, setMsg]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const act = async (fn, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(true);
    try { setP(await fn()); onChanged(); } catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(false); }
  };
  const who = (a) => `${a.name}${a.school ? ` · ${a.school}` : ""}${a.email ? ` · ${a.email}` : ""}`;
  return (
    <div className="saved-backdrop" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cm-sheet cm-sheet-wide" role="dialog" aria-modal="true" aria-label="게시판 글">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="meta" style={{ fontSize: 13 }}>{p ? p.board : "불러오는 중…"}</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={onClose}>닫기</button>
        </div>
        {p ? (
          <>
            <div className="row" style={{ gap: 6, marginTop: 6 }}><StatusTag status={p.status} /><h3 style={{ margin: 0 }}>{p.title}</h3></div>
            <p className="meta" style={{ fontSize: 13, margin: "6px 0" }}>
              작성자 {who(p.author)} · {when(p.created_at)} · 공감 {p.like_count}
              {p.deleted_by ? ` · ${p.deleted_by}가 지움` : ""}
            </p>
            {p.reasons.length ? <p className="meta" style={{ fontSize: 13, margin: "0 0 6px", color: "var(--color-danger)" }}>신고 {p.reasons.length}번: {p.reasons.join(", ")}</p> : null}
            <div className="cm-view-body" style={{ fontSize: 14.5 }}>{p.body}</div>
            <div className="row" style={{ marginTop: 12 }}>
              {p.status !== "deleted" ? (
                <button type="button" className="btn btn-sm btn-danger" disabled={busy}
                  onClick={() => act(() => api.adminCommunityDeletePost(p.id), "이 글을 지울까요? 학생에게 더 이상 보이지 않습니다.")}>글 지우기</button>
              ) : null}
              {/* 작성자가 직접 지운 글은 되살리지 않는다(2026-11-26) */}
              {p.status !== "ok" && p.deleted_by !== "작성자" ? (
                <button type="button" className="btn btn-sm btn-ghost" disabled={busy}
                  onClick={() => act(() => api.adminCommunityRestorePost(p.id))}>문제없음(되살리기)</button>
              ) : null}
            </div>
            <h3 style={{ margin: "18px 0 6px" }}>댓글 {p.comments.length}</h3>
            {p.comments.length === 0 ? <p className="meta">댓글이 없습니다.</p> : (
              <div className="cm-comments">
                {p.comments.map((c) => (
                  <div className="cm-comment" key={c.id} style={c.parent_id ? { paddingLeft: 22 } : undefined}>
                    <div className="row" style={{ gap: 6 }}>
                      {c.parent_id ? <span className="meta" aria-label="답글">↳</span> : null}<b>{c.who}</b><StatusTag status={c.status} />
                      <span className="meta" style={{ fontSize: 12.5 }}>{who(c.author)} · {when(c.created_at)}</span>
                    </div>
                    <div className="cm-comment-body">{c.body}</div>
                    {c.reasons.length ? <div className="meta" style={{ fontSize: 12.5, color: "var(--color-danger)" }}>신고: {c.reasons.join(", ")}</div> : null}
                    <div className="row" style={{ gap: 4, marginTop: 4 }}>
                      {c.status !== "deleted" ? (
                        <button type="button" className="btn btn-sm btn-ghost" disabled={busy}
                          onClick={() => act(() => api.adminCommunityDeleteComment(c.id), "이 댓글을 지울까요?")}>지우기</button>
                      ) : null}
                      {c.status !== "ok" && c.deleted_by !== "작성자" ? (
                        <button type="button" className="btn btn-sm btn-ghost" disabled={busy}
                          onClick={() => act(() => api.adminCommunityRestoreComment(c.id))}>문제없음</button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}

export default function AdminCommunity({ onPending }) {
  const [info, setInfo] = useState(null);
  const [f, setF] = useState({ scope: "", region: "", category: "", status: "reported", q: "" });
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(0);
  const [msg, setMsg] = useState(null);

  const loadInfo = () => api.adminCommunityBoards().then((r) => { setInfo(r); onPending?.(r.pending); })
    .catch((e) => setMsg({ type: "error", text: e.message }));
  const load = () => api.adminCommunityPosts({ ...f, page }).then((r) => { setD(r); onPending?.(r.pending); })
    .catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { loadInfo(); }, []);
  useEffect(() => { load(); }, [f, page]);

  const set = (k, v) => { setPage(1); setF({ ...f, [k]: v, ...(k === "region" && v ? { scope: "" } : {}) }); };

  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>전국·지역 게시판</h3>
      <p className="meta" style={{ marginTop: 0, lineHeight: 1.7 }}>
        학생끼리 익명으로 쓰는 게시판입니다. 신고가 {info?.report_hide ?? 3}번 쌓이면 자동으로 숨겨집니다.
        글을 열면 작성자(이름·학교·메일)가 보이며, 연 기록은 활동 기록에 남습니다.
      </p>
      {msg && <div className={`notice notice-${msg.type}`} style={{ margin: "10px 0" }}>{msg.text}</div>}
      {info ? <Launch rules={info.rules} setMsg={setMsg} onSaved={(r) => setInfo({ ...info, rules: r })} /> : null}
      {info ? <Rules key={`${info.rules.enabled}-${info.rules.paid_from}`} rules={info.rules} setMsg={setMsg} onSaved={(r) => setInfo({ ...info, rules: r })} /> : null}

      <div className="row" style={{ gap: 6, margin: "14px 0 8px" }}>
        {STATUS.map(([k, label]) => (
          <button key={k} type="button" className={`btn btn-sm ${f.status === k ? "" : "btn-ghost"}`} onClick={() => set("status", k)}>
            {label}{k === "reported" && d ? ` ${d.pending}` : ""}
          </button>
        ))}
      </div>
      <div className="row" style={{ gap: 8, marginBottom: 12 }}>
        <select className="input" style={{ width: "auto" }} value={f.scope} aria-label="게시판 범위" onChange={(e) => set("scope", e.target.value)}>
          <option value="">전국·지역 모두</option>
          <option value="nation">전국{info ? ` (${info.nation_posts})` : ""}</option>
          <option value="region">지역 전체</option>
        </select>
        <select className="input" style={{ width: "auto" }} value={f.region} aria-label="시·도" onChange={(e) => set("region", e.target.value)}>
          <option value="">시·도 전체</option>
          {(info?.regions || []).map((r) => <option key={r.region} value={r.region}>{r.region} ({r.posts})</option>)}
        </select>
        <select className="input" style={{ width: "auto" }} value={f.category} aria-label="게시판 종류" onChange={(e) => set("category", e.target.value)}>
          <option value="">게시판 종류 모두</option>
          {(info?.categories || []).map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
        </select>
        <form className="row" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
          <input className="input" type="search" placeholder="제목·내용 검색" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 180 }} />
        </form>
      </div>

      {!d ? <p className="meta">불러오는 중…</p> : d.items.length === 0 ? (
        <p className="meta">{f.status === "reported" ? "확인할 신고가 없습니다." : "글이 없습니다."}</p>
      ) : (
        <div className="cm-posts">
          {d.items.map((p) => (
            <button type="button" key={p.id} className="cm-post" onClick={() => setOpen(p.id)}>
              <div className="row" style={{ gap: 6 }}>
                <StatusTag status={p.status} />
                {p.reported_comments ? <span className="badge badge-new">신고 댓글 {p.reported_comments}</span> : null}
                <b className="cm-post-title">{p.title}</b>
              </div>
              <span className="cm-post-preview">{p.preview}</span>
              <span className="cm-post-meta">
                <span>{p.board}</span>{/* 목록엔 작성자가 없다 — 글을 열 때만 보이고 열람 기록이 남는다(2026-11-26) */}<span>익명 · 열면 작성자 확인</span><span>{when(p.created_at)}</span>
                <span>공감 {p.like_count}</span><span>댓글 {p.comment_count}</span>
                {p.report_count ? <span style={{ color: "var(--color-danger)" }}>신고 {p.report_count}</span> : null}
              </span>
            </button>
          ))}
        </div>
      )}
      {d && d.pages > 1 ? (
        <div className="row" style={{ justifyContent: "center", marginTop: 12 }}>
          <button type="button" className="btn btn-sm btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>이전</button>
          <span className="meta">{page} / {d.pages}</span>
          <button type="button" className="btn btn-sm btn-ghost" disabled={page >= d.pages} onClick={() => setPage(page + 1)}>다음</button>
        </div>
      ) : null}
      {open ? <PostSheet id={open} setMsg={setMsg} onClose={() => setOpen(0)} onChanged={() => { load(); loadInfo(); }} /> : null}
    </div>
  );
}
