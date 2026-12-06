import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Head, useLoad, useToast } from "../ui.jsx";

// 업종 목록(2026-12-06 대표 결정: 목록에서 고르기)은 서버(/api/s/post-options, app/jobfields.INDUSTRIES)가 원본이라
// 화면에 박아 두지 않는다. 직무는 짧은 글(선택).
const noop = () => Promise.resolve(null);

// ── 회사 이력(현장실습 및 취업한 회사) — 2026-12-06. API: companies [{id,name,start_ym,end_ym(null=현재)}] ──
const NOW = new Date();
const THIS_YM = `${NOW.getFullYear()}-${String(NOW.getMonth() + 1).padStart(2, "0")}`;
const YEARS = [];
for (let y = NOW.getFullYear() + 1; y >= 2015; y--) YEARS.push(y);
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1);
export const MAX_COMPANIES = 10;

export const ymOf = (iso) => (iso && /^\d{4}-\d{2}/.test(iso) ? iso.slice(0, 7) : "");
export const emptyCompany = () => ({ key: Math.random().toString(36).slice(2), id: null, name: "", start_ym: "", end_ym: null });

/** /api/me 의 companies 를 화면 줄로. 새 API 가 아니면(companies 없음) 옛 company 한 칸에서 만든다. */
export function companiesFromMe(me) {
  const list = Array.isArray(me.companies) ? me.companies : me.company
    ? [{ id: null, name: me.company, start_ym: ymOf(me.start_date) || THIS_YM, end_ym: null }] : [];
  // savedBlank: 서버에 시작 연·월이 빈 채로 저장된 줄(옮기기 때 현장실습 시작일이 없던 학생). 서버가 빈 시작을 받으므로
  // 이 줄은 시작을 비운 채로도 저장된다(휴대폰·알림·AI 설정 저장이 막히지 않게). 새로 더한 줄은 시작을 골라야 한다.
  return list.map((c) => ({ key: "c" + (c.id ?? Math.random().toString(36).slice(2)), id: c.id ?? null, name: c.name || "",
    start_ym: c.start_ym || "", end_ym: c.end_ym ?? null, savedBlank: c.id != null && !c.start_ym }));
}

/** 서버(회사 이력 검증, routes_auth.validate_companies)와 같은 순서·같은 문장.
 *  틀리면 { msg: 전체 안내, key: 문제 줄 key, hint: 그 줄에 보일 안내 }, 맞으면 null.
 *  빈 시작은 서버처럼 '가장 이른 달'로 본다(정렬·비교용). */
export function companyProblem(rows) {
  if (!rows.length) return { msg: "회사 이름을 넣어 주세요.", key: null, hint: "" };
  const noName = rows.find((r) => !r.name.trim());
  if (noName) return { msg: "회사 이름을 넣어 주세요.", key: noName.key, hint: "회사 이름을 넣어 주세요." };
  if (rows.length > MAX_COMPANIES) return { msg: "회사는 10곳까지 넣을 수 있어요.", key: null, hint: "" };
  const long = rows.find((r) => r.name.trim().length > 80);
  if (long) return { msg: "회사 이름은 80자까지 쓸 수 있어요.", key: long.key, hint: "회사 이름은 80자까지 쓸 수 있어요." };
  const ok = (ym) => /^\d{4}-(0[1-9]|1[0-2])$/.test(ym || "");
  const badYm = "근무 기간을 다시 확인해 주세요.";
  for (const r of rows) {
    if (!r.start_ym && !r.savedBlank) return { msg: badYm, key: r.key, hint: "이 회사의 시작 연·월을 골라 주세요." };
    if (r.start_ym && !ok(r.start_ym)) return { msg: badYm, key: r.key, hint: "이 회사의 시작 월을 골라 주세요." };
    if (r.end_ym !== null && !ok(r.end_ym)) return { msg: badYm, key: r.key, hint: "이 회사의 끝난 연·월을 골라 주세요(다니는 중이면 '현재')." };
  }
  const back = rows.find((r) => r.end_ym !== null && r.start_ym && r.end_ym < r.start_ym);
  if (back) return { msg: "끝난 달이 시작한 달보다 빨라요.", key: back.key, hint: "끝난 달이 시작한 달보다 빨라요." };
  const prevOpen = "이전 회사의 끝난 달을 먼저 정해 주세요.";
  const open = rows.filter((r) => r.end_ym === null);
  if (open.length > 1) return { msg: prevOpen, key: open[0].key, hint: "'현재'는 한 곳만 둘 수 있어요. 이 회사의 끝난 달을 정해 주세요." };
  if (open.length === 1 && rows.some((r) => (r.start_ym || "") > (open[0].start_ym || ""))) {
    const o = open[0];
    return { msg: prevOpen, key: o.key, hint: o.start_ym
      ? "이 회사보다 늦게 시작한 회사가 있어요. 이 회사의 끝난 달을 정해 주세요."
      : "이 회사의 시작 연·월을 채우거나, 그만둔 회사라면 끝난 달을 정해 주세요." };
  }
  return null;
}
/** 문장만 필요할 때(Join.jsx). 맞으면 "" */
export const checkCompanies = (rows) => companyProblem(rows)?.msg || "";
export const companiesBody = (rows) => rows.map((r) => ({ id: r.id, name: r.name.trim(), start_ym: r.start_ym || null, end_ym: r.end_ym }));

