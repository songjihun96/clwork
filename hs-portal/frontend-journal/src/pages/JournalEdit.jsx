import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import JournalLock, { useJournalAccess } from "../components/JournalLock";
import FieldHelp, { RequiredTag } from "../components/FieldHelp";
import { loadGuides, setHelpContext } from "../components/HelpAssistant";
import { PageHelp } from "../guide/Guide";
import { HELP } from "../guide/content";

const today = () => new Date().toISOString().slice(0, 10);
const DAYS = ["일", "월", "화", "수", "목", "금", "토"];

function formatDate(iso) {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return { text: iso, day: "" };
  return {
    text: `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일`,
    day: `${DAYS[d.getDay()]}요일`,
  };
}

// 날씨 칸. 일기장 맨 위에 늘 있던 그 칸이다.
const WEATHERS = [
  { key: "sun", label: "맑음",
    path: <><circle cx="12" cy="12" r="4.4" /><path d="M12 2v2.4M12 19.6V22M2 12h2.4M19.6 12H22M4.9 4.9l1.7 1.7M17.4 17.4l1.7 1.7M19.1 4.9l-1.7 1.7M6.6 17.4l-1.7 1.7" /></> },
  { key: "cloud", label: "흐림",
    path: <path d="M7.5 18h9a3.8 3.8 0 0 0 .3-7.6A5.4 5.4 0 0 0 6.7 11 3.5 3.5 0 0 0 7.5 18z" /> },
  { key: "rain", label: "비",
    path: <><path d="M7.5 14h9a3.6 3.6 0 0 0 .3-7.2A5.2 5.2 0 0 0 6.8 7.4 3.4 3.4 0 0 0 7.5 14z" /><path d="M9 17.5l-1 3M13 17.5l-1 3M17 17.5l-1 3" /></> },
  { key: "snow", label: "눈",
    path: <><path d="M7.5 13h9a3.6 3.6 0 0 0 .3-7.2A5.2 5.2 0 0 0 6.8 6.4 3.4 3.4 0 0 0 7.5 13z" /><path d="M9 17v3M15 17v3M12 18.5v3M7.8 18.5h2.4M13.8 18.5h2.4" /></> },
];

function WeatherIcon({ item }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {item.path}
    </svg>
  );
}

