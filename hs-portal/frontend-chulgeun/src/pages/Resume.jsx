// 이력관리(2026-12-06): 이력서 + 이직용 자기소개서 13문항. 문항 문구·한도는 서버(/s/resume/meta)에서 받는다.
// 사진·자유 문항·내려받기는 없다. 기록해 일지를 못 불러와도 나머지는 그대로 쓴다.
// API(chulgeun-backend routes_resume.py):
//   GET /s/resume/meta · GET·PUT·DELETE /s/resume · PUT /s/resume/share {shared} · PUT /s/resume/ai-consent {ai_ok}
//   GET /s/resume/sources/chulgeun|diary?category=&limit= · GET·POST /s/resume/cover-letters · GET·PUT·DELETE /s/resume/cover-letters/{id}
//   POST /s/resume/cover-letters/{id}/ai-draft {question_key, chulgeun_record_ids, diary_journal_ids, memo, length}
// 고른 기록은 서버에 저장하지 않는다(AI 초안 재료로만 보냄). 저장 때 마지막으로 받은 updated_at 을 함께 보낸다(덮어쓰기 막기, 409 stale).
// 이력서의 updated_at 은 resume.updated_at, AI 횟수는 meta.ai_quota {used,limit,remaining,resets_at} 를 쓴다.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { Head, Loading, mdDow, shortDate, useLoad, useToast } from "../ui.jsx";

const thisMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};
const ymText = (ym) => (ym ? `${Number(ym.slice(0, 4))}.${ym.slice(5, 7)}` : "");
const period = (s, e, now = "지금까지") => [ymText(s), e ? ymText(e) : s ? now : ""].filter(Boolean).join(" ~ ");
const staleMsg = (x) => (x.status === 409 ? `${x.message} 화면을 새로고침한 뒤 다시 저장해 주세요.` : x.message);

// 이력서 목록 칸(서버 LISTS 와 같은 키·줄 수). [키, 이름, 종류, 글자 수/선택지, 예시]. 종류 month 의 end 는 비우면 null(지금까지).
export const RESUME_LISTS = [
  { key: "educations", title: "학력", add: "학력 더하기", max: 10,
    empty: { school: "", major: "", start: "", end: "", status: "재학" },
    fields: [["school", "학교", "text", 60, "예) ○○고등학교"], ["major", "학과", "text", 60, "예) 전기과"],
      ["start", "입학", "month"], ["end", "졸업 (비우면 재학 중)", "month"], ["status", "상태", "select", ["재학", "졸업예정", "졸업"]]] },
  { key: "careers", title: "현장실습·근무 경력", add: "경력 더하기", max: 20,
    empty: { company: "", role: "", start: "", end: "", duties: "" },
    fields: [["company", "회사", "text", 60, "예) ○○전기"], ["role", "맡은 일·직무", "text", 60, "예) 배전반 조립 보조"],
      ["start", "시작", "month"], ["end", "끝 (비우면 지금까지)", "month"], ["duties", "한 일", "area", 1000, "예) 배전반 배선 작업을 돕고, 작업 전 안전 점검표를 맡아 적었어요."]] },
  { key: "certificates", title: "자격증", add: "자격증 더하기", max: 30,
    empty: { name: "", issuer: "", acquired: "" },
    fields: [["name", "자격증 이름", "text", 60, "예) 전기기능사"], ["issuer", "발급 기관", "text", 60, "예) 한국산업인력공단"], ["acquired", "딴 달", "month"]] },
  { key: "activities", title: "수상·활동", add: "수상·활동 더하기", max: 20,
    empty: { title: "", org: "", start: "", end: "", detail: "" },
    fields: [["title", "수상·활동 이름", "text", 60, "예) 교내 기능경기대회 은상"], ["org", "주관·기관", "text", 60, "예) ○○고등학교"],
      ["start", "시작", "month"], ["end", "끝 (비우면 지금까지)", "month"], ["detail", "내용", "area", 1000, "예) 배선 과제를 3시간 안에 마쳤어요."]] },
];
const SINGLE_KEYS = ["name", "phone", "email", "headline", "intro"];

function fromServer(r) {
  const out = {};
  for (const k of SINGLE_KEYS) out[k] = r?.[k] || "";
  out.skills = (r?.skills || []).join(", ");
  for (const L of RESUME_LISTS) {
    out[L.key] = (r?.[L.key] || []).map((row) => {
      const x = { ...L.empty };
      for (const [k] of L.fields) x[k] = row[k] ?? "";
      return x;
    });
  }
  return out;
}

