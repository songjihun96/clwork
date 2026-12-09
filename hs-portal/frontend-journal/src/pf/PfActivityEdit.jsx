// 포트폴리오 작성·수정. 필수는 제목 하나. 나머지는 단계별로 접어 두고 천천히 채운다.
// 입력하는 동안 3초마다 서버에 자동저장(초안)하고, '임시저장'·'완성' 버튼으로 실제 저장한다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import AiAssistant from "./AiAssistant";
import { ErrorBox, Loading, PfNav, Section } from "./components";
import MediaUploader from "./MediaUploader";
import { forgetBlob, pf, VIS_HELP, VIS_LABEL } from "./pfApi";

const EMPTY = { title: "", category: "project", start_date: "", end_date: "", summary: "", description: "",
  process: "", role: "", skills: "", outcome: "", achievements: "", tags: "", links: [],
  visibility: "private", school_year: "", semester: "", grade: "", is_featured: false };

const toForm = (a) => ({
  ...EMPTY, ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, a[k] ?? EMPTY[k]])),
  skills: (a.skills || []).join(", "), tags: (a.tags || []).join(", "), links: a.links || [],
  start_date: a.start_date || "", end_date: a.end_date || "",
  school_year: a.school_year ?? "", semester: a.semester ?? "", grade: a.grade ?? "",
});
const toBody = (f) => ({
  ...f, skills: f.skills.split(",").map((s) => s.trim()).filter(Boolean),
  tags: f.tags.split(",").map((s) => s.trim()).filter(Boolean),
  links: f.links.filter((l) => l.url), start_date: f.start_date || null, end_date: f.end_date || null,
  school_year: f.school_year === "" ? null : f.school_year, semester: f.semester === "" ? null : f.semester,
  grade: f.grade === "" ? null : f.grade,
});

