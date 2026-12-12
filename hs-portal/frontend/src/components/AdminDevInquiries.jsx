import { useEffect, useState } from "react";
import { api } from "../api";

/** 관리자 — 학교 계정이 보낸 '개발자에게 보내기'(2026-11-21, 기록해와 같은 화면).
 *  답변하면 보낸 사람의 '답장 받을 메일'로 가고, 그 사람의 건의·문의 화면에도 보인다. */
const FILTERS = [["", "전체"], ["new", "접수"], ["answered", "답변 완료"], ["closed", "처리 완료"]];
const MAIL = { sent: "메일 보냄", failed: "메일 실패", skipped: "메일 안 보냄" };
// 서버 시각은 UTC(시간대 표시 없음)라 한국 시각으로 바꿔 보여 준다.
const kst = (v) => {
  if (!v) return null;
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(String(v)) ? v : `${v}Z`);
  return Number.isNaN(d.getTime()) ? null : new Date(d.getTime() + 9 * 3600 * 1000).toISOString();
};
const date = (v) => (kst(v) || "").slice(0, 16).replace("T", " ");

export default function AdminInquiries() {
  const [filter, setFilter] = useState("new");
  const [d, setD] = useState(null);
  const [msg, setMsg] = useState(null);
  const [emails, setEmails] = useState("");
  const [drafts, setDrafts] = useState({});
  const [busy, setBusy] = useState(0);

  const load = () =>
    api.adminDevInquiries(filter).then((r) => { setD(r); setEmails((e) => e || r.notify_emails || ""); })
      .catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { load(); }, [filter]);

  const saveEmails = async () => {
    try {
      const r = await api.saveDevInquirySettings(emails);
      setEmails(r.notify_emails);
      setMsg({ type: "ok", text: r.notify_emails ? "알림 받을 메일을 저장했습니다." : "알림 메일을 껐습니다(저장만)." });
    } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  const reply = async (q) => {
    const text = (drafts[q.id] ?? q.reply ?? "").trim();
    if (!text) { setMsg({ type: "error", text: "답변을 적어 주세요." }); return; }
    setBusy(q.id);
    try {
      await api.replyDevInquiry(q.id, text);
      setMsg({ type: "ok", text: q.reply_email
        ? `답변을 저장했고 ${q.reply_email}에게 메일로 보냅니다.`
        : `답변을 저장했습니다. 메일 주소가 없으니 ${q.phone || "남긴 연락처"}로 직접 연락해 주세요.` });
      load();
    } catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(0); }
  };

  const setStatus = async (q, status) => {
    setBusy(q.id);
    try { await api.setDevInquiryStatus(q.id, status); load(); }
    catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(0); }
  };

  return (
    <div className="panel dv">
      <h3 style={{ marginTop: 0 }}>개발자에게 보내기</h3>
      <p className="meta" style={{ marginTop: 0, lineHeight: 1.7 }}>
        학교 계정이 보낸 건의·문의입니다. 답변하면 보낸 사람 메일로 가고, 그 사람의 '개발자에게 보내기' 화면에도 보입니다.
        누구나(로그인 없이) 남기는 '문의하기'도 여기로 들어옵니다(종류 앞에 '문의하기'). 전화번호만 남긴 문의는 메일이 가지 않으니 전화로 답해 주세요.
      </p>
      {msg && <div className={`notice notice-${msg.type}`} style={{ margin: "10px 0" }}>{msg.text}</div>}

      <div className="field">
        <span className="label">새 문의 알림 받을 메일 (쉼표로 여러 개, 비우면 메일 없이 저장만)</span>
        <div className="row" style={{ gap: 8 }}>
          <input className="input" style={{ flex: 1 }} value={emails} maxLength={500}
            placeholder="dev@example.com" onChange={(e) => setEmails(e.target.value)} />
          <button type="button" className="btn btn-sm" onClick={saveEmails}>저장</button>
        </div>
        {d && !d.mail_ready && <span className="meta" style={{ color: "var(--color-danger)" }}>메일 계정(SMTP)이 설정되지 않아 메일이 나가지 않습니다.</span>}
      </div>

      <div className="row" style={{ gap: 6, margin: "12px 0" }}>
        {FILTERS.map(([k, label]) => (
          <button key={k || "all"} type="button" className={`btn btn-sm ${filter === k ? "" : "btn-ghost"}`}
            onClick={() => setFilter(k)}>
            {label}{d?.counts && k ? ` ${d.counts[k] || 0}` : ""}
          </button>
        ))}
      </div>

      {!d ? <p className="meta">불러오는 중…</p> : d.items.length === 0 ? <p className="meta">문의가 없습니다.</p> : (
        <div style={{ display: "grid", gap: 12 }}>
          {d.items.map((q) => (
            <div key={q.id} className="inquiry-item" style={{ padding: 14 }}>
              <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                <span className="badge">{q.category_label}</span>
                <b>{q.title}</b>
                <span className={`badge ${q.status === "new" ? "badge-new" : "badge-done"}`}>{q.status_label}</span>
                <div className="spacer" />
                <span className="meta">{date(q.created_at)}</span>
              </div>
              <div className="meta" style={{ marginTop: 4, lineHeight: 1.7 }}>
                {q.school_name || "-"} · {q.name || "-"} ({q.role_label}) · 답장 {q.reply_email || "-"}
                {q.phone && ` · ${q.phone}`}
                {!q.reply_email && q.phone && " · 메일 없음, 전화로 답변"}
                {q.notify_status && ` · 알림 ${MAIL[q.notify_status] || q.notify_status}`}
              </div>
              <p style={{ whiteSpace: "pre-wrap", margin: "10px 0" }}>{q.body}</p>
              <label className="field" style={{ marginBottom: 6 }}>
                <span className="label">
                  답변{q.replied_at && ` · ${date(q.replied_at)}`}{q.reply_mail_status && ` · ${MAIL[q.reply_mail_status] || q.reply_mail_status}`}
                </span>
                <textarea className="input" rows={4} maxLength={5000}
                  value={drafts[q.id] ?? q.reply ?? ""}
                  onChange={(e) => setDrafts({ ...drafts, [q.id]: e.target.value })} />
              </label>
              <div className="row" style={{ gap: 6 }}>
                <button type="button" className="btn btn-sm" disabled={busy === q.id} onClick={() => reply(q)}>
                  {q.reply ? "답변 고쳐 다시 보내기" : "답변 보내기"}
                </button>
                {q.status !== "closed" ? (
                  <button type="button" className="btn btn-sm btn-ghost" disabled={busy === q.id}
                    onClick={() => setStatus(q, "closed")}>처리 완료</button>
                ) : (
                  <button type="button" className="btn btn-sm btn-ghost" disabled={busy === q.id}
                    onClick={() => setStatus(q, q.reply ? "answered" : "new")}>다시 열기</button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