function toServer(f) {
  const out = {};
  for (const k of SINGLE_KEYS) out[k] = f[k].trim();
  out.skills = [...new Set(f.skills.split(/[,，\n]/).map((s) => s.trim()).filter(Boolean))];
  for (const L of RESUME_LISTS) {
    out[L.key] = f[L.key]
      // 아무것도 안 적은 줄은 보내지 않는다(학력의 '상태'는 기본값이라 빼고 본다)
      .filter((row) => L.fields.some(([k, , t]) => t !== "select" && String(row[k] || "").trim()))
      .map((row) => {
        const x = {};
        for (const [k, , t] of L.fields) {
          const v = typeof row[k] === "string" ? row[k].trim() : row[k];
          x[k] = t === "month" && k === "end" ? (v || null) : v;
        }
        return x;
      });
  }
  return out;
}

/** '선생님께 보이기' 스위치 */
export function ShareSwitch({ on, busy, onChange, label = "선생님께 보이기" }) {
  return (
    <button type="button" className={"sw" + (on ? " on" : "")} role="switch" aria-checked={on} disabled={busy} onClick={() => onChange(!on)}>
      <span className="sw-track" aria-hidden="true"><span className="sw-knob" /></span>
      <span>{label} · <b>{on ? "켜짐" : "꺼짐"}</b></span>
    </button>
  );
}

/** 학생이 받은 선생님 코멘트(읽기만) */
function GotComments({ list, title = "담당 선생님 코멘트" }) {
  if (!list?.length) return null;
  return (
    <section className="tcm col">
      <h3 style={{ margin: 0, fontSize: 15 }}>{title} {list.length}개</h3>
      {list.map((c) => (
        <div key={c.id} className="tcm-item">
          <div className="tcm-meta"><span className="tcm-tag">담당 선생님</span><b>{c.teacher_name}</b>
            <span className="small">{shortDate(c.created_at)}{c.updated_at && c.updated_at !== c.created_at ? " · 고침" : ""}</span></div>
          <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{c.body}</p>
        </div>
      ))}
    </section>
  );
}

/** 보이기 설정(처음에는 꺼짐) */
function ShareCard({ on, busy, onChange, what }) {
  return (
    <section className="card col" style={{ gap: 10 }}>
      <ShareSwitch on={on} busy={busy} onChange={onChange} />
      <p className="small" style={{ lineHeight: 1.6 }}>켜면 우리 학교 담당 선생님이 내 {what}를 보고 코멘트를 남길 수 있어요(고칠 수는 없어요). 처음에는 꺼져 있고, 끄면 바로 안 보여요.</p>
    </section>
  );
}