export default function PfActivityEdit() {
  const { id: idParam } = useParams();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const [id, setId] = useState(idParam ? Number(idParam) : null);
  const [meta, setMeta] = useState(null);
  const [act, setAct] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [autoAt, setAutoAt] = useState("");
  const [draft, setDraft] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const [photoAi, setPhotoAi] = useState(null);
  const [journals, setJournals] = useState(null);
  const timer = useRef();
  const creating = useRef(null);

  // 주소의 id 가 바뀌면(다른 활동·새로 쓰기로 이동) 화면을 새로 연다.
  // 처음 저장해 주소가 /pf/new → /pf/:id/edit 로 바뀔 때는 같은 활동이므로 그대로 둔다(올리던 사진이 끊기지 않게).
  useEffect(() => {
    const n = idParam ? Number(idParam) : null;
    if (n !== id) { creating.current = null; setId(n); setAct(null); setForm(EMPTY); setDirty(false); setDraft(null); setMsg(""); setErr(""); }
  }, [idParam]);

  const reload = useCallback(async (aid = id) => {
    if (!aid) return;
    forgetBlob(`/api/pf/media/`);
    const a = await pf.get(aid);
    setAct(a);
    return a;
  }, [id]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const m = await pf.meta();
        if (!live) return;
        setMeta(m);
        if (id) {
          const a = await pf.get(id);
          if (!live) return;
          setAct(a); setForm(toForm(a));
          const d = await pf.getDraft(id);
          if (d.draft && new Date(d.updated_at) > new Date(a.updated_at)) setDraft(d);
        } else {
          const d = await pf.getDraft();
          if (d.draft) setDraft(d);
          if (sp.get("from") === "journal") setJournals(await pf.journals({}));
        }
      } catch (e) { setLoadErr(e.message); }
    })();
    return () => { live = false; };
  }, [id]);

  // 자동저장(초안). 실제 활동은 바꾸지 않는다.
  useEffect(() => {
    if (!dirty) return undefined;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      pf.saveDraft(id, form).then((r) => setAutoAt(new Date(r.updated_at + "Z").toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })))
        .catch(() => setAutoAt("자동저장 실패 — 인터넷 연결을 확인하세요"));
    }, 3000);
    return () => clearTimeout(timer.current);
  }, [form, dirty, id]);

  useEffect(() => {
    const warn = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setDirty(true); setMsg(""); };

  const save = async (status) => {
    setErr(""); setMsg("");
    if (!form.title.trim()) { setErr("제목을 입력해주세요."); return null; }
    setSaving(true);
    try {
      const body = toBody({ ...form, ...(status ? { status } : {}) });
      const a = id ? await pf.update(id, body) : await pf.create(body);
      setAct(a); setForm(toForm(a)); setDirty(false); setDraft(null);
      if (!id) { setId(a.id); nav(`/pf/${a.id}/edit`, { replace: true }); }
      setMsg(status === "published" ? "완성으로 저장했어요." : "저장했어요.");
      return a;
    } catch (e) { setErr(e.message); return null; } finally { setSaving(false); }
  };

  // 사진을 먼저 올리면 활동이 있어야 하므로 제목만으로 만든다.
  // 사진 여러 장이 동시에 올라가도 활동은 한 번만 만든다(진행 중인 생성 요청을 함께 기다린다).
  const ensureActivity = () => {
    if (id) return Promise.resolve(id);
    if (!form.title.trim()) return Promise.reject(new Error("사진을 올리기 전에 제목을 먼저 입력해주세요."));
    if (!creating.current) {
      creating.current = save().then((a) => {
        if (!a) { creating.current = null; throw new Error("저장하지 못했습니다."); }
        return a.id;
      });
    }
    return creating.current;
  };

  if (loadErr) return <div className="wrap page"><ErrorBox error={loadErr} /></div>;
  if (!meta || (id && !act)) return <Loading />;
  const cats = meta.categories.filter((c) => c.enabled || c.key === form.category);

  return (
    <div className="wrap page pfh">
      <PfNav />
      <div className="row pfh-head">
        <div><span className="label">{id ? "포트폴리오 수정" : "새 포트폴리오"}</span>
          <h1 style={{ margin: "4px 0 0" }}>{form.title || "제목 없는 포트폴리오"}</h1></div>
        <div className="spacer" />
        {id && <Link to={`/pf/${id}`} className="btn btn-ghost">미리보기</Link>}
      </div>
      {act?.admin_hidden && <div className="notice notice-error">관리자가 공개를 제한했어요: {act.hidden_reason}</div>}
      {draft && (
        <div className="notice">
          저장하지 않은 자동저장 내용이 있어요 ({new Date(draft.updated_at + "Z").toLocaleString("ko-KR")}).
          <button type="button" className="btn btn-sm" style={{ marginLeft: 8 }}
            onClick={() => { setForm({ ...EMPTY, ...draft.draft }); setDirty(true); setDraft(null); }}>불러오기</button>
          <button type="button" className="btn btn-sm btn-ghost"
            onClick={() => { pf.deleteDraft(id); setDraft(null); }}>버리기</button>
        </div>
      )}
      {journals && !id && (
        <div className="panel" style={{ marginBottom: 16 }}>
          <b>내 일지에서 가져오기</b>
          <p className="pfh-hint">일지 내용을 복사해 새 포트폴리오를 만들어요. 원래 일지는 그대로 남아요.</p>
          {journals.length === 0 ? <p className="meta">가져올 일지가 없어요.</p> : (
            <ul className="pfh-journals">{journals.slice(0, 20).map((j) => (
              <li key={j.id}><span className="meta">{j.entry_date} · {j.kind_label}</span> <b>{j.title || j.subject || "제목 없음"}</b>
                <button type="button" className="btn btn-sm" onClick={async () => {
                  const a = await pf.fromJournal(j.id); nav(`/pf/${a.id}/edit`);
                }}>가져오기</button></li>))}
            </ul>
          )}
        </div>
      )}

      <div className="pfh-edit">
        <div className="pfh-edit-main">
          <Section step="1" title="기본 정보" hint="제목만 있어도 저장할 수 있어요.">
            <label className="field"><span className="label">제목 *</span>
              <input className="input" value={form.title} maxLength={150} onChange={(e) => set("title", e.target.value)}
                placeholder="예) 아두이노 스마트 화분 만들기" required /></label>
            <div className="pfh-2col">
              <label className="field"><span className="label">카테고리</span>
                <select className="select" value={form.category} onChange={(e) => set("category", e.target.value)}>
                  {cats.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                </select></label>
              <label className="field"><span className="label">공개 범위</span>
                <select className="select" value={form.visibility} onChange={(e) => set("visibility", e.target.value)}>
                  {Object.entries(VIS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select><span className="meta">{VIS_HELP[form.visibility]}</span></label>
              <label className="field"><span className="label">시작일</span>
                <input className="input" type="date" value={form.start_date} onChange={(e) => set("start_date", e.target.value)} /></label>
              <label className="field"><span className="label">종료일 (진행 중이면 비워 두세요)</span>
                <input className="input" type="date" value={form.end_date} min={form.start_date || undefined}
                  onChange={(e) => set("end_date", e.target.value)} /></label>
            </div>
            <label className="field"><span className="label">활동 소개 (한두 문장)</span>
              <input className="input" value={form.summary} maxLength={500} onChange={(e) => set("summary", e.target.value)}
                placeholder="무엇을 한 활동인지 짧게" /></label>
          </Section>

          <Section step="2" title="사진·파일" hint="휴대폰으로 바로 찍거나 사진첩에서 여러 장 고를 수 있어요. 첫 사진이 대표 이미지가 돼요.">
            <MediaUploader activityId={id} ensureActivity={ensureActivity} limits={meta.limits}
              images={act?.images || []} files={act?.files || []} coverId={act?.cover?.id}
              onChange={() => reload()} onAiPhoto={(m) => setPhotoAi({ ...m, _t: Date.now() })} />
          </Section>

          <Section step="3" title="활동 내용" hint="무엇을 · 왜 · 어떻게 했는지, 그리고 결과와 배운 점을 적어 보세요." defaultOpen={!!id}>
            {[["description", "상세 설명", "무엇을, 왜 하게 되었나요?", 5], ["role", "담당 역할", "내가 직접 맡은 일", 2],
              ["process", "활동 과정", "어떤 순서로 진행했고 어려웠던 점은?", 4],
              ["outcome", "활동 결과", "무엇이 만들어지거나 달라졌나요?", 3],
              ["achievements", "성과 (수상·자격증·배운 점)", "실제로 얻은 것만 적어 주세요", 3]].map(([k, l, ph, rows]) => (
              <label key={k} className="field"><span className="label">{l}</span>
                {rows <= 2 ? <input className="input" value={form[k]} placeholder={ph} onChange={(e) => set(k, e.target.value)} />
                  : <textarea className="textarea" rows={rows} value={form[k]} placeholder={ph} onChange={(e) => set(k, e.target.value)} />}
              </label>
            ))}
            <label className="field"><span className="label">사용 기술 및 역량 (쉼표로 구분)</span>
              <input className="input" value={form.skills} placeholder="예) 아두이노, C언어, 협업" onChange={(e) => set("skills", e.target.value)} /></label>
          </Section>

          <Section step="4" title="더 자세히 (선택)" defaultOpen={false}
            hint="태그·참고 링크·학년/학기는 나중에 채워도 돼요. 학년도·학기는 시작일로 자동 계산돼요.">
            <label className="field"><span className="label">태그 (쉼표로 구분)</span>
              <input className="input" value={form.tags} placeholder="예) IoT, 센서" onChange={(e) => set("tags", e.target.value)} /></label>
            <div className="pfh-3col">
              <label className="field"><span className="label">학년도</span>
                <input className="input" type="number" value={form.school_year} placeholder="자동" onChange={(e) => set("school_year", e.target.value)} /></label>
              <label className="field"><span className="label">학기</span>
                <select className="select" value={form.semester} onChange={(e) => set("semester", e.target.value)}>
                  <option value="">자동</option><option value="1">1학기</option><option value="2">2학기</option></select></label>
              <label className="field"><span className="label">학년</span>
                <select className="select" value={form.grade} onChange={(e) => set("grade", e.target.value)}>
                  <option value="">자동</option>{[1, 2, 3].map((g) => <option key={g} value={g}>{g}학년</option>)}</select></label>
            </div>
            <span className="label">참고 링크</span>
            {form.links.map((l, i) => (
              <div key={i} className="row" style={{ marginBottom: 6 }}>
                <input className="input" style={{ flex: "1 1 120px" }} value={l.label} placeholder="이름"
                  onChange={(e) => set("links", form.links.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
                <input className="input" style={{ flex: "3 1 200px" }} value={l.url} placeholder="https://"
                  onChange={(e) => set("links", form.links.map((x, j) => (j === i ? { ...x, url: e.target.value } : x)))} />
                <button type="button" className="btn btn-sm btn-ghost" onClick={() => set("links", form.links.filter((_, j) => j !== i))}>삭제</button>
              </div>
            ))}
            <button type="button" className="btn btn-sm" onClick={() => set("links", [...form.links, { label: "", url: "" }])}>+ 링크 추가</button>
            <label className="pfh-check" style={{ marginTop: 12 }}><input type="checkbox" checked={!!form.is_featured}
              onChange={(e) => set("is_featured", e.target.checked)} /> 대표 활동으로 표시</label>
            {id && <JournalLinks act={act} onChange={() => reload()} />}
          </Section>
        </div>

        <aside className="pfh-edit-side">
          <AiAssistant activityId={id} form={form} photo={photoAi}
            onPhotoDone={() => reload()}
            onFieldApplied={(k, v) => { setForm((f) => ({ ...f, [k]: v })); reload(); setMsg("AI 제안을 반영했어요."); }} />
        </aside>
      </div>

      <div className="pfh-savebar">
        <span className="meta" aria-live="polite">{saving ? "저장 중…" : dirty ? (autoAt ? `자동저장 ${autoAt}` : "변경 사항 있음") : msg || "저장됨"}</span>
        {err && <span className="pfh-err" role="alert">{err}</span>}
        <div className="spacer" />
        <button type="button" className="btn" disabled={saving} onClick={() => save("draft")}>임시저장</button>
        <button type="button" className="btn btn-primary" disabled={saving}
          onClick={async () => { const a = await save("published"); if (a) nav(`/pf/${a.id}`); }}>완성</button>
      </div>
    </div>
  );
}

function JournalLinks({ act, onChange }) {
  const [list, setList] = useState(null);
  const [q, setQ] = useState("");
  const linked = new Set(act.references.map((r) => r.ref_id));
  return (
    <div style={{ marginTop: 16 }}>
      <span className="label">근거가 되는 내 기록 (일지)</span>
      <p className="pfh-hint">일지를 연결해 두면 실제로 한 활동이라는 근거가 됩니다. 일지 원본은 바뀌지 않아요.</p>
      <ul className="pfh-journals">
        {act.references.map((r) => (
          <li key={r.id}>{r.exists ? <><span className="meta">{r.entry_date}</span> <b>{r.title || "일지"}</b></> : <span className="meta">삭제된 기록</span>}
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => pf.removeRef(r.id).then(onChange)}>연결 해제</button></li>
        ))}
      </ul>
      {!list ? <button type="button" className="btn btn-sm" onClick={() => pf.journals({}).then(setList)}>+ 일지 연결</button> : (
        <div className="panel">
          <div className="row"><input className="input" style={{ flex: 1 }} value={q} placeholder="일지 검색" onChange={(e) => setQ(e.target.value)} />
            <button type="button" className="btn btn-sm" onClick={() => pf.journals({ q }).then(setList)}>검색</button></div>
          <ul className="pfh-journals">{list.map((j) => (
            <li key={j.id}><span className="meta">{j.entry_date} · {j.kind_label}</span> <b>{j.title || j.subject || "제목 없음"}</b>
              {linked.has(j.id) ? <span className="meta">연결됨</span>
                : <button type="button" className="btn btn-sm" onClick={() => pf.addRefs(act.id, [j.id]).then(onChange)}>연결</button>}</li>
          ))}</ul>
        </div>
      )}
    </div>
  );
}
