import { useEffect, useState } from "react";
import { api } from "../api";

/** 일지 활용 동의 (관리자, 2026-11-12).
 *  학생이 따로 낸 '기록해 일지 활용 동의서'(구글폼)를 여기 옮겨 적으면, 그 학생의
 *  수업일지·학교생활일지만 이름·학교·연락처를 가린 채 내려받을 수 있다.
 *  동의서에 자기소개서·하루 일기·AI 대화·선생님 한마디는 쓰지 않는다고 적었으므로 담지 않는다.
 *  내려받은 파일 속 '동의-번호'가 누구인지는 이 화면에서만 보인다. */
export default function JournalConsentAdmin() {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState(null);
  const [picked, setPicked] = useState([]);       // 내려받을 동의 id
  const [openId, setOpenId] = useState(null);     // 일지 고르기를 펼친 동의
  const [busy, setBusy] = useState(false);

  const load = () => api.journalConsents().then((d) => {
    setData(d);
    setPicked((p) => p.filter((id) => d.items.some((x) => x.id === id && x.active)));
  }).catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { load(); }, []);

  if (!data) return <p className="meta">{msg?.text || "불러오는 중…"}</p>;
  const active = data.items.filter((x) => x.active);
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const download = async () => {
    const ids = picked.length ? picked : active.map((x) => x.id);
    setBusy(true); setMsg(null);
    try {
      await api.downloadJournalConsents(ids);
      setMsg({ type: "ok", text: `${ids.length}명의 일지를 내려받았습니다. 밖에 쓰기 전에 사람이 한 편씩 읽어 남은 이름이 없는지 확인해주세요.` });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally { setBusy(false); }
  };

  const revoke = async (c) => {
    const note = window.prompt(`${c.code} (${c.student.name}) 동의를 철회로 표시합니다.\n철회하면 더 내려받을 수 없습니다. 메모(선택):`, "");
    if (note === null) return;
    try {
      await api.revokeJournalConsent(c.id, note);
      setMsg({ type: "ok", text: `${c.code} 동의를 철회로 표시했습니다. 이미 내려받은 파일이 있다면 '${c.code}' 폴더를 지워주세요.` });
      load();
    } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  return (
    <div style={{ display: "grid", gap: 14, marginTop: 8 }}>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>일지 활용 동의</h3>
        <p style={{ fontSize: 13.5, color: "var(--steel)", lineHeight: 1.75, margin: 0 }}>
          학생이 낸 <b>일지 활용 동의서</b>를 여기 옮겨 적으면, 그 학생의 일지만 내려받을 수 있습니다. 내려받으면 학생(동의-번호)마다 폴더가 생기고, 일지 한 편마다 PDF·Word 파일이 하나씩 들어 있습니다.
          담는 것: <b>{data.scope}</b>.
          이름·학교·연락처·이메일과 호칭이 붙은 다른 사람 이름은 자동으로 가립니다.
          <b> 호칭 없이 쓴 친구 이름 등은 남을 수 있어</b> 밖에 쓰기 전에 사람이 꼭 읽어 확인해주세요.
        </p>
      </div>

      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}

      <AddConsent onAdded={(c) => { setMsg({ type: "ok", text: `${c.student.name} 학생 동의를 등록했습니다(${c.code}).` }); load(); }}
        onError={(text) => setMsg({ type: "error", text })} />

      <div className="panel">
        <div className="row" style={{ justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
          <h3 style={{ margin: 0 }}>등록된 동의 <span className="meta" style={{ fontWeight: 400 }}>
            살아 있는 동의 {active.length}명</span></h3>
          <button className="btn btn-primary btn-sm" disabled={busy || !active.length} onClick={download}>
            {busy ? "만드는 중…" : picked.length ? `고른 ${picked.length}명 내려받기` : `전체 ${active.length}명 내려받기`}
          </button>
        </div>
        {!data.items.length && <p className="meta" style={{ marginBottom: 0 }}>아직 등록된 동의가 없습니다.</p>}
        <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
          {data.items.map((c) => (
            <div key={c.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: "10px 12px",
              opacity: c.active ? 1 : 0.6 }}>
              <div className="row" style={{ gap: 10, alignItems: "flex-start", flexWrap: "wrap" }}>
                <input type="checkbox" aria-label={`${c.code} 내려받기에 포함`} disabled={!c.active}
                  checked={picked.includes(c.id)} onChange={() => toggle(c.id)} style={{ marginTop: 4 }} />
                <div style={{ flex: 1, minWidth: 220 }}>
                  <div style={{ fontWeight: 700 }}>
                    {c.code} · {c.student.name}
                    {!c.active && <span className="badge" style={{ marginLeft: 6 }}>철회</span>}
                    {!c.age_14_plus && <span className="badge" style={{ marginLeft: 6 }}>14세 미만 · 보호자 {c.guardian_name}</span>}
                  </div>
                  <div className="meta" style={{ fontSize: 12.5, lineHeight: 1.7 }}>
                    계정 {c.student.email}{c.student.school_name ? ` · ${c.student.school_name}` : ""}
                    {c.form_email && c.form_email !== c.student.email && <> · 동의서에 적은 이메일 {c.form_email}</>}
                    <br />동의 {c.consented_on} · 범위 {c.period_from || "처음"} ~ {c.period_to}
                    {" "}· 수업일지 {c.counts.lesson} · 학교생활일지 {c.counts.diary}
                    {c.counts.excluded > 0 && ` · 뺀 일지 ${c.counts.excluded}`}
                    {c.excluded_note && <><br />동의서 '쓰지 말았으면 하는 일지': {c.excluded_note}</>}
                    {!c.active && <><br />철회 {String(c.revoked_at).slice(0, 10)}{c.revoked_note && ` · ${c.revoked_note}`}</>}
                  </div>
                </div>
                {c.active && (
                  <div className="row" style={{ gap: 6 }}>
                    <button className="btn btn-sm btn-ghost" onClick={() => setOpenId(openId === c.id ? null : c.id)}>
                      {openId === c.id ? "접기" : "일지 빼기"}
                    </button>
                    <button className="btn btn-sm btn-ghost" onClick={() => revoke(c)}>철회</button>
                  </div>
                )}
              </div>
              {openId === c.id && <ExcludePicker consent={c} onSaved={() => { load(); }}
                onError={(text) => setMsg({ type: "error", text })} />}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/** 동의서 옮겨 적기. 학생 계정을 먼저 찾아 고른다(동의서 이메일이 오타일 수 있어 눈으로 확인한다). */
function AddConsent({ onAdded, onError }) {
  const today = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
  const empty = { form_name: "", form_email: "", form_school: "", age_14_plus: true, guardian_name: "",
    guardian_agreed: false, consented_on: today, period_from: "", period_to: "", excluded_note: "" };
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);
  const [who, setWho] = useState(null);
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const search = async (e) => {
    e?.preventDefault();
    try { setFound(await api.journalConsentCandidates(q.trim())); } catch (err) { onError(err.message); }
  };
  const submit = async () => {
    setBusy(true);
    try {
      const c = await api.createJournalConsent({ ...f, user_id: who.id,
        period_from: f.period_from || null, period_to: f.period_to || null });
      setWho(null); setFound(null); setQ(""); setF(empty);
      onAdded(c);
    } catch (err) { onError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>동의서 옮겨 적기</h3>
      {!who ? (
        <>
          <form className="row" style={{ gap: 8 }} onSubmit={search}>
            <input className="input" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)}
              placeholder="동의서의 이름이나 이메일 (이메일은 오타여도 @ 앞부분으로 찾아요)" aria-label="학생 찾기" />
            <button className="btn btn-sm" disabled={q.trim().length < 2}>찾기</button>
          </form>
          {found && (
            <div style={{ display: "grid", gap: 6, marginTop: 10 }}>
              {!found.length && <p className="meta" style={{ margin: 0 }}>찾는 학생이 없습니다. 이름이나 이메일 일부로 다시 찾아보세요.</p>}
              {found.map((u) => (
                <div key={u.id} className="row" style={{ justifyContent: "space-between", gap: 8 }}>
                  <span style={{ fontSize: 14 }}>
                    <b>{u.name}</b> <span className="meta">{u.email}{u.school_name ? ` · ${u.school_name}` : ""} · 일지 {u.journals}편</span>
                  </span>
                  {u.has_consent ? <span className="badge">이미 등록됨</span>
                    : <button className="btn btn-sm" onClick={() => { setWho(u); setF({ ...empty, form_name: u.name }); }}>이 학생</button>}
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <div style={{ display: "grid", gap: 10 }}>
          <div className="notice">
            <b>{who.name}</b> · {who.email}{who.school_name ? ` · ${who.school_name}` : ""} · 일지 {who.journals}편
            {" "}<button className="btn btn-sm btn-ghost" onClick={() => setWho(null)}>다른 학생</button>
          </div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 160px", margin: 0 }}><span className="label">동의서의 이름</span>
              <input className="input" value={f.form_name} onChange={set("form_name")} /></label>
            <label className="field" style={{ flex: "2 1 220px", margin: 0 }}><span className="label">동의서에 적은 이메일(적힌 그대로)</span>
              <input className="input" value={f.form_email} onChange={set("form_email")} /></label>
            <label className="field" style={{ flex: "1 1 180px", margin: 0 }}><span className="label">동의서의 학교</span>
              <input className="input" value={f.form_school} onChange={set("form_school")} /></label>
          </div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="field" style={{ margin: 0 }}><span className="label">동의한 날</span>
              <input className="input" type="date" value={f.consented_on} max={today} onChange={set("consented_on")} /></label>
            <label className="field" style={{ margin: 0 }}><span className="label">범위 시작(쓴 날, 비우면 처음부터)</span>
              <input className="input" type="date" value={f.period_from} onChange={set("period_from")} /></label>
            <label className="field" style={{ margin: 0 }}><span className="label">범위 끝(비우면 동의한 날까지)</span>
              <input className="input" type="date" value={f.period_to} onChange={set("period_to")} /></label>
          </div>
          <label className="row" style={{ gap: 6, fontSize: 14 }}>
            <input type="checkbox" checked={f.age_14_plus} onChange={set("age_14_plus")} /> 만 14세 이상이라고 답함
          </label>
          {!f.age_14_plus && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
              <label className="field" style={{ margin: 0 }}><span className="label">보호자 이름</span>
                <input className="input" value={f.guardian_name} onChange={set("guardian_name")} /></label>
              <label className="row" style={{ gap: 6, fontSize: 14 }}>
                <input type="checkbox" checked={f.guardian_agreed} onChange={set("guardian_agreed")} /> 보호자가 동의함
              </label>
            </div>
          )}
          <label className="field" style={{ margin: 0 }}><span className="label">동의서의 '쓰지 말았으면 하는 일지'</span>
            <textarea className="input" rows={2} value={f.excluded_note} onChange={set("excluded_note")}
              placeholder="비워 두면 없음. 등록한 뒤 [일지 빼기]에서 해당 일지를 골라 빼세요." /></label>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn btn-primary btn-sm" disabled={busy || !f.consented_on} onClick={submit}>
              {busy ? "등록 중…" : "동의 등록"}</button>
            <span className="meta" style={{ fontSize: 12.5 }}>동의서에서 '동의합니다'를 고른 학생만 등록하세요.</span>
          </div>
        </div>
      )}
    </div>
  );
}

/** 동의 범위 안의 일지 제목을 보고 뺄 것을 고른다(본문은 보이지 않는다). */
function ExcludePicker({ consent, onSaved, onError }) {
  const [rows, setRows] = useState(null);
  const [sel, setSel] = useState(new Set(consent.excluded_ids));
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.journalConsentJournals(consent.id).then(setRows).catch((e) => onError(e.message)); }, [consent.id]);
  if (!rows) return <p className="meta">불러오는 중…</p>;
  const save = async () => {
    setBusy(true);
    try { await api.updateJournalConsent(consent.id, { excluded_ids: [...sel] }); onSaved(); }
    catch (e) { onError(e.message); } finally { setBusy(false); }
  };
  return (
    <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px dashed var(--line)", display: "grid", gap: 6 }}>
      {consent.excluded_note && <p className="meta" style={{ margin: 0 }}>동의서 요청: {consent.excluded_note}</p>}
      {!rows.length && <p className="meta" style={{ margin: 0 }}>범위 안에 일지가 없습니다.</p>}
      {rows.map((j) => (
        <label key={j.id} className="row" style={{ gap: 8, fontSize: 13.5 }}>
          <input type="checkbox" checked={sel.has(j.id)} onChange={() => {
            const n = new Set(sel); n.has(j.id) ? n.delete(j.id) : n.add(j.id); setSel(n);
          }} />
          <span>{j.entry_date} · {j.kind_label}{j.subject ? ` · ${j.subject}` : ""} · {j.title || "(제목 없음)"}</span>
        </label>
      ))}
      {rows.length > 0 && (
        <div><button className="btn btn-sm" disabled={busy} onClick={save}>{busy ? "저장 중…" : `체크한 ${sel.size}편 빼고 저장`}</button></div>
      )}
    </div>
  );
}