function RowList({ L, rows, onChange }) {
  const set = (i, k, v) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const del = (i) => onChange(rows.filter((_, j) => j !== i));
  return (
    <section className="card col" style={{ gap: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <h2>{L.title}</h2><span className="small">{rows.length} / {L.max}줄</span>
      </div>
      {rows.length === 0 && <p className="small">아직 적은 {L.title} 줄이 없어요.</p>}
      {rows.map((r, i) => (
        <div key={i} className="rs-row">
          <div className="rs-grid">
            {L.fields.map(([k, label, t, a, ph]) => (
              <label key={k} className={"field" + (t === "area" ? " rs-full" : "")}><span>{label}</span>
                {t === "month" ? <input type="month" value={r[k] || ""} max={thisMonth()} onChange={(e) => set(i, k, e.target.value)} />
                  : t === "select" ? <select value={r[k]} onChange={(e) => set(i, k, e.target.value)}>{a.map((o) => <option key={o}>{o}</option>)}</select>
                  : t === "area" ? <textarea rows={3} maxLength={a} placeholder={ph} value={r[k] || ""} onChange={(e) => set(i, k, e.target.value)} />
                  : <input type="text" maxLength={a} placeholder={ph} value={r[k] || ""} onChange={(e) => set(i, k, e.target.value)} />}
              </label>
            ))}
          </div>
          <button type="button" className="chip" style={{ alignSelf: "flex-end" }} onClick={() => del(i)} aria-label={`${L.title} ${i + 1}번째 줄 지우기`}>이 줄 지우기</button>
        </div>
      ))}
      <button type="button" className="btn line" style={{ alignSelf: "flex-start", height: 40 }} disabled={rows.length >= L.max}
        onClick={() => onChange([...rows, { ...L.empty }])}>+ {L.add}</button>
    </section>
  );
}

// ════════════ 이력서 ════════════
function ResumeTab() {
  const toast = useToast();
  const [data, err, , setData] = useLoad(() => api.get("/s/resume"));
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const [shareBusy, setShareBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { if (data && !f) setF(fromServer(data.resume)); }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data || !f) return <Loading error={err} />;

  const up = (patch) => { setF({ ...f, ...patch }); setDirty(true); };
  const companies = data.company_history || [];
  const importCompanies = () => {
    const have = new Set(f.careers.map((c) => c.company.trim()));
    const add = companies.filter((c) => c.name && !have.has(c.name))
      .map((c) => ({ company: c.name, role: "", start: c.start_ym || "", end: c.end_ym || "", duties: "" }));
    if (!add.length) { toast("더 넣을 회사 이력이 없어요."); return; }
    up({ careers: [...f.careers, ...add].slice(0, 20) });
    toast(`회사 ${add.length}곳을 경력 칸에 넣었어요. 저장해야 남아요.`);
  };
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.put("/s/resume", { ...toServer(f), updated_at: data.resume?.updated_at ?? null });
      setData(r); setF(fromServer(r.resume)); setDirty(false);
      toast("이력서를 저장했어요");
    } catch (x) { toast(staleMsg(x)); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!window.confirm("이력서에 적은 내용을 모두 지울까요? 받은 코멘트도 함께 지워지고 되돌릴 수 없어요.")) return;
    try {
      await api.del("/s/resume");
      const r = await api.get("/s/resume");
      setData(r); setF(fromServer(r.resume)); setDirty(false);
      toast("이력서를 지웠어요");
    } catch (x) { toast(x.message); }
  };
  const share = async (on) => {
    setShareBusy(true);
    try {
      const r = await api.put("/s/resume/share", { shared: on });
      setData({ ...data, shared: !!r.shared });
      toast(r.shared ? "담당 선생님이 내 이력서를 볼 수 있어요" : "이제 이력서는 나만 봐요");
    } catch (x) { toast(x.message); } finally { setShareBusy(false); }
  };

  return (
    <>
      <ShareCard on={!!data.shared} busy={shareBusy} onChange={share} what="이력서" />
      <GotComments list={data.comments} title="이력서 코멘트" />
      <section className="card col" style={{ gap: 14 }}>
        <h2>나를 소개해요</h2>
        <div className="rs-grid">
          <label className="field"><span>이름</span>
            <input type="text" maxLength={60} value={f.name} onChange={(e) => up({ name: e.target.value })} />
          </label>
          <label className="field"><span>연락처</span>
            <input type="tel" maxLength={20} value={f.phone} onChange={(e) => up({ phone: e.target.value })} placeholder="010-0000-0000" />
          </label>
          <label className="field"><span>이메일</span>
            <input type="email" maxLength={120} value={f.email} onChange={(e) => up({ email: e.target.value })} />
          </label>
        </div>
        <p className="small">이름·연락처·이메일은 내 계정 값으로 미리 채워져 있어요. 이력서에서만 바뀌어요. 주소·사진은 적지 않아요.</p>
        <label className="field"><span>한 줄 소개 (선택)</span>
          <input type="text" maxLength={100} value={f.headline} onChange={(e) => up({ headline: e.target.value })} placeholder="예) 꼼꼼하게 확인하는 전기 설비 2년 차" />
        </label>
        <label className="field"><span>간단한 자기소개 <span className="small">({f.intro.length} / 1000자)</span></span>
          <textarea rows={3} maxLength={1000} value={f.intro} onChange={(e) => up({ intro: e.target.value })} placeholder="예) 현장실습에서 배전반 조립을 도우며 꼼꼼하게 확인하는 습관을 길렀어요." />
        </label>
      </section>
      {RESUME_LISTS.map((L) => (
        <div key={L.key} className="col" style={{ gap: 8 }}>
          {L.key === "careers" && companies.length > 0 && (
            <div className="memo" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <span>내 정보의 회사 이력 {companies.length}곳: {companies.map((c) => `${c.name}(${period(c.start_ym, c.end_ym)})`).join(", ")}</span>
              <button type="button" className="chip" onClick={importCompanies}>회사 이력 넣기</button>
            </div>
          )}
          <RowList L={L} rows={f[L.key]} onChange={(rows) => up({ [L.key]: rows })} />
        </div>
      ))}
      <section className="card col" style={{ gap: 12 }}>
        <h2>보유 기술</h2>
        <label className="field"><span>할 줄 아는 기술·도구 <span className="small">(쉼표로 나눠 30개까지)</span></span>
          <textarea rows={2} maxLength={1300} value={f.skills} onChange={(e) => up({ skills: e.target.value })} placeholder="예) 전기 배선, 엑셀, CAD, 지게차 운전" />
        </label>
      </section>
      <div className="rs-save">
        <button className="btn" disabled={busy} onClick={save}>{busy ? "저장하는 중…" : "이력서 저장하기"}</button>
        <span className="small">{dirty ? "저장해야 바뀌어요" : data.resume?.updated_at ? `마지막 저장 ${shortDate(data.resume.updated_at)}` : "아직 저장 전이에요"}</span>
        {data.resume?.updated_at && <button className="btn ghost" style={{ marginLeft: "auto" }} onClick={remove}>이력서 모두 지우기</button>}
      </div>
    </>
  );
}

