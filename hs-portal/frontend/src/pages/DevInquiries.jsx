import { useEffect, useState } from "react";
import { api } from "../api";

/** 개발자에게 보내기 — 학교 계정이 개발자에게 건의·문의·오류를 보낸다(2026-11-21, 기록해와 같은 화면).
 *  보낸 내용과 답변은 아래 '보낸 문의'에 남고, 답변은 적어 준 메일로도 간다. */
const CATEGORIES = [
  ["suggest", "건의"],
  ["question", "문의"],
  ["bug", "오류 신고"],
  ["etc", "기타"],
];

// 서버 시각은 UTC(시간대 표시 없음)라 한국 시각으로 바꿔 보여 준다.
const kst = (v) => {
  if (!v) return null;
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(String(v)) ? v : `${v}Z`);
  return Number.isNaN(d.getTime()) ? null : new Date(d.getTime() + 9 * 3600 * 1000).toISOString();
};
const date = (v) => (kst(v) || "").slice(0, 10);

export default function Inquiries() {
  const [data, setData] = useState(null);
  const [form, setForm] = useState({ category: "suggest", title: "", body: "", reply_email: "", phone: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [open, setOpen] = useState(null);

  const load = () =>
    api.myDevInquiries().then((d) => {
      setData(d);
      setForm((f) => ({ ...f, reply_email: f.reply_email || d.default_email || "" }));
    }).catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => {
    document.title = "개발자에게 보내기 | 우리동네 직업계고";
    load();
  }, []);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!form.title.trim() || !form.body.trim()) {
      setMsg({ type: "error", text: "제목과 내용을 적어 주세요." });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      const q = await api.createDevInquiry({ ...form, title: form.title.trim(), body: form.body.trim() });
      setMsg({ type: "ok", text: "보냈습니다. 답변은 아래 '보낸 문의'와 적어 주신 메일로 알려 드릴게요." });
      setForm((f) => ({ ...f, title: "", body: "" }));
      setOpen(q.id);
      load();
    } catch (err) {
      setMsg({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="wrap dv" style={{ maxWidth: 760, padding: "32px 16px 80px" }}>
      <span className="label">개발자에게 보내기</span>
      <h1 style={{ marginTop: 4 }}>개발자에게 보내기</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        우리동네 직업계고를 쓰시면서 불편한 점, 바라는 기능, 궁금한 점, 오류를 보내 주세요. 개발자가 직접 읽고 답변드립니다.
      </p>

      {msg && <div className={`notice notice-${msg.type}`} style={{ margin: "12px 0" }}>{msg.text}</div>}

      <form className="panel" onSubmit={submit}>
        <div className="field">
          <span className="label">종류</span>
          <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
            {CATEGORIES.map(([k, label]) => (
              <label key={k} className="row" style={{ gap: 6 }}>
                <input type="radio" name="category" checked={form.category === k}
                  onChange={() => setForm({ ...form, category: k })} /> {label}
              </label>
            ))}
          </div>
        </div>
        <label className="field">
          <span className="label">제목</span>
          <input className="input" value={form.title} maxLength={150} onChange={set("title")}
            placeholder="한 줄로 적어 주세요" />
        </label>
        <label className="field">
          <span className="label">내용</span>
          <textarea className="input" rows={7} value={form.body} maxLength={5000} onChange={set("body")}
            placeholder={form.category === "bug"
              ? "어느 화면에서 무엇을 눌렀을 때 어떻게 되었는지 적어 주시면 빨리 고칠 수 있어요."
              : "자세히 적어 주세요."} />
        </label>
        <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
          <label className="field" style={{ flex: "2 1 220px" }}>
            <span className="label">답장 받을 메일</span>
            <input className="input" type="email" value={form.reply_email} maxLength={120}
              onChange={set("reply_email")} />
          </label>
          <label className="field" style={{ flex: "1 1 160px" }}>
            <span className="label">연락처 (선택)</span>
            <input className="input" inputMode="tel" value={form.phone} maxLength={20}
              placeholder="010-0000-0000" onChange={set("phone")} />
          </label>
        </div>
        <button className="btn" disabled={busy} style={{ width: "100%", marginTop: 6 }}>
          {busy ? "보내는 중…" : "개발자에게 보내기"}
        </button>
      </form>

      <div className="panel">
        <h3 style={{ marginTop: 0 }}>보낸 문의</h3>
        {!data ? <p className="meta">불러오는 중…</p> : data.items.length === 0 ? (
          <p className="meta" style={{ margin: 0 }}>아직 보낸 문의가 없습니다.</p>
        ) : (
          <div style={{ display: "grid", gap: 8 }}>
            {data.items.map((q) => (
              <div key={q.id} className="inquiry-item">
                <button type="button" className="inquiry-head" aria-expanded={open === q.id}
                  onClick={() => setOpen(open === q.id ? null : q.id)}>
                  <span className="badge">{q.category_label}</span>
                  <b className="inquiry-title">{q.title}</b>
                  <span className={`badge ${q.status === "new" ? "badge-new" : "badge-done"}`}>{q.status_label}</span>
                  <span className="meta">{date(q.created_at)}</span>
                </button>
                {open === q.id && (
                  <div className="inquiry-body">
                    <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{q.body}</p>
                    {q.reply ? (
                      <div className="inquiry-reply">
                        <span className="label">개발자 답변 · {date(q.replied_at)}</span>
                        <p style={{ whiteSpace: "pre-wrap", margin: "4px 0 0" }}>{q.reply}</p>
                      </div>
                    ) : (
                      <p className="meta" style={{ margin: "10px 0 0" }}>아직 답변 전입니다. 답변하면 {q.reply_email}로도 알려 드려요.</p>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
