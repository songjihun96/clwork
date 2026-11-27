// 개발자에게 보내기(2026-11-21) — 학교 관리자가 보내고, 최종관리자가 답한다.
// 기록해·우리동네 직업계고와 같은 기능을 준비해 화면 도구로 만들었다.
import { useState } from "react";
import { api, fmtFull } from "../api";
import { Chip, Empty, Loading, PageHead, Tabs, useLoad, useToast } from "../ui";

const CATEGORIES = [["suggest", "건의"], ["question", "문의"], ["bug", "오류 신고"], ["etc", "기타"]];
const MAIL = { sent: "메일 보냄", failed: "메일 실패", skipped: "메일 안 보냄" };
const statusTone = (s) => (s === "new" ? "yellow" : "good");

// ── 학교 관리자 ──
export function DevInquiry() {
  const toast = useToast();
  const st = useLoad(() => api.get("/dev-inquiries/mine"), []);
  const [form, setForm] = useState({ category: "suggest", title: "", body: "", reply_email: "", phone: "" });
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);
  const email = form.reply_email || st.data?.default_email || "";
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    if (!form.title.trim() || !form.body.trim()) return toast("제목과 내용을 적어 주세요.");
    setBusy(true);
    try {
      const q = await api.post("/dev-inquiries", { ...form, reply_email: email, title: form.title.trim(), body: form.body.trim() });
      toast("보냈어요. 답변은 아래 목록과 적어 주신 메일로 알려 드릴게요.");
      setForm((f) => ({ ...f, title: "", body: "" }));
      setOpen(q.id);
      st.reload();
    } catch (ex) { toast(ex.message); } finally { setBusy(false); }
  }

  return (
    <>
      <PageHead title="개발자에게 보내기"
        lead="준비해를 쓰시면서 불편한 점, 바라는 기능, 궁금한 점, 오류를 보내 주세요. 개발자가 직접 읽고 답변드려요." />
      <form className="panel" onSubmit={submit} style={{ display: "grid", gap: 12 }}>
        <div className="field">
          종류
          <div className="row">
            {CATEGORIES.map(([k, label]) => (
              <label key={k} className="row" style={{ gap: 6, fontWeight: 400 }}>
                <input type="radio" name="dv-cat" checked={form.category === k} onChange={() => setForm({ ...form, category: k })} /> {label}
              </label>
            ))}
          </div>
        </div>
        <label className="field">제목
          <input type="text" value={form.title} maxLength={150} onChange={set("title")} placeholder="한 줄로 적어 주세요" />
        </label>
        <label className="field">내용
          <textarea rows={7} value={form.body} maxLength={5000} onChange={set("body")}
            placeholder={form.category === "bug" ? "어느 화면에서 무엇을 눌렀을 때 어떻게 되었는지 적어 주시면 빨리 고칠 수 있어요." : "자세히 적어 주세요."} />
        </label>
        <div className="grid2">
          <label className="field">답장 받을 메일
            <input type="email" value={email} maxLength={120} onChange={set("reply_email")} />
          </label>
          <label className="field">연락처 (선택)
            <input type="tel" value={form.phone} maxLength={20} placeholder="010-0000-0000" onChange={set("phone")} />
          </label>
        </div>
        <button className="btn primary" disabled={busy}>{busy ? "보내는 중…" : "개발자에게 보내기"}</button>
      </form>

      <section className="panel" style={{ marginTop: 16 }}>
        <div className="panel-head"><h2 style={{ margin: 0, fontSize: 16 }}>보낸 문의</h2></div>
        <Loading state={st}>{(d) => d.items.length === 0 ? <Empty>아직 보낸 문의가 없어요.</Empty> : (
          <div style={{ display: "grid", gap: 8 }}>
            {d.items.map((q) => (
              <article key={q.id} className="sub">
                <button type="button" className="row" aria-expanded={open === q.id}
                  onClick={() => setOpen(open === q.id ? null : q.id)}
                  style={{ background: "none", border: 0, padding: 0, cursor: "pointer", textAlign: "left", justifyContent: "space-between" }}>
                  <span className="row"><Chip>{q.category_label}</Chip><b>{q.title}</b><Chip tone={statusTone(q.status)}>{q.status_label}</Chip></span>
                  <span className="small muted">{fmtFull(q.created_at)}</span>
                </button>
                {open === q.id ? (
                  <>
                    <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{q.body}</p>
                    {q.reply ? (
                      <div style={{ background: "var(--sunken)", borderLeft: "3px solid var(--navy)", borderRadius: 8, padding: "10px 12px" }}>
                        <div className="small muted">개발자 답변 · {fmtFull(q.replied_at)}</div>
                        <p style={{ whiteSpace: "pre-wrap", margin: "4px 0 0" }}>{q.reply}</p>
                      </div>
                    ) : <div className="small muted">아직 답변 전이에요. 답변하면 {q.reply_email}로도 알려 드려요.</div>}
                  </>
                ) : null}
              </article>
            ))}
          </div>
        )}</Loading>
      </section>
    </>
  );
}