// ════════════ 자기소개서 ════════════
const recText = (r) => Object.entries(r.content || {}).filter(([, v]) => v && String(v).trim())
  .map(([k, v]) => `${r.content_labels?.[k] || k}: ${v}`).join(" / ");

/** 문항 하나에 쓸 만한 내 기록(출근해·기록해). 체크하면 AI 초안 재료(각각 picked_max 개까지), '답에 옮겨 적기'로 답 칸에 붙인다. */
function Sources({ q, meta, picked, setPicked, onAppend }) {
  const max = meta.limits?.picked_max || 5;
  const diaryOn = !!meta.diary_link?.available;
  const [ch, setCh] = useState(null);
  const [chErr, setChErr] = useState("");
  const [di, setDi] = useState(null);
  const [diErr, setDiErr] = useState("");
  // 지원동기·입사 후 목표처럼 거를 항목이 없는 문항은 최근 기록을 보여 준다
  const category = q.has_sources ? q.key : "";
  useEffect(() => {
    let alive = true;
    setCh(null); setChErr(""); setDi(null); setDiErr("");
    api.get("/s/resume/sources/chulgeun", { category, limit: 30 })
      .then((d) => alive && setCh(d?.items || [])).catch((x) => alive && setChErr(x.message));
    if (diaryOn) {
      api.get("/s/resume/sources/diary", { category, limit: 30 })
        .then((d) => alive && setDi(d || { linked: false, items: [] }))
        .catch((x) => alive && setDiErr(x.message || "지금은 기록해 일지를 불러올 수 없어요."));
    }
    return () => { alive = false; };
  }, [category, diaryOn]);

  const toggle = (src, id) => {
    const cur = picked[src];
    setPicked({ ...picked, [src]: cur.includes(id) ? cur.filter((x) => x !== id) : cur.length < max ? [...cur, id] : cur });
  };
  const list = (items, src, from) => items.map((r) => {
    const on = picked[src].includes(r.id);
    return (
      <div key={src + r.id} className={"rs-src" + (on ? " on" : "")}>
        <label style={{ display: "flex", gap: 8, alignItems: "flex-start", cursor: "pointer" }}>
          <input type="checkbox" checked={on} disabled={!on && picked[src].length >= max} onChange={() => toggle(src, r.id)} />
          <span className="col" style={{ gap: 2 }}>
            <span className="small">{from} · {r.kind_label} · {mdDow(r.entry_date)}{category && (r.resume_categories || []).includes(category) ? " · 이 문항으로 고른 기록" : ""}</span>
            <b style={{ fontSize: 14 }}>{r.title || "(제목 없음)"}</b>
            <span className="mylist-sub">{recText(r)}</span>
          </span>
        </label>
        <button type="button" className="chip" style={{ alignSelf: "flex-start" }} onClick={() => onAppend(recText(r))}>답에 옮겨 적기</button>
      </div>
    );
  });

  return (
    <div className="col" style={{ gap: 8 }}>
      <span style={{ fontSize: 14, fontWeight: 700 }}>쓸 만한 내 기록 <span className="small">(출근해 {picked.chulgeun.length}개 · 기록해 {picked.diary.length}개 고름)</span></span>
      <p className="small" style={{ lineHeight: 1.6 }}>
        {q.has_sources ? "일지를 쓸 때 이 문항(자기소개서 항목 카테고리)으로 고른 기록이 나와요. " : "최근 기록부터 나와요. "}
        체크하면 AI 초안 재료가 되고(출근해·기록해 각각 {max}개까지), '답에 옮겨 적기'를 누르면 답 칸 끝에 붙어요. 고른 것은 저장되지 않아요.
      </p>
      {chErr ? <p className="small" role="alert">{chErr}</p> : !ch ? <p className="small">출근해 기록을 불러오는 중이에요…</p>
        : ch.length ? list(ch, "chulgeun", "출근해") : <p className="small">불러올 출근해 기록이 없어요. 업무일지·자기개발일지를 쓸 때 '자기소개서 항목 카테고리'를 골라 두면 여기에 모여요.</p>}
      {!diaryOn ? <p className="small">기록해 일지는 지금 불러올 수 없어요. 출근해 기록만으로 써 주세요.</p>
        : diErr ? <p className="small" role="alert">{diErr} 출근해 기록과 답 쓰기는 그대로 돼요.</p>
        : !di ? <p className="small">기록해 일지를 불러오는 중이에요…</p>
        : !di.linked ? <p className="small">연결된 기록해 계정이 없어요. 기록해를 쓰지 않았다면 출근해 기록만으로 쓰면 돼요.</p>
        : (di.items || []).length ? list(di.items, "diary", "기록해") : <p className="small">불러올 기록해 일지가 없어요.</p>}
    </div>
  );
}

