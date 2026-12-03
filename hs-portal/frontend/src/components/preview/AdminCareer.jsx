// 졸업생 진로: 우동직 「취업·진학 정보」와 같은 행(AdmissionStat / AdmissionDeptStat).
// 진학은 우동직처럼 4년제·전문대·기타 진학으로 나눠 받고, 중학생 화면에서는 한 칸(진학)으로 더해 보인다.
import { useEffect, useState } from "react";
import { pctOf, pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { Loading, Msg, OutBar } from "./AdminCommon";

const KEYS = ["total", "employment", "four_year", "junior", "other_higher", "military", "other"];
const blank = () => Object.fromEntries(KEYS.map((k) => [k, ""]));
const fromRow = (r) => (r ? Object.fromEntries(KEYS.map((k) => [k, r[k] ? String(r[k]) : ""])) : blank());
const num = (v) => Math.max(0, parseInt(v, 10) || 0);
const toBody = (f) => Object.fromEntries(KEYS.map((k) => [k, num(f[k])]));

function thisYear() {
  const d = new Date();
  return d.getMonth() < 2 ? d.getFullYear() - 1 : d.getFullYear();
}

function CareerRow({ id, title, note, form, onChange, disabled }) {
  const v = toBody(form);
  const higher = v.four_year + v.junior + v.other_higher;
  const out = [v.employment, higher, v.military, v.other];
  const pct = pctOf(out);
  const sum = out.reduce((a, b) => a + b, 0);
  const gap = v.total - sum;
  const empty = v.total === 0 && sum === 0;
  const set = (k) => (e) => onChange({ ...form, [k]: e.target.value.replace(/[^0-9]/g, "") });
  const inp = (k, label) => (
    <div className="field">
      <label className="label" htmlFor={`${id}-${k}`}>{label}</label>
      <input id={`${id}-${k}`} className="input" inputMode="numeric" value={form[k]} onChange={set(k)}
        disabled={disabled} placeholder="0" />
    </div>
  );
  const pctLine = (i) => <span className="pct">{sum ? `${pct[i]}%` : ""}</span>;

  return (
    <div className={`pva-career ${disabled ? "off" : ""}`}>
      <div className="pva-row between">
        <b style={{ fontSize: 15 }}>{title}</b>
        <span className="pva-small">{note}</span>
      </div>
      <div className="pva-cin">
        {inp("total", "총원 (명)")}
        <div className="field">
          {inp("employment", "취업 (명)")}
          {pctLine(0)}
        </div>
        <div className="grp">
          <div className="grp-head"><span>진학 {higher}명</span>{pctLine(1)}</div>
          <div className="grp-in">
            {inp("four_year", "4년제")}
            {inp("junior", "전문대")}
            {inp("other_higher", "기타 진학")}
          </div>
        </div>
        <div className="field">
          {inp("military", "군대·부사관 (명)")}
          {pctLine(2)}
        </div>
        <div className="field">
          {inp("other", "기타 (명)")}
          {pctLine(3)}
        </div>
      </div>
      <div className={`pva-sum ${empty ? "none" : gap === 0 ? "ok" : "bad"}`}>
        {empty ? "아직 넣지 않았어요"
          : gap === 0 ? "합계 맞음"
            : gap > 0 ? `${gap}명 빠졌어요 (총원 ${v.total}명, 칸 합 ${sum}명)` : `${-gap}명 넘쳐요 (총원 ${v.total}명, 칸 합 ${sum}명)`}
      </div>
      {sum > 0 && <OutBar pct={pct} n={out} />}
    </div>
  );
}

export default function AdminCareer() {
  const [year, setYear] = useState(null);
  const [data, setData] = useState(null);
  const [school, setSchool] = useState(blank());
  const [depts, setDepts] = useState({});
  const [newYear, setNewYear] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [warning, setWarning] = useState("");

  const apply = (r) => {
    setData(r);
    setYear(r.year);
    setSchool(fromRow(r.school));
    setDepts(Object.fromEntries(r.depts.map((d) => [d.name, fromRow(d.row)])));
  };
  const load = (y) => {
    setWarning("");
    return pv.career(y ?? undefined).then(apply).catch((e) => setMsg(errMsg(e.message)));
  };
  useEffect(() => { load(null); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const years = Array.from(new Set([...data.years, thisYear(), year])).filter(Boolean).sort((a, b) => b - a);
  const editable = data.can_school || data.depts.some((d) => d.can_edit);

  const openYear = () => {
    const y = parseInt(newYear, 10);
    if (!(y >= 2000 && y <= 2100)) return setMsg(errMsg("졸업 연도를 네 자리로 적어 주세요(예: 2026)."));
    setNewYear("");
    setMsg(null);
    load(y);
  };

  const save = async () => {
    const body = { depts: {} };
    if (data.can_school) body.school = toBody(school);
    data.depts.forEach((d) => { if (d.can_edit) body.depts[d.name] = toBody(depts[d.name] || blank()); });
    setBusy(true); setMsg(null); setWarning("");
    try {
      const r = await pv.saveCareer(year, body);
      apply(r);
      setWarning(r.warning || "");
      setMsg(okMsg(`${year}년 졸업생 진로를 저장했어요. 중학생 화면과 우동직 취업·진학 정보에 함께 반영돼요.`));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const makePublic = async (department = "") => {
    setBusy(true); setMsg(null);
    try {
      const r = await pv.careerPublic(department);
      apply(r);
      setMsg(okMsg(`${department || "학교 전체"} 진로를 전체 공개로 바꿨어요. 우동직 「취업·진학 정보」 공개 범위에도 같이 적용돼요.`));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  const hiddenDepts = data.depts.filter((d) => d.visibility && !d.visibility.shown);

  return (
    <>
      <VisibilityPanel data={data} hiddenDepts={hiddenDepts} busy={busy} onPublic={makePublic} />
      <div className="notice notice-info">
        인원을 넣으면 비율(%)이 저절로 나와요. 저장하면 중학생 화면 「졸업 후 진로」와 우동직 「취업·진학 정보」에 함께 반영돼요(같은 데이터예요).
        줄마다 칸을 더한 값이 총원과 같아야 저장돼요.
      </div>

      <div className="panel">
        <h3>졸업 연도</h3>
        <div className="pva-row" style={{ alignItems: "flex-end" }}>
          <div className="field" style={{ minWidth: 180 }}>
            <label className="label" htmlFor="pvc-year">연도 고르기</label>
            <select id="pvc-year" className="select" value={year} onChange={(e) => load(parseInt(e.target.value, 10))}>
              {years.map((y) => <option key={y} value={y}>{y}년 졸업생{data.years.includes(y) ? "" : " (새로 넣기)"}</option>)}
            </select>
          </div>
          <div className="field" style={{ width: 150 }}>
            <label className="label" htmlFor="pvc-new">+ 새 연도</label>
            <input id="pvc-new" className="input" inputMode="numeric" maxLength={4} placeholder="예: 2025" value={newYear}
              onChange={(e) => setNewYear(e.target.value.replace(/[^0-9]/g, ""))}
              onKeyDown={(e) => { if (e.key === "Enter") openYear(); }} />
          </div>
          <button type="button" className="btn btn-ghost" onClick={openYear}>열기</button>
        </div>
      </div>

      <CareerRow id="pvc-school" title="학교 전체" form={school} onChange={setSchool} disabled={!data.can_school}
        note={data.can_school ? "총괄 선생님이 넣어요" : "총괄 선생님만 고칠 수 있어요"} />

      {data.depts.length > 0 && (
        <div className="panel">
          <h3>학과별</h3>
          <div className="pva-stack">
            {data.depts.map((d, i) => (
              <CareerRow key={d.name} id={`pvc-d${i}`} title={d.name} form={depts[d.name] || blank()}
                onChange={(f) => setDepts((x) => ({ ...x, [d.name]: f }))} disabled={!d.can_edit}
                note={d.can_edit ? "" : "담당 학과만 고칠 수 있어요"} />
            ))}
          </div>
          <p className="pva-small" style={{ marginTop: 10 }}>
            학과 총원을 더한 값이 학교 전체와 달라도 저장돼요(전과·전학 등). 총원을 비우고 저장하면 그 줄은 지워져요.
          </p>
        </div>
      )}

      <Msg msg={msg} />
      {warning && <div className="notice notice-info">{warning}</div>}
      {editable && (
        <div className="pva-row end">
          <button type="button" className="btn btn-signal" onClick={save} disabled={busy}>
            {busy ? "저장 중…" : `${year}년 졸업생 진로 저장`}
          </button>
        </div>
      )}
    </>
  );
}

/** 우동직 「취업·진학 정보」 공개 범위를 따른다(2026-12-01 대표 결정 2). 비공개·로그인 한정이면
 *  로그인 안 한 중학생에게 안 보이므로 여기서 알려 주고, 총괄은 바로 전체 공개로 바꿀 수 있다. */
function VisibilityPanel({ data, hiddenDepts, busy, onPublic }) {
  const v = data.visibility;
  if (!v) return null;
  const ok = v.shown && !data.hold && hiddenDepts.length === 0;
  return (
    <div className={`notice ${ok ? "notice-ok" : ""}`} style={{ display: "grid", gap: 6, lineHeight: 1.65 }}>
      <b>중학생 화면 공개: {data.hold ? "운영자 보류 중" : v.shown ? "보여요" : "안 보여요"}</b>
      <span style={{ fontSize: 13.5 }}>
        우동직 「취업·진학 정보」 공개 범위를 그대로 따라요. 학교 전체: <b>{v.label}</b>
        {v.value === "" && " (미리보기에서 처음 저장하면 전체 공개로 정해져요)"}
        {data.small_count_threshold > 0 && <> · {data.small_count_threshold}명 미만인 칸은 숫자 대신 「소수」로 보여요</>}
      </span>
      {data.hold && <span style={{ fontSize: 13.5 }}>운영자가 진학정보를 보류했어요. 우동직 「취업·진학 정보」 화면에서 사유를 확인해 주세요.</span>}
      {!data.hold && !v.shown && (
        <span style={{ fontSize: 13.5 }}>
          「{v.label}」로 정해 두어서 로그인하지 않은 중학생에게는 졸업 후 진로가 보이지 않아요.
        </span>
      )}
      {hiddenDepts.length > 0 && (
        <span style={{ fontSize: 13.5 }}>
          안 보이는 학과: {hiddenDepts.map((d) => `${d.name}(${d.visibility.label})`).join(", ")}
        </span>
      )}
      {!data.hold && (!v.shown || hiddenDepts.length > 0) && (data.can_school ? (
        <div className="pva-row" style={{ flexWrap: "wrap", gap: 6 }}>
          {!v.shown && <button type="button" className="btn btn-sm btn-signal" disabled={busy} onClick={() => onPublic("")}>학교 전체를 전체 공개로 바꾸기</button>}
          {hiddenDepts.map((d) => (
            <button key={d.name} type="button" className="btn btn-sm" disabled={busy} onClick={() => onPublic(d.name)}>{d.name} 전체 공개로</button>
          ))}
        </div>
      ) : <span className="pva-small">공개 범위는 총괄 선생님(학교 계정)이 바꿀 수 있어요.</span>)}
    </div>
  );
}