// ── 최종관리자 ──
export function SuperDevInquiry() {
  const toast = useToast();
  const [filter, setFilter] = useState("new");
  const st = useLoad(() => api.get("/super/dev-inquiries", filter ? { status: filter } : {}), [filter]);
  const [emails, setEmails] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [busy, setBusy] = useState(0);
  const shownEmails = emails ?? st.data?.notify_emails ?? "";

  async function saveEmails() {
    try {
      const r = await api.put("/super/dev-inquiry-settings", { emails: shownEmails });
      setEmails(r.notify_emails);
      toast(r.notify_emails ? "알림 받을 메일을 저장했어요." : "알림 메일을 껐어요(저장만).");
    } catch (ex) { toast(ex.message); }
  }
  async function reply(q) {
    const text = (drafts[q.id] ?? q.reply ?? "").trim();
    if (!text) return toast("답변을 적어 주세요.");
    setBusy(q.id);
    try { await api.post(`/super/dev-inquiries/${q.id}/reply`, { reply: text }); toast(`답변을 저장했고 ${q.reply_email || "보낸 분"}께 메일로 보내요.`); st.reload(); }
    catch (ex) { toast(ex.message); } finally { setBusy(0); }
  }
  async function setStatus(q, status) {
    setBusy(q.id);
    try { await api.patch(`/super/dev-inquiries/${q.id}`, { status }); st.reload(); }
    catch (ex) { toast(ex.message); } finally { setBusy(0); }
  }
  const counts = st.data?.counts || {};

  return (
    <>
      <PageHead title="개발자에게 보내기" lead="학교 관리자가 보낸 건의·문의예요. 답변하면 보낸 분 메일로 가고, 그분의 '개발자에게 보내기' 화면에도 보여요." />
      <section className="panel" style={{ display: "grid", gap: 8 }}>
        <label className="field">새 문의 알림 받을 메일 (쉼표로 여러 개, 비우면 메일 없이 저장만)
          <span className="row" style={{ flexWrap: "nowrap" }}>
            <input type="text" value={shownEmails} maxLength={500} placeholder="dev@example.com" onChange={(e) => setEmails(e.target.value)} />
            <button type="button" className="btn" onClick={saveEmails}>저장</button>
          </span>
        </label>
        {st.data && !st.data.mail_ready ? <div className="small" style={{ color: "var(--warn, #b3261e)" }}>메일 계정(SMTP)이 설정되지 않아 메일이 나가지 않아요.</div> : null}
      </section>
      <div style={{ margin: "14px 0" }}>
        <Tabs value={filter} onChange={setFilter}
          items={[["", "전체"], ["new", `접수 ${counts.new ?? ""}`], ["answered", `답변 완료 ${counts.answered ?? ""}`], ["closed", `처리 완료 ${counts.closed ?? ""}`]]} />
      </div>
      <Loading state={st}>{(d) => d.items.length === 0 ? <Empty>문의가 없어요.</Empty> : (
        <div style={{ display: "grid", gap: 12 }}>
          {d.items.map((q) => (
            <article key={q.id} className="sub">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="row"><Chip>{q.category_label}</Chip><b>{q.title}</b><Chip tone={statusTone(q.status)}>{q.status_label}</Chip></span>
                <span className="small muted">{fmtFull(q.created_at)}</span>
              </div>
              <div className="small muted">
                {q.school_name || "-"} · {q.name || "-"} ({q.role_label}) · 답장 {q.reply_email || "-"}{q.phone ? ` · ${q.phone}` : ""}
                {q.notify_status ? ` · 알림 ${MAIL[q.notify_status] || q.notify_status}` : ""}
              </div>
              <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{q.body}</p>
              <label className="field">답변{q.replied_at ? ` · ${fmtFull(q.replied_at)}` : ""}{q.reply_mail_status ? ` · ${MAIL[q.reply_mail_status] || q.reply_mail_status}` : ""}
                <textarea rows={4} maxLength={5000} value={drafts[q.id] ?? q.reply ?? ""} onChange={(e) => setDrafts({ ...drafts, [q.id]: e.target.value })} />
              </label>
              <div className="row">
                <button type="button" className="btn primary sm" disabled={busy === q.id} onClick={() => reply(q)}>{q.reply ? "답변 고쳐 다시 보내기" : "답변 보내기"}</button>
                {q.status !== "closed"
                  ? <button type="button" className="btn sm" disabled={busy === q.id} onClick={() => setStatus(q, "closed")}>처리 완료</button>
                  : <button type="button" className="btn sm" disabled={busy === q.id} onClick={() => setStatus(q, q.reply ? "answered" : "new")}>다시 열기</button>}
              </div>
            </article>
          ))}
        </div>
      )}</Loading>
    </>
  );
}