/** 연·월 고르기. allowNow 면 연도 칸 맨 위에 '현재'(value=null) */
function YmPick({ value, onChange, allowNow, label }) {
  const [y, m] = value ? value.split("-") : ["", ""];
  const setY = (ny) => {
    if (ny === "now") return onChange(null);
    onChange(ny ? `${ny}-${m || ""}` : "");
  };
  const setM = (nm) => onChange(y ? `${y}-${nm}` : "");
  const sel = { height: 44, border: "1px solid #DDE1EA", borderRadius: 10, padding: "0 8px", background: "#fff", minWidth: 0 };
  return (
    <span style={{ display: "inline-flex", gap: 4, minWidth: 0 }}>
      <select aria-label={label + " 연도"} style={{ ...sel, flex: "1 1 auto" }} value={value === null ? "now" : y} onChange={(e) => setY(e.target.value)}>
        {allowNow ? <option value="now">현재</option> : <option value="">연도</option>}
        {YEARS.map((x) => <option key={x} value={x}>{x}년</option>)}
      </select>
      {value !== null && (
        <select aria-label={label + " 월"} style={{ ...sel, flex: "0 0 auto" }} value={m} onChange={(e) => setM(e.target.value)} disabled={!y}>
          <option value="">월</option>
          {MONTHS.map((x) => <option key={x} value={String(x).padStart(2, "0")}>{x}월</option>)}
        </select>
      )}
    </span>
  );
}

