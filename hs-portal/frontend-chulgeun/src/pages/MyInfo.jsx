import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Head, useToast } from "../ui.jsx";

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
  return list.map((c) => ({ key: "c" + (c.id ?? Math.random().toString(36).slice(2)), id: c.id ?? null, name: c.name || "", start_ym: c.start_ym || "", end_ym: c.end_ym ?? null }));
}

/** 서버(회사 이력 검증)와 같은 순서·같은 문장. 틀리면 문장, 맞으면 "" */
export function checkCompanies(rows) {
  if (!rows.length || rows.some((r) => !r.name.trim())) return "회사 이름을 넣어 주세요.";
  if (rows.length > MAX_COMPANIES) return "회사는 10곳까지 넣을 수 있어요.";
  if (rows.some((r) => r.name.trim().length > 80)) return "회사 이름은 80자까지 쓸 수 있어요.";
  const ok = (ym) => /^\d{4}-(0[1-9]|1[0-2])$/.test(ym);
  if (rows.some((r) => !ok(r.start_ym) || (r.end_ym !== null && !ok(r.end_ym)))) return "근무 기간을 다시 확인해 주세요.";
  if (rows.some((r) => r.end_ym !== null && r.end_ym < r.start_ym)) return "끝난 달이 시작한 달보다 빨라요.";
  const open = rows.filter((r) => r.end_ym === null);
  if (open.length > 1 || (open.length === 1 && rows.some((r) => r.start_ym > open[0].start_ym))) return "이전 회사의 끝난 달을 먼저 정해 주세요.";
  return "";
}
export const companiesBody = (rows) => rows.map((r) => ({ id: r.id, name: r.name.trim(), start_ym: r.start_ym, end_ym: r.end_ym }));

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
export function CompanyRow({ row, index, onChange, onRemove, hint }) {
  const full = (ym) => /^\d{4}-\d{2}$/.test(ym || "");
  const bad = row.end_ym !== null && full(row.start_ym) && full(row.end_ym) && row.end_ym < row.start_ym;
  return (
    <div className="col" style={{ gap: 6, border: "1px solid #EEF0F5", borderRadius: 12, padding: 12 }}>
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
      {bad && <p className="small" role="alert" style={{ color: "#A3470C" }}>끝난 달이 시작한 달보다 빨라요.</p>}
      {hint && <p className="small" role="status" style={{ color: "#A3470C", fontWeight: 700 }}>{hint}</p>}
    </div>
  );
}

const lockedStyle = { background: "#F1F2F5", color: "#8A90A0", cursor: "not-allowed" };

export default function MyInfo({ me, onChange }) {
  const toast = useToast();
  const stu = me.role === "student";
  const locked = stu && !!me.locked;
  const [f, setF] = useState({ department: me.department || "", class_name: me.class_name, start_date: me.start_date || "",
    phone: me.phone, sms_ok: me.sms_ok, email_ok: me.email_ok, ai_ok: me.ai_ok });
  const [rows, setRows] = useState(() => { const r = companiesFromMe(me); return r.length ? r : [emptyCompany()]; });
  const hadCompanies = companiesFromMe(me).length > 0;
  const [openHint, setOpenHint] = useState(null); // '현재' 줄 key — 새 회사를 더했을 때 끝 날짜 안내
  const [depts, setDepts] = useState([]);
  const [deptManual, setDeptManual] = useState(false);
  const [err, setErr] = useState("");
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
    if (openHint === r.key && r.end_ym !== null) setOpenHint(null);
  };
  const removeRow = (i) => {
    if (!window.confirm("이 회사를 목록에서 지울까요? 저장하기를 눌러야 반영돼요.")) return;
    setRows(rows.filter((_, j) => j !== i));
  };

  const save = async (e) => {
    e.preventDefault();
    setErr("");
    let body;
    if (stu) {
      const blank = !hadCompanies && rows.length === 1 && !rows[0].name.trim() && !rows[0].start_ym;
      if (!blank && me.joined) {
        const msg = checkCompanies(rows);
        if (msg) { setErr(msg); toast(msg); return; }
      }
      body = { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok, ai_ok: f.ai_ok };
      if (!locked) Object.assign(body, { department: f.department, class_name: f.class_name, start_date: f.start_date || null });
      if (!blank && me.joined) body.companies = companiesBody(rows);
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