/** AI 초안: 동의 전에는 동의 안내, 하루 횟수 안내 */
function AiDraft({ lid, q, meta, setMeta, picked, onUse }) {
  const toast = useToast();
  const [memo, setMemo] = useState("");
  const [len, setLen] = useState(800);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [limitMsg, setLimitMsg] = useState("");
  const ai = meta.ai || {};
  const quota = meta.ai_quota || {};
  const perDay = quota.limit || meta.limits?.ai_drafts_per_day || 10;
  const left = Math.max(0, quota.remaining ?? perDay - (quota.used || 0));
  const setQuota = (qt) => setMeta((m) => ({ ...m, ai_quota: { ...m.ai_quota, ...qt } }));
  useEffect(() => { setDraft(""); setMemo(""); }, [q.key]);

  const consent = async (agree) => {
    setBusy(true);
    try {
      const r = await api.put("/s/resume/ai-consent", { ai_ok: agree });
      setMeta((m) => ({ ...m, ai: { ...m.ai, consented: !!r.consented, consented_at: r.consented_at } }));
      toast(r.consented ? "AI 이용에 동의했어요" : "AI 이용 동의를 거두었어요");
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const run = async () => {
    setBusy(true);
    try {
      const r = await api.ai(`/s/resume/cover-letters/${lid}/ai-draft`, {
        question_key: q.key, chulgeun_record_ids: picked.chulgeun, diary_journal_ids: picked.diary, memo: memo.trim(), length: len });
      setDraft(r.draft || ""); setLimitMsg("");
      if (r.ai_quota) setQuota(r.ai_quota);
    } catch (x) {
      const code = x.code || x.data?.code;
      if (x.data?.ai_quota) setQuota(x.data.ai_quota);
      if (code === "ai_limit" || x.status === 429) { setLimitMsg(x.message); setQuota({ remaining: 0 }); }
      else if (code === "ai_consent_required") setMeta((m) => ({ ...m, ai: { ...m.ai, consented: false } }));
      else if (code === "ai_unavailable" && !x.data?.ai_quota) setMeta((m) => ({ ...m, ai: { ...m.ai, available: false } }));
      toast(x.message);
    } finally { setBusy(false); }
  };

  if (!ai.available) return <p className="small">지금은 AI 초안을 쓸 수 없어요. 기록을 보며 직접 써 주세요.</p>;
  if (!ai.consented) {
    return (
      <div className="warm col" style={{ gap: 8 }}>
        <b>AI 초안을 쓰려면 먼저 동의해 주세요</b>
        <span>AI 초안을 만들 때 고른 기록과 메모, 문항이 AI 업체로 보내져요. 이름·학교·회사 이름은 가린 뒤 보내요. 동의하지 않아도 이력서·자기소개서는 그대로 쓸 수 있고, 동의는 언제든 거둘 수 있어요. (고민 게시판의 AI 동의와는 따로예요.)</span>
        <span className="small">AI 초안은 하루 {perDay}번까지 만들 수 있어요(밤 12시에 다시 채워져요). 오늘 {left}번 남았어요.</span>
        <button className="btn" style={{ alignSelf: "flex-start", height: 40 }} disabled={busy} onClick={() => consent(true)}>동의하고 AI 초안 쓰기</button>
      </div>
    );
  }
  const nothing = !picked.chulgeun.length && !picked.diary.length && !memo.trim();
  return (
    <div className="col" style={{ gap: 8 }}>
      <span style={{ fontSize: 14, fontWeight: 700 }}>AI 초안</span>
      <label className="field"><span>AI에게 알려 줄 메모 (선택)</span>
        <textarea rows={2} maxLength={500} value={memo} onChange={(e) => setMemo(e.target.value)} placeholder="예) 야간 근무 때 설비 고장을 먼저 발견해 보고한 일을 넣고 싶어요" />
      </label>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <span className="small">길이</span>
        {[500, 800, 1000].map((n) => (
          <button key={n} type="button" className={"chip" + (len === n ? " on" : "")} aria-pressed={len === n} onClick={() => setLen(n)}>{n}자쯤</button>
        ))}
      </div>
      {left === 0
        ? <p className="warm" role="alert" style={{ margin: 0 }}>{limitMsg || `오늘 AI 초안은 ${perDay}번까지 쓸 수 있어요. 내일 다시 써 주세요.`} 그동안 직접 쓴 답은 그대로 저장돼요.</p>
        : (
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn line" style={{ height: 40 }} disabled={busy || nothing} onClick={run}>{busy ? "만드는 중…" : "AI 초안 만들기"}</button>
            <span className="small">{nothing ? "위에서 기록을 고르거나 메모를 적어 주세요 · " : ""}오늘 {left}번 남았어요(하루 {perDay}번)</span>
          </div>
        )}
      {draft && (
        <section style={{ background: "#EEF2FF", borderRadius: 16, padding: "16px 20px" }} className="col">
          <span style={{ fontSize: 13, fontWeight: 700, color: "#1A3FA8" }}>AI 초안 · 아직 저장 안 됨</span>
          <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{draft}</p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn" style={{ height: 40 }} onClick={() => { onUse(draft); setDraft(""); }}>답 칸에 넣기</button>
            <button className="btn ghost" style={{ height: 40 }} onClick={() => setDraft("")}>버리기</button>
          </div>
          <span className="small">AI 초안은 내 경험에 맞게 꼭 고쳐 쓰세요. 넣은 뒤 '이 문항 저장하기'를 눌러야 남아요.</span>
        </section>
      )}
      <button type="button" className="chip" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => { if (window.confirm("AI 이용 동의를 거둘까요? 거두면 AI 초안을 쓸 수 없어요.")) consent(false); }}>AI 이용 동의 거두기</button>
    </div>
  );
}

/** 자기소개서 문항 하나: 답 칸 + 쓸 만한 내 기록 + AI 초안 + 받은 코멘트. 문항마다 저장한다. */
function Question({ q, no, meta, setMeta, letter, saveAnswer, comments }) {
  const max = q.max_chars || meta.limits?.answer_max || 2000;
  const saved = letter.answers?.[q.key] || "";
  const [body, setBody] = useState(saved);
  const [picked, setPicked] = useState({ chulgeun: [], diary: [] });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const dirty = body.trim() !== saved;
  const npick = picked.chulgeun.length + picked.diary.length;
  const save = async () => {
    setBusy(true);
    const ok = await saveAnswer(q.key, body.trim(), `${no}번 문항을 저장했어요`);
    if (ok) setBody(body.trim());
    setBusy(false);
  };
  return (
    <section className="card col" style={{ gap: 10 }}>
      <label className="field"><span><span className="resume-cat-no rs-no">{no}</span> {q.label}</span>
        <textarea rows={6} maxLength={max} value={body} onChange={(e) => setBody(e.target.value)} />
      </label>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className={"chip" + (open ? " on" : "")} aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "기록·AI 초안 닫기" : `쓸 만한 내 기록 · AI 초안${npick ? ` (${npick}개 고름)` : ""}`}
        </button>
        <span className="small">{body.length} / {max}자</span>
      </div>
      {open && (
        <div className="rs-help col">
          <Sources q={q} meta={meta} picked={picked} setPicked={setPicked}
            onAppend={(t) => setBody(((body.trim() ? body.trimEnd() + "\n" : "") + t).slice(0, max))} />
          <AiDraft lid={letter.id} q={q} meta={meta} setMeta={setMeta} picked={picked} onUse={(t) => setBody(t.slice(0, max))} />
        </div>
      )}
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn" style={{ height: 40 }} disabled={busy || !dirty} onClick={save}>{busy ? "저장하는 중…" : "이 문항 저장하기"}</button>
        <span className="small">{dirty ? "저장해야 바뀌어요" : saved ? "저장됨" : "아직 안 썼어요"}</span>
      </div>
      <GotComments list={comments} title="이 문항 코멘트" />
    </section>
  );
}