// 내용에 맞춰 높이를 늘린다.
function useAutoGrow(value) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(el.scrollHeight, 96)}px`;
  }, [value]);
  return ref;
}

// 칸 하나. guide 가 있으면 칸 이름 옆에 필수/선택을 붙이고 [작성 도움]을 단다(2026-10-24).
function Field({ label, value, onChange, legacy, guide, kind, onSet, aiReady }) {
  const ref = useAutoGrow(value);
  return (
    <div className="journal-section field">
      <span className="label">
        {label}
        {legacy && <span className="legacy-tag">이전 양식</span>}
        {guide && <RequiredTag required={guide.required} />}
      </span>
      {guide && <FieldHelp guide={guide} kind={kind} value={value} onSet={onSet} aiReady={aiReady} />}
      <textarea ref={ref} className="textarea" value={value}
        placeholder={guide ? `예) ${guide.short}` : "여기에 적어보세요"} onChange={onChange}
        onFocus={() => guide && setHelpContext({ kind, field_key: guide.key, label: guide.label })} />
    </div>
  );
}

export default function JournalEdit() {
  const { id } = useParams();
  // 무엇을 쓸지는 '새로 쓰기'에서 이미 골랐다(내 기록 화면). 여기서 다시
  // 바꾸게 하면 다 쓴 글의 항목이 통째로 갈리는 사고가 난다.
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const isNew = !id;
  // 이용권이 없으면(무료 체험 끝남 등) 새로 쓰기는 막고, 쓴 일지는 보기만(2026-11-22)
  const access = useJournalAccess();
  const locked = !!access?.locked;

  const [meta, setMeta] = useState(null);
  const [form, setForm] = useState({
    kind: ["lesson", "activity"].includes(search.get("kind")) ? search.get("kind") : "diary",
    entry_date: today(), title: "", subject: "", teacher_name: "", content: {},
  });
  const [sentAt, setSentAt] = useState(null);
  const [feedback, setFeedback] = useState(null);   // 선생님이 남긴 한마디
  const [shareToken, setShareToken] = useState(""); // 공유 링크 토큰
  const [shareBusy, setShareBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [subjects, setSubjects] = useState(null);   // 학교에서 열리는 과목
  const [spell, setSpell] = useState(null);         // 맞춤법 지적
  const [checking, setChecking] = useState(false);
  const [manualSubject, setManualSubject] = useState(false);  // 목록에 없는 과목 직접 입력
  // 나중에 자기소개서의 어느 항목에 쓰면 좋을지. 여러 개 고를 수 있다.
  const [resumeTags, setResumeTags] = useState([]);
  // 두 번 빠르게 누르면 busy 상태가 바뀌기 전에 두 번째가 들어와 일지가 두 개 생긴다.
  // 그림이 다시 그려지기를 기다리지 않는 ref 로 막는다.
  const saving = useRef(false);
  // 칸별 작성 안내(AI 없이 보임)와 AI 작성 도움을 쓸 수 있는지. 실패해도 일지 쓰기는 그대로다.
  const [guides, setGuides] = useState(null);
  const [aiReady, setAiReady] = useState(false);
  // AI 회고 대화로 만든 초안(도우미 → [이 내용으로 일지 쓰기]). 새 일지에 한 번만 채우고, 저장은 학생이 한다.
  const [fromReflect, setFromReflect] = useState(false);
  useEffect(() => {
    const d = location.state?.draft;
    if (!isNew || !d || d.kind !== form.kind) return;
    setForm((f) => ({ ...f, title: f.title || d.title || "",
      content: { ...f.content, ...Object.fromEntries((d.fields || []).map((x) => [x.key, x.text])) } }));
    setFromReflect(true);
    navigate(location.pathname + location.search, { replace: true, state: null });
  }, []);

  useEffect(() => {
    loadGuides().then(setGuides).catch(() => setGuides(null));
    api.helpStatus(window.location.pathname)
      .then((s) => setAiReady(!!(s.enabled && s.ready && s.consented && s.assist_left > 0)))
      .catch(() => setAiReady(false));
  }, []);

  useEffect(() => {
    api.journalMeta().then(setMeta).catch(() => {});
    api.journalSubjects().then(setSubjects).catch(() => setSubjects(null));
  }, []);

  // 저장된 교과가 목록에 없으면(직접 입력해 둔 것) 입력칸으로 연다.
  useEffect(() => {
    if (!subjects || !form.subject) return;
    if (!subjects.subjects.includes(form.subject)) setManualSubject(true);
  }, [subjects, form.subject]);

  useEffect(() => {
    if (isNew) return;
    api.journal(id)
      .then((d) => {
        setForm({
          kind: d.kind, entry_date: d.entry_date, title: d.title || "",
          subject: d.subject || "", teacher_name: d.teacher_name || "",
          content: d.content || {},
        });
        setSentAt(d.sent_at || null);
        setResumeTags(d.resume_tags || []);
        setShareToken(d.share_token || "");
        setFeedback(
          d.feedback
            ? { text: d.feedback, by: d.feedback_by_name || "", at: d.feedback_at || null }
            : null
        );
      })
      .catch((e) => setMsg({ type: "error", text: e.message }));
  }, [id, isNew]);

  const shareUrl = shareToken ? `${window.location.origin}/journal-share/${shareToken}` : "";

  const toggleShare = async () => {
    setShareBusy(true);
    setMsg(null);
    try {
      if (shareToken) {
        if (!confirm("공유를 끊을까요? 이미 보낸 링크도 열리지 않게 됩니다.")) return;
        await api.revokeShare(id);
        setShareToken("");
        setMsg({ type: "ok", text: "공유를 끊었습니다." });
      } else {
        const r = await api.createShare(id);
        setShareToken(r.share_token);
        setMsg({ type: "ok", text: "링크를 만들었습니다. 아래 주소를 복사해 보내세요." });
      }
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setShareBusy(false);
    }
  };

  const kindMeta = useMemo(
    () => (meta ? meta.kinds.find((k) => k.kind === form.kind) : null) || null,
    [meta, form.kind]);
  const fields = useMemo(() => {
    if (!kindMeta) return [];
    // 예전 양식에만 있던 칸은 그 칸에 글이 있을 때만 보여 준다. 양식이 바뀌었다고
    // 이미 쓴 글이 화면에서 사라지면 안 된다.
    const legacy = (kindMeta.legacy_fields || [])
      .filter((f) => (form.content[f.key] || "").trim())
      .map((f) => ({ ...f, legacy: true, section: "legacy" }));
    return [...kindMeta.fields, ...legacy];
  }, [kindMeta, form.content]);

  const toggleTag = (key) =>
    setResumeTags((tags) => (tags.includes(key) ? tags.filter((t) => t !== key) : [...tags, key]));

  const setContent = (key) => (e) =>
    setForm((f) => ({ ...f, content: { ...f.content, [key]: e.target.value } }));

  const setValue = (key) => (v) =>
    setForm((f) => ({ ...f, content: { ...f.content, [key]: v } }));
  const guideFor = (key) => guides?.kinds?.[form.kind]?.[key] || null;
  const fieldProps = (f) => ({
    guide: f.legacy ? null : guideFor(f.key), kind: form.kind, onSet: setValue(f.key), aiReady,
  });

  const setWeather = (key) =>
    setForm((f) => ({
      ...f,
      content: { ...f.content, weather: f.content.weather === key ? "" : key },
    }));

  const runSpellcheck = async () => {
    setChecking(true);
    setSpell(null);
    try {
      const labels = Object.fromEntries(fields.map((f) => [f.key, f.label]));
      const target = {};
      for (const f of fields) {
        const t = (form.content[f.key] || "").trim();
        if (t) target[f.key] = t;
      }
      if (Object.keys(target).length === 0) {
        setSpell({ empty: true });
        return;
      }
      const r = await api.spellcheck(target);
      const flat = [];
      for (const [key, items] of Object.entries(r.results || {})) {
        for (const it of items) flat.push({ ...it, fieldLabel: labels[key] || key });
      }
      setSpell({ items: flat });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setChecking(false);
    }
  };

  // 저장. 누르는 동안은 단추를 잠가 두 번 저장되지 않게 하고, 끝나면 완료 창을 띄운다.
  // 실패하면 쓴 내용은 그대로 두고 까닭만 알린다.
  const save = async () => {
    if (saving.current) return;
    if (!form.title.trim()) {
      setMsg({ type: "error", text: "제목을 적어주세요." });
      return;
    }
    saving.current = true;
    setBusy(true);
    setMsg(null);
    try {
      const body = { ...form, resume_tags: resumeTags };
      // 저장하면 바로 홈(최근 기록)으로 간다. 완료 창은 홈에서 띄운다(2026-09-28 요청).
      // 새 일지는 이 화면 기록을 남기지 않는다 — 뒤로 가기가 빈 새 일지로 돌아오지 않게.
      const r = isNew ? await api.createJournal(body) : await api.updateJournal(id, body);
      navigate("/", {
        replace: isNew,
        // sent: 이미 제출한 일지인지 — 저장 완료 창이 [선생님께 제출]을 띄울지 정한다(첫 이용자 UX 2026-12)
        state: { saved: { count: (r?.resume_tags || resumeTags).length, id: isNew ? r.id : Number(id), sent: !!sentAt } },
      });
    } catch (e) {
      setMsg({ type: "error", text: `저장하지 못했습니다. ${e.message}` });
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  const submitToTeacher = async () => {
    if (!confirm("선생님께 제출할까요? 제출한 뒤에도 내용은 고칠 수 있습니다.")) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.submitJournal(id);
      if (r?.share_token) setShareToken(r.share_token);
      setSentAt(new Date().toISOString());
      setMsg({ type: "ok", text: "선생님께 제출했습니다." });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!confirm("이 기록을 지울까요? 되돌릴 수 없습니다.")) return;
    try {
      await api.deleteJournal(id);
      navigate("/journals", { replace: true });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    }
  };

  if (!meta) return <div className="wrap page"><p>펼치는 중…</p></div>;

  const { text: dateText, day } = formatDate(form.entry_date);
  const isLesson = form.kind === "lesson";
  const kindLabel = (meta.kinds.find((k) => k.kind === form.kind) || {}).label || "일지";

  if (locked && isNew) {
    return (
      <div className="wrap page" style={{ maxWidth: 720 }}>
        <h1 style={{ margin: "0 0 12px", fontSize: 20 }}>{kindLabel}<PageHelp help={HELP.journalEdit} /></h1>
        <JournalLock access={access} />
      </div>
    );
  }

  return (
    <div className="wrap page" style={{ maxWidth: 720 }}>
      {locked && <JournalLock access={access} editing style={{ marginBottom: 12 }} />}
      <div className="row">
        <h1 style={{ margin: 0, fontSize: 20 }}>{kindLabel}<PageHelp help={HELP.journalEdit} /></h1>
        <div className="spacer" />
        {sentAt && <span className="badge badge-done">제출함</span>}
      </div>

      {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 12 }}>{msg.text}</div>}
      {fromReflect && (
        <div className="notice" style={{ marginTop: 12 }}>
          AI 회고 대화에서 내가 한 말로 채운 초안이에요. 내 경험과 맞는지 확인하고 고친 뒤 <b>[저장]</b>을 눌러 주세요.
          아직 저장되지 않았어요.
        </div>
      )}

      {/* 선생님 한마디. 학생이 가장 먼저 보고 싶어 하는 것이라 본문 위에 둔다. */}
      {feedback && (
        <div className="feedback-card">
          <div className="label">선생님 한마디</div>
          <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.75, margin: "6px 0 0" }}>
            {feedback.text}
          </p>
          <div className="meta" style={{ marginTop: 8 }}>
            {feedback.by ? `${feedback.by} 선생님` : "선생님"}
            {feedback.at ? ` · ${String(feedback.at).slice(0, 10)}` : ""}
          </div>
        </div>
      )}

      <article className="journal-card">
        <header className="journal-head">
          <div className="journal-date">
            <input type="date" value={form.entry_date} max={today()} aria-label="날짜"
              onChange={(e) => setForm({ ...form, entry_date: e.target.value })} />
            <div style={{ fontSize: 13, fontWeight: 500, color: "var(--color-text-muted)", marginTop: 2 }}>
              {dateText}<span className="journal-day">{day}</span>
            </div>
          </div>

          {isLesson ? (
            <div className="journal-meta subject-pick">
              {subjects && subjects.subjects.length > 0 && !manualSubject ? (
                <select
                  value={subjects.subjects.includes(form.subject) ? form.subject : (form.subject ? "__keep" : "")}
                  aria-label="교과명"
                  onChange={(e) => {
                    if (e.target.value === "__other") {
                      setManualSubject(true);
                      setForm({ ...form, subject: "" });
                      return;
                    }
                    if (e.target.value === "__keep") return;
                    setForm({ ...form, subject: e.target.value });
                  }}
                >
                  <option value="">교과 선택</option>
                  {subjects.subjects.map((n) => <option key={n} value={n}>{n}</option>)}
                  {form.subject && !subjects.subjects.includes(form.subject) && (
                    <option value="__keep">{form.subject}</option>
                  )}
                  <option value="__other">직접 입력…</option>
                </select>
              ) : (
                <>
                  <input value={form.subject} placeholder="교과명" aria-label="교과명"
                    autoFocus={manualSubject}
                    onChange={(e) => setForm({ ...form, subject: e.target.value })} />
                  {/* 직접 입력으로 넘어오면 목록으로 돌아갈 길이 있어야 한다 */}
                  {subjects && subjects.subjects.length > 0 && (
                    <button type="button" className="btn btn-sm btn-ghost"
                      onClick={() => { setManualSubject(false); setForm({ ...form, subject: "" }); }}>
                      목록에서 고르기
                    </button>
                  )}
                </>
              )}
              <input value={form.teacher_name} placeholder="선생님" aria-label="선생님 성함"
                onChange={(e) => setForm({ ...form, teacher_name: e.target.value })} />
            </div>
          ) : (
            <div className="journal-weather" role="group" aria-label="오늘의 날씨">
              {WEATHERS.map((w) => (
                <button key={w.key} type="button" title={w.label} aria-label={w.label}
                  aria-pressed={form.content.weather === w.key}
                  onClick={() => setWeather(w.key)}>
                  <WeatherIcon item={w} />
                </button>
              ))}
            </div>
          )}
        </header>

        {guides && (
          <details className="fg-tips">
            <summary>작성 안내 — 무엇을 꼭 써야 하나요?</summary>
            <ul>{guides.tips.map((t) => <li key={t}>{t}</li>)}</ul>
          </details>
        )}

        <div className="journal-section field">
          <span className="label">제목<RequiredTag required /></span>
          {guideFor("title") && (
            <FieldHelp guide={guideFor("title")} kind={form.kind} value={form.title} allowAi={false}
              onSet={(v) => setForm((f) => ({ ...f, title: v }))} aiReady={false} />
          )}
          <input className="journal-title" value={form.title}
            placeholder="오늘의 제목을 적어보세요" maxLength={120} aria-label="제목"
            onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </div>

        {fields.filter((f) => !f.section).map((f) => (
          <Field key={f.key} label={f.label} {...fieldProps(f)}
            value={form.content[f.key] || ""} onChange={setContent(f.key)} />
        ))}

        {/* 수업일지: "해결하지 못한 내용"과 "해결 했던 내용"을 소제목으로 묶는다. */}
        {(kindMeta?.sections || []).map((s) => (
          <section key={s.key} className="journal-group">
            <h3 className="journal-group-title">[{s.title}]</h3>
            {s.hint && <p className="journal-group-hint">{s.hint}</p>}
            {/* 리뷰: "둘 다 써야 하나요?" — 저장 규칙상 두 묶음 모두 선택이다(제목만 필수). */}
            <p className="journal-group-hint fg-group-note">해당하는 내용이 없으면 이 묶음은 비워 두어도 저장돼요.</p>
            {fields.filter((f) => f.section === s.key).map((f) => (
              <Field key={f.key} label={f.label} {...fieldProps(f)}
                value={form.content[f.key] || ""} onChange={setContent(f.key)} />
            ))}
          </section>
        ))}

        {fields.some((f) => f.legacy) && (
          <section className="journal-group">
            <h3 className="journal-group-title">예전 양식으로 쓴 내용</h3>
            <p className="journal-group-hint">
              수업일지 양식이 바뀌기 전에 쓴 칸입니다. 지우지 않고 그대로 보관합니다.
            </p>
            {fields.filter((f) => f.legacy).map((f) => (
              <Field key={f.key} label={f.label} legacy
                value={form.content[f.key] || ""} onChange={setContent(f.key)} />
            ))}
          </section>
        )}
      </article>

      <NcsTags kind={form.kind} title={form.title} content={form.content} />

      <ResumeCategoryPicker
        categories={meta.resume_categories || []}
        selected={resumeTags}
        onToggle={toggleTag} />

      <div className="journal-actions">
        {!locked && (
          <>
            <button className="btn" onClick={runSpellcheck} disabled={checking}>
              {checking ? "살펴보는 중…" : "맞춤법 살펴보기"}
            </button>
            <button className="btn btn-primary" onClick={save} disabled={busy} aria-busy={busy}>
              {busy ? <><span className="spinner" aria-hidden="true" /> 저장하는 중…</> : "저장"}
            </button>
          </>
        )}
        {!isNew && (
          <>
            {!locked && (
              <button className="btn" onClick={submitToTeacher} disabled={busy}>
                {sentAt ? "다시 제출" : "선생님께 제출"}
              </button>
            )}
            <button className="btn" onClick={toggleShare} disabled={shareBusy}>
              {shareToken ? "공유 끊기" : "링크로 공유"}
            </button>
            <div className="spacer" />
            <button className="btn btn-ghost" onClick={remove}>지우기</button>
          </>
        )}
      </div>

      {/* 공유 링크. 로그인 없이 열리므로 어디까지 보이는지 분명히 알려준다. */}
      {shareUrl && (
        <div className="share-box">
          <div className="label">공유 링크</div>
          <p className="meta" style={{ margin: "4px 0 8px" }}>
            이 주소를 아는 사람은 누구나 <b>로그인 없이</b> 이 일지를 읽을 수 있습니다.
            학교·학년·연락처는 보이지 않고, 내용과 이름만 보입니다.
          </p>
          <div className="row" style={{ gap: 8 }}>
            <input className="input" readOnly value={shareUrl} onFocus={(e) => e.target.select()}
              style={{ flex: 1, fontSize: 13 }} />
            <button className="btn btn-sm"
              onClick={() => {
                navigator.clipboard?.writeText(shareUrl);
                setMsg({ type: "ok", text: "주소를 복사했습니다." });
              }}>
              복사
            </button>
          </div>
        </div>
      )}

      {spell && (
        <div className="spell">
          {spell.empty && <p style={{ margin: 0, fontSize: 14 }}>먼저 내용을 적어주세요.</p>}
          {spell.items && spell.items.length === 0 && (
            <p style={{ margin: 0, fontSize: 14 }}>
              고칠 만한 표현을 찾지 못했습니다. 다만 모든 오타를 잡아내지는 못합니다.
            </p>
          )}
          {spell.items && spell.items.length > 0 && (
            <>
              <h4>고쳐 볼 만한 곳 {spell.items.length}군데</h4>
              {spell.items.map((it, i) => (
                <div className="spell-item" key={i}>
                  <span className={`spell-tag ${it.level === "maybe" ? "maybe" : ""}`}>
                    {it.level === "maybe" ? "확인" : "고침"}
                  </span>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <span className="spell-fix">{it.found} → {it.suggest}</span>
                    <span className="spell-why"> · {it.reason}</span>
                    <span className="spell-why" style={{ display: "block", fontSize: 12 }}>
                      {it.fieldLabel}
                    </span>
                  </span>
                </div>
              ))}
              <p style={{ margin: "10px 0 0", fontSize: 12.5, color: "var(--steel-light)", lineHeight: 1.7 }}>
                자주 틀리는 표현만 찾습니다. 고칠지는 직접 정하세요.
                &lsquo;확인&rsquo;은 문맥에 따라 맞을 수도 있는 표현입니다.
              </p>
            </>
          )}
        </div>
      )}

      {!isNew && (
        <p style={{ fontSize: 13, color: "var(--steel)", marginTop: 16, lineHeight: 1.8 }}>
          모아둔 기록을 자기소개서로 옮기려면 <a href="/cover-letters">자기소개서</a>로 가세요.
        </p>
      )}
    </div>
  );
}


/** NCS 직업기초능력 해시태그(2026-10-31).
 *  쓰는 동안 잠깐 멈추면 서버가 글 속 낱말로 다시 계산한다(AI 아님, 저장하지 않음). 저장하면 내 기록 목록에도 붙는다. */
function NcsTags({ kind, title, content }) {
  const [tags, setTags] = useState(null);
  const [open, setOpen] = useState("");
  useEffect(() => {
    const t = setTimeout(() => {
      api.ncsPreview({ kind, title, content }).then(setTags).catch(() => setTags(null));
    }, 700);
    return () => clearTimeout(t);
  }, [kind, title, content]);
  if (!tags) return null;
  return (
    <section className="ncs-box" aria-labelledby="ncs-title">
      <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
        <h2 id="ncs-title" className="resume-cats-title">이 일지에서 보이는 NCS 직업기초능력</h2>
      </div>
      {tags.length === 0 ? (
        <p className="meta" style={{ margin: "4px 0 0", fontSize: 13 }}>
          아직 뚜렷하게 보이는 능력이 없어요. 무엇을 했는지 적으면 자동으로 붙어요(없어도 괜찮아요).
        </p>
      ) : (
        <div className="ncs-tags" style={{ marginTop: 6 }}>
          {tags.map((t) => (
            <button key={t.key} type="button" className={`ncs-tag ncs-tag-btn${open === t.key ? " on" : ""}`}
              aria-expanded={open === t.key} onClick={() => setOpen(open === t.key ? "" : t.key)}>
              {t.hashtag}
            </button>
          ))}
        </div>
      )}
      {open && tags.find((t) => t.key === open)?.evidence && (
        <p className="ncs-evidence">근거: “{tags.find((t) => t.key === open).evidence}”</p>
      )}
      <p className="fg-small">글 속 낱말로 자동 추정한 것이에요. 공식 평가가 아니고, 일지를 고치면 다시 계산돼요.</p>
    </section>
  );
}

/** 자기소개서 항목 카테고리 선택.
 *
 * "이 기록이 나중에 자기소개서의 어느 항목에 쓰이면 좋을까"를 미리 달아 둔다.
 * 여러 개 고를 수 있고, 안 골라도 저장된다. 자기소개서 화면의
 * "이 항목에 쓸 만한 내 기록"은 여기서 고른 일지를 맨 위에 올린다. */
function ResumeCategoryPicker({ categories, selected, onToggle }) {
  if (!categories.length) return null;
  return (
    <section className="resume-cats" aria-labelledby="resume-cats-title">
      <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
        <h2 id="resume-cats-title" className="resume-cats-title">자기소개서 항목 카테고리 선택</h2>
        <span className="meta">{selected.length ? `${selected.length}개 선택` : "선택 안 함"}</span>
      </div>
      <p className="resume-cats-desc">
        나중에 자기소개서를 작성할 때 오늘 작성한 내용이 어느 항목에서 사용되면 좋을지
        선택하여 저장합니다. 여러 개를 고를 수 있습니다.
        {/* 왜 고르는지(첫 이용자 UX 2026-12) */}
        {" "}고른 일지는 <b>자기소개서 재료</b>가 되어, 자기소개서에서 그 항목을 쓸 때 &lsquo;이 항목에 쓸 만한 내 기록&rsquo;에 먼저 나옵니다.
      </p>
      <div className="resume-cats-list">
        {categories.map((c, i) => (
          <label key={c.key} className={`resume-cat${selected.includes(c.key) ? " on" : ""}`}>
            <input type="checkbox" checked={selected.includes(c.key)}
              onChange={() => onToggle(c.key)} />
            <span className="resume-cat-no">{i + 1}</span>
            <span>{c.label}</span>
          </label>
        ))}
      </div>
    </section>
  );
}