/** 회사 한 줄: 이름 · 시작 연·월 ~ 끝 연·월(또는 현재) · (두 번째 줄부터) 삭제 */
export function CompanyRow({ row, index, onChange, onRemove, hint, error }) {
  const full = (ym) => /^\d{4}-\d{2}$/.test(ym || "");
  const bad = row.end_ym !== null && full(row.start_ym) && full(row.end_ym) && row.end_ym < row.start_ym;
  const BACK = "끝난 달이 시작한 달보다 빨라요.";
  return (
    <div className="col" style={{ gap: 6, border: `1px solid ${error ? "#E8B48F" : "#EEF0F5"}`, borderRadius: 12, padding: 12 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <input aria-label={`${index + 1}번째 회사 이름`} value={row.name} maxLength={80} placeholder="예) 한빛정밀"
          onChange={(e) => onChange({ ...row, name: e.target.value })}
          style={{ flex: 1, minWidth: 0, height: 44, border: "1px solid #DDE1EA", borderRadius: 10, padding: "0 12px" }} />
        {onRemove && <button type="button" className="chip" onClick={onRemove} aria-label={`${index + 1}번째 회사 지우기`}>삭제</button>}
      </div>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        <YmPick label="시작" value={row.start_ym} onChange={(v) => onChange({ ...row, start_ym: v ?? "" })} />
        <span aria-hidden="true">~</span>
        <YmPick label="끝" allowNow value={row.end_ym} onChange={(v) => onChange({ ...row, end_ym: v })} />
      </div>
      {bad && <p className="small" role="alert" style={{ color: "#A3470C" }}>{BACK}</p>}
      {error && !(bad && error === BACK) && <p className="small" role="alert" style={{ color: "#A3470C", fontWeight: 700 }}>{error}</p>}
      {/* 대표 확인 전 초안 — 옮기기로 시작 연·월이 비어 있는 줄 안내 */}
      {!error && row.savedBlank && !row.start_ym && <p className="small" style={{ color: "#6B7280" }}>시작 연·월이 비어 있어요. 알면 골라 주세요(비워 두어도 저장돼요).</p>}
      {hint &&<p className="small" role="status" style={{ color: "#A3470C", fontWeight: 700 }}>{hint}</p>}
    </div>
  );
}

const lockedStyle = { background: "#F1F2F5", color: "#8A90A0", cursor: "not-allowed" };

export default function MyInfo({ me, onChange }) {
  const toast = useToast();
  const stu = me.role === "student";
  const [opt, optErr] = useLoad(stu ? () => api.get("/s/post-options") : noop, [stu]);
  const INDUSTRIES = opt?.industries || [];
  // 업종·직무는 개인정보 처리방침 개정 시행일(서버 jobfields.opens_on)부터 받는다 — 그 전에는 칸을 보이지 않고 보내지도 않는다.
  const jobOpen = !!opt?.open;
  const JOB_MAX = opt?.job_max || 40;
  const locked = stu && !!me.locked;
  const [f, setF] = useState({ department: me.department || "", class_name: me.class_name, start_date: me.start_date || "",
    industry: me.industry || "", job_role: me.job_role || "",
    phone: me.phone, sms_ok: me.sms_ok, email_ok: me.email_ok, ai_ok: me.ai_ok, cover_ai_ok: !!me.cover_ai_ok });
  const [rows, setRows] = useState(() => { const r = companiesFromMe(me); return r.length ? r : [emptyCompany()]; });
  const hadCompanies = companiesFromMe(me).length > 0;
  const [openHint, setOpenHint] = useState(null); // '현재' 줄 key — 새 회사를 더했을 때 끝 날짜 안내
  const [depts, setDepts] = useState([]);
  const [deptManual, setDeptManual] = useState(false);
  const [err, setErr] = useState("");
  const [rowErr, setRowErr] = useState(null); // { key, hint } — 저장을 막은 회사 줄
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  useEffect(() => {
    if (!stu || !me.joined) return;
    api.get("/departments").then((d) => setDepts(d?.items || [])).catch(() => setDepts([]));
  }, [stu, me.joined]);
  const useList = depts.length > 0 && !deptManual && (!f.department || depts.includes(f.department));

  const Chk = ({ k, children }) => (
    <button type="button" className={"chk" + (f[k] ? " on" : "")} aria-pressed={f[k]} onClick={() => setF({ ...f, [k]: !f[k] })}>
      <span className="box">{f[k] ? "✓" : ""}</span><span>{children}</span>
    </button>
  );

  const addCompany = () => {
    if (rows.length >= MAX_COMPANIES) return;
    const open = rows.find((r) => r.end_ym === null);
    if (open) {
      setOpenHint(open.key);
      toast("이전 회사의 끝난 달을 정해 주세요");
    }
    setRows([...rows, emptyCompany()]);
  };
  const changeRow = (i, r) => {
    setRows(rows.map((x, j) => (j === i ? r : x)));
    if (rowErr && rowErr.key === r.key) setRowErr(null);
    if (openHint === r.key && r.end_ym !== null) setOpenHint(null);
  };
  const removeRow = (i) => {
    if (!window.confirm("이 회사를 목록에서 지울까요? 저장하기를 눌러야 반영돼요.")) return;
    if (rowErr && rowErr.key === rows[i].key) setRowErr(null);
    setRows(rows.filter((_, j) => j !== i));
  };

  const save = async (e) => {
    e.preventDefault();
    setErr("");
    setRowErr(null);
    let body;
    if (stu) {
      const blank = !hadCompanies && rows.length === 1 && !rows[0].name.trim() && !rows[0].start_ym;
      if (!blank && me.joined) {
        const p = companyProblem(rows);
        if (p) {
          const n = p.key ? rows.findIndex((r) => r.key === p.key) + 1 : 0;
          const msg = n ? `${n}번째 회사: ${p.hint || p.msg}` : p.msg;
          setErr(msg); toast(msg);
          if (p.key) setRowErr({ key: p.key, hint: p.hint || p.msg });
          return;
        }
      }
      body = { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok, ai_ok: f.ai_ok };
      if (jobOpen) Object.assign(body, { industry: f.industry, job_role: f.job_role });
      if (!locked) Object.assign(body, { department: f.department, class_name: f.class_name, start_date: f.start_date || null });
      if (!blank && me.joined) body.companies = companiesBody(rows);
      // 자기소개서 AI 동의는 바뀌었을 때만 보낸다(동의·철회 기록이 저장할 때마다 쌓이지 않게).
      if (f.cover_ai_ok !== !!me.cover_ai_ok) body.cover_ai_ok = f.cover_ai_ok;
    } else {
      body = { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok };
    }
    setBusy(true);
    try {
      const m = await api.patch("/me", body);
      onChange(m);
      if (stu) { const r = companiesFromMe(m); setRows(r.length ? r : [emptyCompany()]); setOpenHint(null); }
      toast("저장했어요");
    } catch (x) { setErr(x.message); toast(x.message); } finally { setBusy(false); }
  };
  const logoutAll = async () => {
    if (!window.confirm("모든 기기에서 로그아웃할까요?")) return;
    await api.post("/auth/logout-all");
    window.location.href = "/login";
  };

  const withdraw = async () => {
    const t = window.prompt("탈퇴하면 출근해 기록이 모두 바로 지워져요. 계속하려면 '탈퇴'라고 적어 주세요.");
    if (t === null) return;
    try {
      await api.post("/me/withdraw", { confirm: t.trim() });
      localStorage.clear();
      window.location.href = "/login";
    } catch (x) { toast(x.message); }
  };

  const fieldBox = { flex: "1 1 140px", minWidth: 0 };
  return (
    <>
      <Head title="내 정보" sub={`${me.name} · ${me.email}${me.school ? " · " + me.school.name : ""}`} />
      <form className="card col" style={{ maxWidth: 760, gap: 16 }} onSubmit={save}>
        {stu && <>
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>현장실습 및 취업한 회사 이름</span>
            {/* 대표 확인 전 초안 — 회사 칸 안내 문구 */}
            <p className="small" style={{ lineHeight: 1.6 }}>나와 담당 선생님만 봐요. 고민 게시판 강사님께는 보이지 않아요. 다닌 기간을 연·월로 적고, 지금 다니는 회사는 끝을 '현재'로 두세요.</p>
            {rows.map((r, i) => (
              <CompanyRow key={r.key} row={r} index={i} onChange={(x) => changeRow(i, x)}
                onRemove={i > 0 ? () => removeRow(i) : null}
                error={rowErr && rowErr.key === r.key ? rowErr.hint : ""}
                hint={openHint === r.key && r.end_ym === null ? "새 회사를 더했어요. 이 회사의 끝난 달을 정해 주세요." : ""} />
            ))}
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <button type="button" className="btn ghost" style={{ height: 40 }} onClick={addCompany} disabled={rows.length >= MAX_COMPANIES}>+ 회사 추가</button>
              <span className="small">{rows.length >= MAX_COMPANIES ? "회사는 10곳까지 넣을 수 있어요." : "이직을 할 경우 추가해 주세요."}</span>
            </div>
          </section>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <label className="field" style={fieldBox}><span>학과</span>
              {useList ? (
                <select value={f.department} disabled={locked} style={locked ? lockedStyle : undefined}
                  onChange={(e) => (e.target.value === "__manual" ? setDeptManual(true) : setF({ ...f, department: e.target.value }))}>
                  <option value="">고르기</option>
                  {depts.map((d) => <option key={d} value={d}>{d}</option>)}
                  <option value="__manual">직접 입력</option>
                </select>
              ) : (
                <input value={f.department} maxLength={40} onChange={set("department")} disabled={locked} style={locked ? lockedStyle : undefined} placeholder="예) 전기과" />
              )}
            </label>
            <label className="field" style={fieldBox}><span>반</span>
              <input value={f.class_name} maxLength={20} onChange={set("class_name")} disabled={locked} style={locked ? lockedStyle : undefined} />
            </label>
            <label className="field" style={fieldBox}><span>현장실습 시작일</span>
              <input type="date" value={f.start_date} onChange={set("start_date")} disabled={locked} style={{ minWidth: 0, ...(locked ? lockedStyle : {}) }} />
            </label>
          </div>
          {/* 대표 확인 전 초안 — 졸업 후 잠금 안내 문구 */}
          {locked && <p className="small" role="note" style={{ marginTop: -8, lineHeight: 1.6 }}>🔒 {me.grad_year ? `${me.grad_year}년 1월 1일` : "졸업 연도"}부터는 학과·반·현장실습 시작일을 담당 선생님만 고칠 수 있어요. 바꿀 내용이 있으면 담당 선생님께 말씀해 주세요. 회사와 연락처는 계속 고칠 수 있어요.</p>}
          {jobOpen && <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 160px" }}><span>일하는 곳 업종 (선택)</span>
              <select value={f.industry} onChange={set("industry")}>
                <option value="">고르지 않음</option>
                {INDUSTRIES.map((x) => <option key={x} value={x}>{x}</option>)}
                {f.industry && !INDUSTRIES.includes(f.industry) && <option value={f.industry}>{f.industry}</option>}
              </select>
            </label>
            <label className="field" style={{ flex: "1 1 200px" }}><span>하는 일(직무) (선택)</span>
              <input value={f.job_role} maxLength={JOB_MAX} onChange={set("job_role")} placeholder="예) 생산관리, 전기 설비 점검, 매장 관리" />
            </label>
          </div>}
          {optErr && <p className="small" style={{ marginTop: -8 }}>업종 목록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>}
          {jobOpen && <p className="small" style={{ marginTop: -8 }}>고민 글을 올리면 강사님께 '제조업 / 생산관리'처럼 보여요. 회사 이름은 넣지 마세요(직무는 {JOB_MAX}자까지, 전화번호·이메일은 쓸 수 없어요).</p>}
        </>}
        <section className="col" style={{ gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>알림 받기</span>
          <Chk k="email_ok">메일로 받을게요 ({me.email})</Chk>
          <label className="field"><span>휴대폰 번호</span><input type="tel" value={f.phone} onChange={set("phone")} placeholder="010-0000-0000" /></label>
          <Chk k="sms_ok">문자로도 받을게요</Chk>
          {stu && <p className="small">휴대폰 번호는 담당 선생님도 봐요(급할 때 연락).</p>}
        </section>
        {stu && (
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>AI 첫 답변</span>
            <Chk k="ai_ok">고민 글을 올리면 AI가 먼저 짧게 답해 줘요 — 이름·학교·회사는 가리고 글 내용만 AI 업체(Anthropic)로 보내요. 끄면 강사님 답변만 받아요.</Chk>
          </section>
        )}
        {stu && (
          // 자기소개서 AI 동의(2026-12-06) — 고민 게시판 AI 첫 답변(ai_ok)과 따로. 켜기는 자기소개서 화면의 동의 창에서, 여기서는 보고 끈다.
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>자기소개서 AI</span>
            {f.cover_ai_ok || me.cover_ai_ok ? (
              <Chk k="cover_ai_ok">자기소개서 초안·기록 요약·예상 면접 질문에 AI를 써요 — 이름·학교·회사·연락처는 가리고 고른 기록과 자기소개서 내용만 AI 업체(Anthropic, 미국)로 보내요. 끄면 AI 없이 직접 써요.</Chk>
            ) : (
              <p className="small" style={{ lineHeight: 1.6 }}>동의하지 않았어요. 자기소개서 작성 화면에서 AI 버튼을 누르면 동의 창이 떠요. AI 없이도 직접 쓸 수 있어요.</p>
            )}
            {me.cover_ai_ok && !f.cover_ai_ok && <p className="small" role="status">저장하면 자기소개서 AI 동의가 꺼져요.</p>}
          </section>
        )}
        {err ? <p className="warm" role="alert">{err}</p> : null}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn" disabled={busy}>{busy ? "저장하는 중…" : "저장하기"}</button>
          <button type="button" className="btn ghost" onClick={logoutAll}>모든 기기에서 로그아웃</button>
        </div>
      </form>
      {stu && (
        <section className="card col" style={{ maxWidth: 760, gap: 10 }}>
          <h2>출근해 탈퇴</h2>
          <p className="small" style={{ lineHeight: 1.6 }}>한 주 체크·기록·고민 글이 바로 지워지고 되살릴 수 없어요. 필요한 기록은 먼저 Word로 내려받아 두세요. 우리동네 직업계고 계정(준비해·기록해)은 그대로 남아요.</p>
          <button type="button" className="btn ghost" style={{ alignSelf: "flex-start" }} onClick={withdraw}>탈퇴하기</button>
        </section>
      )}
    </>
  );
}
