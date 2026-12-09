// 공개 페이지 설정과 공유 링크 관리. 공개 여부는 서버가 다시 확인한다(여기서 숨겨도 서버가 막는다).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBox, Loading, PfImg, PfNav, Section } from "./components";
import { pf, uploadMedia, VIS_HELP, VIS_LABEL } from "./pfApi";

const PAGE_VIS = { private: "비공개 (나만 보기)", link: "링크를 받은 사람만", public: "전체 공개" };
const STATE = { active: "사용 중", expired: "만료됨", revoked: "중지됨" };

export default function PfProfileSettings() {
  const [p, setP] = useState(null);
  const [form, setForm] = useState(null);
  const [acts, setActs] = useState([]);
  const [links, setLinks] = useState([]);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [saving, setSaving] = useState(false);
  const [newLink, setNewLink] = useState(null);
  const [qr, setQr] = useState("");
  const [linkOpt, setLinkOpt] = useState({ scope: "profile", activity_id: "", expires_in_days: "30", label: "" });
  const [avatarBusy, setAvatarBusy] = useState(false);

  const load = async () => {
    try {
      const [pp, ls, al] = await Promise.all([pf.profile(), pf.links(), pf.list({ size: 50, sort: "start" })]);
      setP(pp); setLinks(ls); setActs(al.items);
      setForm({ ...pp, skills: pp.skills.join(", "), links: pp.links });
    } catch (e) { setErr(e.message); }
  };
  useEffect(() => { load(); }, []);

  if (err && !p) return <div className="wrap page"><PfNav /><ErrorBox error={err} onRetry={load} /></div>;
  if (!form) return <Loading />;
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setMsg(""); };

  const save = async () => {
    setSaving(true); setErr(""); setMsg("");
    try {
      const body = { ...form, skills: form.skills.split(",").map((s) => s.trim()).filter(Boolean),
        links: form.links.filter((l) => l.url) };
      const pp = await pf.saveProfile(body);
      setP(pp); setForm({ ...pp, skills: pp.skills.join(", "), links: pp.links }); setMsg("저장했어요.");
    } catch (e) { setErr(e.message); } finally { setSaving(false); }
  };

  const uploadAvatar = async (file) => {
    if (!file) return;
    setAvatarBusy(true); setErr("");
    try { await uploadMedia({ file, purpose: "avatar" }).promise; await load(); }
    catch (e) { setErr(e.message); } finally { setAvatarBusy(false); }
  };

  const createLink = async () => {
    setErr("");
    try {
      const r = await pf.createLink({ ...linkOpt, activity_id: linkOpt.activity_id || undefined,
        expires_in_days: linkOpt.expires_in_days || null });
      setNewLink(r); setQr("");
      setLinks(await pf.links());
      setP(await pf.profile());
    } catch (e) { setErr(e.message); }
  };

  const shareNative = async (url, title) => {
    if (navigator.share) {
      try { await navigator.share({ title, url }); } catch { /* 사용자가 취소 */ }
    } else {
      await navigator.clipboard?.writeText(url);
      setMsg("이 기기에서는 바로 공유가 안 돼서 주소를 복사했어요. 카카오톡 등에 붙여넣으세요.");
    }
  };

  const featured = form.featured || [];
  const toggleFeat = (id) => set("featured", featured.includes(id) ? featured.filter((x) => x !== id)
    : featured.length >= 6 ? featured : [...featured, id]);
  const publicCount = acts.filter((a) => a.visibility === "public").length;

  return (
    <div className="wrap page pfh">
      <PfNav />
      <div className="row pfh-head">
        <h1 style={{ margin: 0 }}>공개 페이지 · 공유</h1><div className="spacer" />
        {p.page_visibility === "public" && <a className="btn" href={`/p/${p.public_id}`} target="_blank" rel="noopener noreferrer">내 공개 페이지 보기</a>}
      </div>
      {p.admin_hidden && <div className="notice notice-error">관리자가 공개 페이지를 제한했어요: {p.hidden_reason}</div>}
      {err && <ErrorBox error={err} />}

      <Section step="1" title="누가 볼 수 있나요?">
        <div role="radiogroup" className="pfh-actions">
          {Object.entries(PAGE_VIS).map(([k, l]) => (
            <label key={k} className="pfh-check panel" style={{ flex: "1 1 180px", padding: 12 }}>
              <input type="radio" name="pv" checked={form.page_visibility === k} onChange={() => set("page_visibility", k)} /> {l}
            </label>))}
        </div>
        <p className="pfh-hint">
          공개 페이지에는 각 활동에서 <b>{VIS_LABEL.public}</b>로 고른 활동만 나와요 (지금 {publicCount}개).
          링크로 공유하면 {VIS_LABEL.link} 활동까지 보여요. {VIS_HELP.private}로 둔 활동은 어디에도 나오지 않아요.
        </p>
        <label className="pfh-check"><input type="checkbox" disabled={form.page_visibility !== "public"}
          checked={!!form.allow_indexing} onChange={(e) => set("allow_indexing", e.target.checked)} />
          검색엔진(네이버·구글)에 노출 허용 <span className="meta">— 전체 공개일 때만 켤 수 있어요</span></label>
        {p.page_visibility === "public" && <p className="meta">공개 주소: {p.public_url}</p>}
      </Section>

      <Section step="2" title="프로필">
        <div className="row" style={{ gap: 16, alignItems: "center", marginBottom: 12 }}>
          <div className="pfh-avatar" style={{ width: 88, height: 88 }}>
            {p.avatar_url ? <PfImg src={p.avatar_url} alt="프로필 사진" /> : (form.display_name || "?").slice(0, 1)}
          </div>
          <label className="btn btn-sm">{avatarBusy ? "올리는 중…" : "프로필 사진 바꾸기"}
            <input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={avatarBusy}
              onChange={(e) => uploadAvatar(e.target.files?.[0])} /></label>
        </div>
        <div className="pfh-2col">
          <label className="field"><span className="label">표시 이름</span>
            <input className="input" value={form.display_name} maxLength={60} onChange={(e) => set("display_name", e.target.value)}
              placeholder="실명 대신 별명도 괜찮아요" /></label>
          <label className="field"><span className="label">한 줄 소개</span>
            <input className="input" value={form.headline} maxLength={150} onChange={(e) => set("headline", e.target.value)}
              placeholder="예) 만드는 걸 좋아하는 고등학생" /></label>
        </div>
        <label className="field"><span className="label">자기소개</span>
          <textarea className="textarea" rows={5} value={form.bio} onChange={(e) => set("bio", e.target.value)} /></label>
        <label className="field"><span className="label">대표 역량 (쉼표로 구분)</span>
          <input className="input" value={form.skills} onChange={(e) => set("skills", e.target.value)} /></label>
        <span className="label">외부 링크 (블로그·깃허브 등)</span>
        {form.links.map((l, i) => (
          <div key={i} className="row" style={{ marginBottom: 6 }}>
            <input className="input" style={{ flex: "1 1 120px" }} value={l.label} placeholder="이름"
              onChange={(e) => set("links", form.links.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
            <input className="input" style={{ flex: "3 1 200px" }} value={l.url} placeholder="https://"
              onChange={(e) => set("links", form.links.map((x, j) => (j === i ? { ...x, url: e.target.value } : x)))} />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => set("links", form.links.filter((_, j) => j !== i))}>삭제</button>
          </div>))}
        <button type="button" className="btn btn-sm" onClick={() => set("links", [...form.links, { label: "", url: "" }])}>+ 링크 추가</button>
      </Section>

      <Section step="3" title="무엇을 보여줄까요?" hint="연락처와 학교는 기본적으로 숨겨져 있어요. 꼭 필요할 때만 켜세요.">
        <label className="pfh-check"><input type="checkbox" checked={!!form.show_timeline} onChange={(e) => set("show_timeline", e.target.checked)} /> 타임라인</label>
        <label className="pfh-check"><input type="checkbox" checked={!!form.show_gallery} onChange={(e) => set("show_gallery", e.target.checked)} /> 사진 모아보기</label>
        <label className="pfh-check"><input type="checkbox" checked={!!form.show_school} onChange={(e) => set("show_school", e.target.checked)} /> 학교 이름 {p.school_name ? `(${p.school_name})` : ""}</label>
        <label className="pfh-check"><input type="checkbox" checked={!!form.show_contact} onChange={(e) => set("show_contact", e.target.checked)} /> 연락처</label>
        {form.show_contact && (
          <div className="pfh-2col" style={{ marginTop: 8 }}>
            <label className="field"><span className="label">이메일</span>
              <input className="input" type="email" value={form.contact_email} onChange={(e) => set("contact_email", e.target.value)} /></label>
            <label className="field"><span className="label">전화번호</span>
              <input className="input" value={form.contact_phone} onChange={(e) => set("contact_phone", e.target.value)} /></label>
            <p className="notice" style={{ gridColumn: "1 / -1" }}>연락처는 누구나 볼 수 있게 돼요. 개인 전화번호 대신 이메일을 권장해요.</p>
          </div>)}
        <h4 style={{ marginBottom: 6 }}>대표 활동 (최대 6개, 맨 위에 크게 보여요)</h4>
        {acts.length === 0 ? <p className="meta">먼저 <Link to="/pf/new">활동을 기록</Link>해 주세요.</p> : (
          <ul className="pfh-journals">{acts.map((a) => (
            <li key={a.id}><label className="pfh-check" style={{ flex: 1 }}>
              <input type="checkbox" checked={featured.includes(a.id)} onChange={() => toggleFeat(a.id)} />
              {a.title}</label><span className="meta">{VIS_LABEL[a.visibility]}</span></li>))}</ul>)}
      </Section>

      <div className="pfh-savebar">
        <span className="meta" aria-live="polite">{saving ? "저장 중…" : msg}</span><div className="spacer" />
        <button type="button" className="btn btn-primary" disabled={saving} onClick={save}>설정 저장</button>
      </div>

      <Section step="4" title="공유 링크" hint="링크를 아는 사람만 볼 수 있어요. 만료일을 정하거나 언제든 중지할 수 있어요.">
        <div className="pfh-filters">
          <select className="select" value={linkOpt.scope} onChange={(e) => setLinkOpt({ ...linkOpt, scope: e.target.value })} aria-label="공유 범위">
            <option value="profile">포트폴리오 전체</option><option value="activity">활동 하나만</option></select>
          {linkOpt.scope === "activity" && (
            <select className="select" value={linkOpt.activity_id} onChange={(e) => setLinkOpt({ ...linkOpt, activity_id: e.target.value })} aria-label="활동">
              <option value="">활동 고르기</option>{acts.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}</select>)}
          <select className="select" value={linkOpt.expires_in_days} onChange={(e) => setLinkOpt({ ...linkOpt, expires_in_days: e.target.value })} aria-label="만료">
            <option value="7">7일 뒤 만료</option><option value="30">30일 뒤 만료</option><option value="90">90일 뒤 만료</option>
            <option value="365">1년 뒤 만료</option><option value="">만료 없음</option></select>
          <input className="input" value={linkOpt.label} maxLength={60} placeholder="메모 (예: ○○대 면접)" onChange={(e) => setLinkOpt({ ...linkOpt, label: e.target.value })} />
          <button type="button" className="btn btn-primary" disabled={linkOpt.scope === "activity" && !linkOpt.activity_id} onClick={createLink}>링크 만들기</button>
        </div>
        {newLink && (
          <div className="notice notice-ok">
            <b>새 링크</b> — 보안을 위해 이 주소는 지금 한 번만 보여요. 복사해 두세요.
            <div className="row" style={{ marginTop: 8 }}>
              <input className="input" style={{ flex: "1 1 240px" }} readOnly value={newLink.url} onFocus={(e) => e.target.select()} />
              <button type="button" className="btn btn-sm" onClick={() => { navigator.clipboard?.writeText(newLink.url); setMsg("주소를 복사했어요."); }}>복사</button>
              <button type="button" className="btn btn-sm" onClick={() => shareNative(newLink.url, "내 포트폴리오")}>공유하기 (카카오톡 등)</button>
              <button type="button" className="btn btn-sm" onClick={() => pf.qrBlobUrl(newLink.url).then(setQr).catch((e) => setErr(e.message))}>QR 코드</button>
            </div>
            {qr && <div style={{ marginTop: 8 }}><img src={qr} alt="공유 링크 QR 코드" width={180} height={180} />
              <div><a href={qr} download="portfolio-qr.png" className="btn btn-sm">QR 저장</a></div></div>}
          </div>)}
        <div className="pfh-admin-table">
          <table className="table">
            <thead><tr><th>범위</th><th>메모</th><th>상태</th><th>만료</th><th>열람</th><th /></tr></thead>
            <tbody>{links.map((l) => (
              <tr key={l.id}>
                <td>{l.scope === "profile" ? "전체" : acts.find((a) => a.id === l.activity_id)?.title || "활동"}</td>
                <td>{l.label || <span className="meta">…{l.hint}</span>}</td>
                <td>{STATE[l.state]}</td>
                <td>{l.expires_at ? String(l.expires_at).slice(0, 10) : "없음"}</td>
                <td>{l.view_count}회</td>
                <td>{l.state === "active" && <button type="button" className="btn btn-sm btn-ghost"
                  onClick={() => pf.revokeLink(l.id).then(() => pf.links()).then(setLinks)}>중지</button>}</td>
              </tr>))}
              {links.length === 0 && <tr><td colSpan={6} className="meta">만든 링크가 없어요.</td></tr>}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