/** 자기소개서 한 편 */
function Letter({ lid, meta, setMeta, onChanged, onDeleted }) {
  const toast = useToast();
  const [L, err, , setL] = useLoad(() => api.get(`/s/resume/cover-letters/${lid}`), [lid]);
  const [head, setHead] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (L) setHead({ title: L.title, target_company: L.target_company || "" }); }, [L?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!L || L.id !== lid || !head) return <Loading error={err} />;

  const put = async (body, msg) => {
    try {
      // 보이기만 바꿀 때는 updated_at 을 보내지 않는다(서버도 검사·변경하지 않음)
      const send = "shared" in body ? body : { ...body, updated_at: L.updated_at };
      const r = await api.put(`/s/resume/cover-letters/${lid}`, send);
      setL(r); onChanged(r); if (msg) toast(msg);
      return true;
    } catch (x) { toast(staleMsg(x)); return false; }
  };
  // answers 는 통째로 바꾸는 API 라, 저장된 답에 이 문항만 바꿔 보낸다(다른 문항의 저장 전 글은 건드리지 않음)
  const saveAnswer = (k, text, msg) => put({ answers: { ...(L.answers || {}), [k]: text } }, msg);
  const share = async (on) => {
    setBusy(true);
    await put({ shared: on }, on ? "담당 선생님이 이 자기소개서를 볼 수 있어요" : "이제 이 자기소개서는 나만 봐요");
    setBusy(false);
  };
  const remove = async () => {
    if (!window.confirm(`'${L.title}' 자기소개서를 지울까요? 받은 코멘트도 함께 지워지고 되돌릴 수 없어요.`)) return;
    try { await api.del(`/s/resume/cover-letters/${lid}`); toast("자기소개서를 지웠어요"); onDeleted(lid); } catch (x) { toast(x.message); }
  };
  const qs = meta.questions || [];
  const filled = qs.filter((q) => (L.answers?.[q.key] || "").trim()).length;
  const headDirty = head.title.trim() !== L.title || head.target_company.trim() !== (L.target_company || "");
  const comments = L.comments || [];

  return (
    <>
      <ShareCard on={!!L.shared} busy={busy} onChange={share} what="자기소개서" />
      <GotComments list={comments.filter((c) => !c.question_key)} title="이 자기소개서 코멘트" />
      <section className="card col" style={{ gap: 12 }}>
        <div className="rs-grid">
          <label className="field"><span>제목</span>
            <input type="text" maxLength={60} value={head.title} onChange={(e) => setHead({ ...head, title: e.target.value })} />
          </label>
          <label className="field"><span>지원할 회사 (선택)</span>
            <input type="text" maxLength={60} value={head.target_company} onChange={(e) => setHead({ ...head, target_company: e.target.value })} placeholder="예) ○○전력" />
          </label>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn line" style={{ height: 40 }} disabled={!headDirty || !head.title.trim()}
            onClick={() => put({ title: head.title.trim(), target_company: head.target_company.trim() }, "제목을 저장했어요")}>제목 저장하기</button>
          <span className="small">{filled} / {qs.length}문항 썼어요 · 마지막 저장 {shortDate(L.updated_at)}</span>
          <button className="btn ghost" style={{ height: 40, marginLeft: "auto" }} onClick={remove}>이 자기소개서 지우기</button>
        </div>
        <p className="small" style={{ lineHeight: 1.6 }}>문항마다 '이 문항 저장하기'를 눌러야 남아요. 문항 아래 버튼을 누르면 내 일지에서 쓸 만한 기록을 골라 볼 수 있어요.</p>
      </section>
      {qs.map((q, i) => (
        <Question key={lid + q.key} q={q} no={i + 1} meta={meta} setMeta={setMeta} letter={L} saveAnswer={saveAnswer}
          comments={comments.filter((c) => c.question_key === q.key)} />
      ))}
    </>
  );
}

function LetterTab({ meta, setMeta }) {
  const toast = useToast();
  const [list, err, reload, setList] = useLoad(() => api.get("/s/resume/cover-letters"));
  const [sel, setSel] = useState(null);
  const [nw, setNw] = useState(null);   // 새로 만들기 칸 {title, target_company}
  const [busy, setBusy] = useState(false);
  const items = list?.items || [];
  useEffect(() => { if (list && !sel && items.length) setSel(items[0].id); }, [list]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!list) return <Loading error={err} />;
  const max = list.max || meta.limits?.cover_letters_max || 20;

  const create = async () => {
    setBusy(true);
    try {
      const r = await api.post("/s/resume/cover-letters", { title: nw.title.trim(), target_company: nw.target_company.trim() });
      setNw(null); toast("자기소개서를 만들었어요");
      setList({ ...list, items: [{ id: r.id, title: r.title, target_company: r.target_company, filled: 0, shared: false, updated_at: r.updated_at, comment_count: 0 }, ...items] });
      setSel(r.id);
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const changed = (r) => setList({ ...list, items: items.map((x) => (x.id === r.id
    ? { ...x, title: r.title, target_company: r.target_company, shared: r.shared, updated_at: r.updated_at, filled: Object.values(r.answers || {}).filter((v) => String(v || "").trim()).length }
    : x)) });
  const deleted = (id) => { setSel(null); setList({ ...list, items: items.filter((x) => x.id !== id) }); reload(); };

  return (
    <>
      <section className="card col" style={{ gap: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <h2>이직용 자기소개서 <span className="small">({items.length} / {max}편)</span></h2>
          {!nw && <button className="btn line" style={{ height: 40 }} disabled={items.length >= max} onClick={() => setNw({ title: "", target_company: "" })}>+ 새 자기소개서</button>}
        </div>
        <p className="small" style={{ lineHeight: 1.6 }}>지원하는 회사마다 한 편씩 만들 수 있어요. 문항은 {meta.questions?.length || 13}개로 정해져 있어요.</p>
        {/* 먼저 나온 '자기소개서 작성 (이직용)' 화면(/cover-letters)은 메뉴에서 빼고 이력관리 안에서 연다(2026-12-06 대표 결정: 자기소개서는 이력관리 안). 거기서 쓴 글·내려받기·면접 질문은 그대로. */}
        <p className="small" style={{ lineHeight: 1.6 }}>
          기록을 골라 처음부터 함께 쓰거나 내려받기·면접 질문이 필요하면 <Link to="/cover-letters">자기소개서 작성 (이직용) 화면</Link>을 열어요. 거기서 쓴 글은 이 목록과 따로 저장돼요.
        </p>
        {nw && (
          <div className="rs-row">
            <div className="rs-grid">
              <label className="field"><span>제목</span>
                <input type="text" maxLength={60} autoFocus value={nw.title} onChange={(e) => setNw({ ...nw, title: e.target.value })} placeholder="예) ○○전력 설비직 지원" />
              </label>
              <label className="field"><span>지원할 회사 (선택)</span>
                <input type="text" maxLength={60} value={nw.target_company} onChange={(e) => setNw({ ...nw, target_company: e.target.value })} />
              </label>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" style={{ height: 40 }} disabled={busy || !nw.title.trim()} onClick={create}>{busy ? "만드는 중…" : "만들기"}</button>
              <button className="btn ghost" style={{ height: 40 }} onClick={() => setNw(null)}>취소</button>
            </div>
          </div>
        )}
        {items.length > 0 && (
          <div className="tabs">
            {items.map((x) => (
              <button key={x.id} className={"chip" + (sel === x.id ? " on" : "")} aria-pressed={sel === x.id} onClick={() => setSel(x.id)}>
                {x.title}{x.shared ? " · 선생님께 보임" : ""}{x.comment_count ? ` · 코멘트 ${x.comment_count}` : ""}
              </button>
            ))}
          </div>
        )}
        {!items.length && !nw && <p className="small">아직 만든 자기소개서가 없어요. '+ 새 자기소개서'를 눌러 시작해 보세요.</p>}
      </section>
      {sel && <Letter lid={sel} meta={meta} setMeta={setMeta} onChanged={changed} onDeleted={deleted} />}
    </>
  );
}

export default function Resume() {
  const [meta, metaErr, , setMeta] = useLoad(() => api.get("/s/resume/meta"));
  const [tab, setTab] = useState(() => (new URLSearchParams(window.location.search).get("t") === "letter" ? "letter" : "resume"));
  if (!meta) return <Loading error={metaErr} />;
  return (
    <>
      <Head title="이력관리" sub="이력서와 자기소개서를 여기서 쓰고 고쳐요. 쓴 내용은 나만 보고, '선생님께 보이기'를 켜면 담당 선생님도 봐요." />
      <div className="tabs" role="tablist">
        <button className={"tab" + (tab === "resume" ? " on" : "")} role="tab" aria-selected={tab === "resume"} onClick={() => setTab("resume")}>이력서</button>
        <button className={"tab" + (tab === "letter" ? " on" : "")} role="tab" aria-selected={tab === "letter"} onClick={() => setTab("letter")}>자기소개서</button>
      </div>
      {tab === "resume" ? <ResumeTab /> : <LetterTab meta={meta} setMeta={setMeta} />}
      <div className="warm">회사 기밀(도면, 고객사 이름, 단가 등)과 주민등록번호는 쓰지 마세요.</div>
    </>
  );
}
