import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { toast } from "../toast";

/** 관리자 — UDJ 자체 대학 비교 평가 모델.
 *  초안에서 영역·지표·가중치를 정하고(합계 100), 원본 지표(코드·출처·단위·기준 연도)를 잇는다.
 *  미리보기 산출 → 결과 확인(전국·권역·부족 사유·확보율) → 모델 공개 → 회차 공개.
 *  공개한 모델은 고칠 수 없다(새 버전). 공개한 회차는 덮어쓰지 않는다. */
const err = (e) => toast.error(e.message || String(e));

export default function AdminEvalModels() {
  const [list, setList] = useState(null);
  const [sel, setSel] = useState(null);
  const load = () => api.adminEvalModels().then(setList).catch(err);
  useEffect(() => { load(); }, []);
  const create = (template) => {
    const year = Number(window.prompt("평가 연도", String(new Date().getFullYear())));
    if (!year) return;
    api.adminCreateEvalModel({ name: "UDJ 대학 비교", eval_year: year, template })
      .then((m) => { load(); setSel(m.id); }).catch(err);
  };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="notice notice-info">
        UDJ 자체 비교 지표는 공식 대학 순위가 아닙니다. 학생 화면에 지표·가중치·산식·출처가 그대로 공개됩니다.
        실제로 확보·검증된 원본 지표만 켜고, 확보되지 않은 지표는 꺼 두세요(0점을 주지 않습니다).
      </div>
      <div className="panel">
        <div className="row" style={{ gap: 8 }}>
          <button className="btn btn-signal btn-sm" onClick={() => create(true)}>+ 제안 모델로 시작(5개 영역·11개 지표, 모두 꺼짐)</button>
          <button className="btn btn-ghost btn-sm" onClick={() => create(false)}>+ 빈 모델</button>
        </div>
        {!list ? <p className="meta">불러오는 중…</p> : (
          <table className="table" style={{ marginTop: 10 }}>
            <thead><tr><th>모델</th><th>상태</th><th>평가 연도</th><th>검증</th><th>최근 공개 회차</th><th /></tr></thead>
            <tbody>{list.items.map((m) => (
              <tr key={m.id}>
                <td><b>{m.name} v{m.version}</b></td>
                <td>{({ draft: "초안", published: "공개", archived: "보관" })[m.status]}</td>
                <td>{m.eval_year}</td>
                <td>{m.validation.ok ? `통과(가중치 ${m.validation.weight_total})` : <span style={{ color: "var(--color-danger)" }}>오류 {m.validation.errors.length}</span>}</td>
                <td>{m.public_run_at ? String(m.public_run_at).slice(0, 10) : "—"}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => setSel(m.id)}>열기</button></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {sel && <ModelEditor key={sel} id={sel} types={list?.institution_types || []}
        onChanged={load} onOpen={setSel} onClose={() => setSel(null)} />}
    </div>
  );
}

function ModelEditor({ id, types, onChanged, onOpen, onClose }) {
  const [m, setM] = useState(null);
  const [cands, setCands] = useState([]);
  const [run, setRun] = useState(null);
  const [linkNote, setLinkNote] = useState(null);
  const autoDone = useRef(null);
  const load = () => api.adminEvalModel(id).then(setM).catch(err);
  useEffect(() => { load(); api.adminEvalMetricCandidates().then(setCands).catch(() => {}); }, [id]);
  // 지표 코드가 같은 '검증된' 원본 묶음을 찾아 출처·단위·기준 연도를 맞춘다.
  // 같은 코드가 여러 해면 평가 연도 이하 중 가장 최근 해, 같은 해에 출처가 여럿이면 대학 수가 많은 쪽.
  // 이미 출처가 연결된 지표는 force 일 때만 다시 맞춘다. 검증 전 값은 후보가 아니다(평가에 못 쓴다).
  const autoLink = (mm, force) => {
    const done = [], missing = [];
    const inds = mm.indicators.map((x) => {
      if (!force && x.metric_source) return x;
      const code = x.metric_code || x.code;
      const pool = cands.filter((c) => c.code === code);
      if (!pool.length) { if (x.enabled) missing.push(x.name || code); return x; }
      const upto = pool.filter((c) => c.base_year <= Number(mm.eval_year));
      const best = (upto.length ? upto : pool).slice().sort((a, b) => (b.base_year - a.base_year) || (b.count - a.count))[0];
      done.push(`${x.name || code}(${best.base_year}·${best.unit})`);
      return { ...x, metric_code: best.code, metric_source: best.source, unit: best.unit, base_year: best.base_year };
    });
    return { inds, done, missing };
  };
  const runAutoLink = (force) => {
    const r = autoLink(m, force);
    setM({ ...m, indicators: r.inds });
    setLinkNote({ done: r.done, missing: r.missing });
  };
  // 초안을 열면 출처가 비어 있는 지표를 한 번 자동으로 맞춘다(저장은 관리자가 누른다).
  useEffect(() => {
    if (!m || m.id !== id || m.status !== "draft" || !cands.length || autoDone.current === id) return;
    autoDone.current = id;
    const r = autoLink(m, false);
    if (r.done.length) setM({ ...m, indicators: r.inds });
    setLinkNote({ done: r.done, missing: r.missing });
  }, [m, cands, id]);
  if (!m) return <div className="panel"><p className="meta">불러오는 중…</p></div>;
  const draft = m.status === "draft";
  const v = m.validation;
  const total = m.indicators.filter((i) => i.enabled).reduce((a, i) => a + Number(i.weight || 0), 0);
  const set = (k, val) => setM({ ...m, [k]: val });
  const setInd = (i, k, val) => set("indicators", m.indicators.map((x, j) => (j === i ? { ...x, [k]: val } : x)));
  const setArea = (i, k, val) => set("areas", m.areas.map((x, j) => (j === i ? { ...x, [k]: val } : x)));
  const save = () => api.adminSaveEvalModel(id, {
    name: m.name, description: m.description, eval_year: Number(m.eval_year),
    institution_types: m.institution_types, min_coverage: Number(m.min_coverage),
    min_weight_coverage: Number(m.min_weight_coverage), min_group_size: Number(m.min_group_size),
    areas: m.areas.map(({ code, name, description }) => ({ code, name, description })),
    indicators: m.indicators.map((i) => ({
      ...i, weight: Number(i.weight || 0), base_year: i.base_year ? Number(i.base_year) : null,
      disclosure_year: i.disclosure_year ? Number(i.disclosure_year) : null,
      min_coverage: i.min_coverage === "" || i.min_coverage == null ? null : Number(i.min_coverage) })),
    reason: m.reason || "",
  }).then((x) => { setM({ ...m, ...x }); toast(x.validation.ok ? "저장했습니다. 검증 통과." : "저장했습니다. 검증 오류를 확인하세요."); onChanged(); }).catch(err);
  const pickCand = (i, key) => {
    const c = cands.find((x) => `${x.code}|${x.source}|${x.unit}|${x.base_year}` === key);
    if (!c) return;
    set("indicators", m.indicators.map((x, j) => (j === i ? { ...x, metric_code: c.code, metric_source: c.source, unit: c.unit, base_year: c.base_year } : x)));
  };
  const act = (fn, msg) => fn().then((x) => { toast(msg); onChanged(); if (x?.id && x.id !== id) onOpen(x.id); else load(); }).catch(err);
  const inp = (val, onChange, w, dis = !draft, extra = {}) => (
    <input className="input" style={{ width: w }} value={val ?? ""} disabled={dis} onChange={(e) => onChange(e.target.value)} {...extra} />
  );
  return (
    <div className="panel" style={{ border: "2px solid var(--signal)" }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>{m.name} v{m.version} <small className="meta">({({ draft: "초안", published: "공개 — 고칠 수 없음", archived: "보관" })[m.status]})</small></h3>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          {draft && <button className="btn btn-signal btn-sm" onClick={save}>저장</button>}
          {draft && <button className="btn btn-sm" disabled={!v.ok} title={v.ok ? "" : "검증 오류를 먼저 고치세요"}
            onClick={() => window.confirm("이 모델을 공개할까요? 공개 후에는 고칠 수 없고 새 버전으로만 바꿀 수 있습니다.") && act(() => api.adminPublishEvalModel(id), "모델을 공개했습니다.")}>모델 공개</button>}
          <button className="btn btn-ghost btn-sm" disabled={!v.ok} onClick={() => api.adminComputeEval(id).then((r) => { toast("미리보기를 산출했습니다."); load(); setRun(r.id); }).catch(err)}>미리보기 산출</button>
          {m.status !== "draft" && <button className="btn btn-ghost btn-sm" onClick={() => act(() => api.adminNewEvalVersion(id), "새 버전(초안)을 만들었습니다.")}>새 버전 만들기</button>}
          {m.status === "published" && <button className="btn btn-ghost btn-sm" onClick={() => window.confirm("보관하면 학생 화면에서 내려갑니다.") && act(() => api.adminArchiveEvalModel(id), "보관했습니다.")}>보관</button>}
          {draft && <button className="btn btn-ghost btn-sm" onClick={() => window.confirm("초안을 지울까요?") && api.adminDeleteEvalModel(id).then(() => { onChanged(); onClose(); }).catch(err)}>초안 삭제</button>}
          <button className="btn btn-ghost btn-sm" onClick={onClose}>닫기</button>
        </div>
      </div>

      <div className={`notice ${v.ok ? "notice-ok" : "notice-error"}`} style={{ marginTop: 10 }}>
        켜진 지표 가중치 합계 <b>{draft ? total : v.weight_total}점</b> / 100 · {v.ok ? "검증 통과" : "검증 오류"}
        {v.errors.length > 0 && <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{v.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        {v.warnings.length > 0 && <ul style={{ margin: "6px 0 0", paddingLeft: 18, color: "var(--steel)" }}>{v.warnings.map((e) => <li key={e}>{e}</li>)}</ul>}
        {draft && <div className="meta" style={{ marginTop: 4 }}>수정한 뒤 [저장]을 눌러야 검증 결과가 새로 계산됩니다.</div>}
      </div>

      <div className="adm-form-grid" style={{ marginTop: 10 }}>
        <div className="field"><label className="label">모델 이름</label>{inp(m.name, (x) => set("name", x))}</div>
        <div className="field"><label className="label">평가 연도</label>{inp(m.eval_year, (x) => set("eval_year", x.replace(/\D/g, "")))}</div>
        <div className="field"><label className="label">지표 확보율 기준(%)</label>{inp(m.min_coverage, (x) => set("min_coverage", x))}</div>
        <div className="field"><label className="label">대학별 적용 가중치 하한(점)</label>{inp(m.min_weight_coverage, (x) => set("min_weight_coverage", x))}</div>
        <div className="field"><label className="label">비교 대상 최소 수</label>{inp(m.min_group_size, (x) => set("min_group_size", x.replace(/\D/g, "")))}</div>
      </div>
      <div className="field">
        <label className="label">평가할 세부 학교 유형(유형마다 따로 순위)</label>
        <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
          {[...new Set([...types, ...m.institution_types])].map((t) => (
            <label key={t}><input type="checkbox" disabled={!draft} checked={m.institution_types.includes(t)}
              onChange={(e) => set("institution_types", e.target.checked ? [...m.institution_types, t] : m.institution_types.filter((x) => x !== t))} /> {t}</label>
          ))}
        </div>
      </div>
      <div className="field"><label className="label">설명(학생 화면)</label>
        <textarea className="input" rows={2} disabled={!draft} value={m.description} onChange={(e) => set("description", e.target.value)} /></div>

      <h4>평가 영역</h4>
      <table className="table">
        <thead><tr><th>코드</th><th>이름</th><th>설명</th><th>영역 가중치(켜진 지표 합)</th></tr></thead>
        <tbody>{m.areas.map((a, i) => (
          <tr key={i}><td>{inp(a.code, (x) => setArea(i, "code", x), 110)}</td><td>{inp(a.name, (x) => setArea(i, "name", x), 110)}</td>
            <td>{inp(a.description, (x) => setArea(i, "description", x))}</td>
            <td>{m.indicators.filter((x) => x.enabled && x.area_code === a.code).reduce((s, x) => s + Number(x.weight || 0), 0)}점</td></tr>
        ))}</tbody>
      </table>
      {draft && <button className="btn btn-ghost btn-sm" onClick={() => set("areas", [...m.areas, { code: `AREA${m.areas.length + 1}`, name: "새 영역", description: "" }])}>+ 영역</button>}

      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <h4 style={{ margin: "14px 0 6px" }}>지표</h4>
        {draft && <button className="btn btn-ghost btn-sm" onClick={() => runAutoLink(true)}
          title="지표 코드가 같은 검증된 원본으로 출처·단위·기준 연도를 다시 맞춥니다">원본 지표 자동 연결</button>}
      </div>
      {draft && linkNote && (
        <div className="notice" style={{ marginBottom: 8, fontSize: 13 }}>
          {linkNote.done.length > 0
            ? <>원본을 자동으로 연결했습니다 {linkNote.done.length}개: {linkNote.done.join(", ")} — <b>[저장]</b>을 눌러야 반영됩니다.</>
            : "새로 연결할 원본이 없습니다."}
          {linkNote.missing.length > 0 && <div style={{ marginTop: 4, color: "var(--steel)" }}>
            검증된 원본이 없는 켜진 지표 {linkNote.missing.length}개: {linkNote.missing.join(", ")} — 공시 지표 탭 '지표 묶음'에서 원본과 대조해 검증하면 연결됩니다.</div>}
        </div>
      )}
      <div className="nm-table-wrap">
        <table className="table" style={{ fontSize: 13 }}>
          <thead><tr><th>켜기</th><th>영역</th><th>코드·이름</th><th>원본 지표 연결</th><th>단위</th><th>기준·공시 연도</th><th>방향</th><th>가중치</th><th>필수</th><th>확보율 기준</th></tr></thead>
          <tbody>{m.indicators.map((x, i) => (
            <tr key={i}>
              <td><input type="checkbox" disabled={!draft} checked={x.enabled} onChange={(e) => setInd(i, "enabled", e.target.checked)} /></td>
              <td><select className="select" disabled={!draft} value={x.area_code} onChange={(e) => setInd(i, "area_code", e.target.value)}>
                {m.areas.map((a) => <option key={a.code} value={a.code}>{a.name}</option>)}</select></td>
              <td>{inp(x.code, (v2) => setInd(i, "code", v2), 150)}{inp(x.name, (v2) => setInd(i, "name", v2), 150)}</td>
              <td>
                {draft && (
                  <select className="select" style={{ maxWidth: 230 }} value="" onChange={(e) => pickCand(i, e.target.value)}>
                    <option value="">검증된 원본에서 고르기…</option>
                    {cands.map((c) => <option key={`${c.code}|${c.source}|${c.unit}|${c.base_year}`} value={`${c.code}|${c.source}|${c.unit}|${c.base_year}`}>
                      {c.code} · {c.source} · {c.unit} · {c.base_year} ({c.count}곳)</option>)}
                  </select>
                )}
                <div className="meta" style={{ fontSize: 12 }}>{x.metric_code || "—"} · {x.metric_source || "출처 없음"}</div>
                {inp(x.source_field, (v2) => setInd(i, "source_field", v2), 180, !draft, { placeholder: "원본 필드(기록용)" })}
              </td>
              <td>{inp(x.unit, (v2) => setInd(i, "unit", v2), 60)}</td>
              <td>{inp(x.base_year, (v2) => setInd(i, "base_year", v2.replace(/\D/g, "")), 64)}{inp(x.disclosure_year, (v2) => setInd(i, "disclosure_year", v2.replace(/\D/g, "")), 64, !draft, { placeholder: "공시" })}</td>
              <td><select className="select" disabled={!draft} value={x.direction} onChange={(e) => setInd(i, "direction", e.target.value)}>
                <option value="higher">높을수록 좋음</option><option value="lower">낮을수록 좋음</option></select></td>
              <td>{inp(x.weight, (v2) => setInd(i, "weight", v2), 56)}</td>
              <td><input type="checkbox" disabled={!draft} checked={x.required} onChange={(e) => setInd(i, "required", e.target.checked)} /></td>
              <td>{inp(x.min_coverage, (v2) => setInd(i, "min_coverage", v2), 56, !draft, { placeholder: String(m.min_coverage) })}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {draft && <button className="btn btn-ghost btn-sm" onClick={() => set("indicators", [...m.indicators, {
        area_code: m.areas[0]?.code || "", code: `IND${m.indicators.length + 1}`, name: "새 지표", description: "", metric_code: "",
        metric_source: "", source_field: "", unit: "", base_year: m.eval_year - 1, disclosure_year: null, direction: "higher",
        weight: 0, required: false, min_coverage: null, enabled: false }])}>+ 지표</button>}
      {draft && <div className="field"><label className="label">변경 사유(이력)</label>{inp(m.reason, (x) => set("reason", x))}</div>}

      <h4>산출 회차</h4>
      {m.runs.length === 0 ? <p className="meta">아직 산출한 회차가 없습니다.</p> : (
        <table className="table">
          <thead><tr><th>회차</th><th>상태</th><th>산출</th><th>집단별(순위/전체)</th><th>확보율 기준 미만</th><th /></tr></thead>
          <tbody>{m.runs.map((r) => (
            <tr key={r.id}>
              <td>#{r.id}</td><td>{({ preview: "미리보기", published: "공개", hidden: "내림" })[r.status]}</td>
              <td>{String(r.computed_at).slice(0, 16).replace("T", " ")}</td>
              <td style={{ fontSize: 12.5 }}>{Object.entries(r.groups).map(([t, g]) => `${t} ${g.ranked}/${g.universities}${g.rank_restricted ? "(비교 대상 부족)" : ""}`).join(" · ")}</td>
              <td style={{ fontSize: 12.5 }}>{r.low_coverage.map((x) => `${x.name}(${x.group} ${x.coverage}%)`).join(", ") || "—"}</td>
              <td><button className="btn btn-ghost btn-sm" onClick={() => setRun(r.id)}>결과 보기</button></td>
            </tr>
          ))}</tbody>
        </table>
      )}
      {run && <RunViewer runId={run} model={m} onChanged={load} onClose={() => setRun(null)} />}
    </div>
  );
}

function RunViewer({ runId, model, onChanged, onClose }) {
  const [f, setF] = useState({ institution_type: "", region: "", status: "", page: 1 });
  const [d, setD] = useState(null);
  const [ack, setAck] = useState(false);
  const [note, setNote] = useState("");
  const load = () => api.adminEvalRun(runId, { ...f, size: 50 }).then(setD).catch(err);
  useEffect(() => { load(); }, [runId, JSON.stringify(f)]);
  if (!d) return <p className="meta">불러오는 중…</p>;
  const areas = model.areas;
  const publish = () => api.adminPublishEvalRun(runId, { acknowledge_low_coverage: ack, note })
    .then(() => { toast("회차를 공개했습니다. 학생 화면에 반영됩니다."); load(); onChanged(); }).catch(err);
  return (
    <div className="panel" style={{ border: "2px dashed var(--line)", marginTop: 10 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h4 style={{ margin: 0 }}>회차 #{runId} — {({ preview: "미리보기", published: "공개", hidden: "내림" })[d.status]}</h4>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>닫기</button>
      </div>
      <div style={{ display: "grid", gap: 6, gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", marginTop: 8 }}>
        {Object.entries(d.groups).map(([t, g]) => (
          <div key={t} className="notice">
            <b>{t}</b> — 대상 {g.universities} · 순위 {g.ranked} · 데이터 부족 {g.insufficient} · 공동 순위 {g.ties}
            {g.rank_restricted && <div style={{ color: "var(--color-danger)" }}>비교 대상 {g.ranked}곳 &lt; {model.min_group_size} → 학생 화면에 순위·백분위를 숨깁니다</div>}
            <div className="meta" style={{ fontSize: 12 }}>지표 확보율: {Object.entries(g.coverage).map(([k, v]) => `${k} ${v}%`).join(" · ")}</div>
            <div className="meta" style={{ fontSize: 12 }}>권역별: {Object.entries(g.regions).map(([k, v]) => `${k} ${v}`).join(" · ") || "—"}{g.no_region ? ` · 소재지 모름 ${g.no_region}` : ""}</div>
          </div>
        ))}
      </div>
      {Object.keys(d.unit_mismatch).length > 0 && <p className="meta">단위가 달라 쓰지 않은 값: {Object.entries(d.unit_mismatch).map(([k, v]) => `${k} ${v}건`).join(", ")}</p>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 8 }}>
        <select className="select" value={f.institution_type} onChange={(e) => setF({ ...f, institution_type: e.target.value, page: 1 })}>
          <option value="">유형 전체</option>{Object.keys(d.groups).map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        <input className="input" style={{ width: 140 }} placeholder="권역 코드" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value.toUpperCase(), page: 1 })} />
        <select className="select" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}>
          <option value="">상태 전체</option><option value="ranked">순위</option><option value="insufficient">데이터 부족</option>
        </select>
      </div>
      <div className="nm-table-wrap" style={{ maxHeight: 420, overflow: "auto", marginTop: 8 }}>
        <table className="table" style={{ fontSize: 13 }}>
          <thead><tr><th>대학</th><th>유형</th><th>상태·사유</th><th>종합</th>{areas.map((a) => <th key={a.code}>{a.name}</th>)}<th>적용 가중치</th><th>전국</th><th>권역</th></tr></thead>
          <tbody>{d.items.map((r) => (
            <tr key={r.university_id}>
              <td>{r.name}</td><td>{r.institution_type}</td>
              <td>{r.status_label}{r.reason && <div className="meta" style={{ fontSize: 11.5 }}>{r.reason}</div>}</td>
              <td><b>{r.total_score ?? "—"}</b></td>
              {areas.map((a) => <td key={a.code}>{r.area_scores[a.code] ?? "—"}</td>)}
              <td>{r.weight_coverage ?? "—"}</td>
              <td>{r.national_rank ? `${r.national_rank}/${r.national_n} (상위 ${r.national_percentile}%)` : "—"}{r.rank_restricted && " · 숨김"}</td>
              <td>{r.region_rank ? `${r.region_name || r.region_code} ${r.region_rank}/${r.region_n}` : "—"}{r.region_restricted && " · 숨김"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p className="meta">총 {d.total}건{d.total > d.size ? ` · ${f.page}쪽` : ""}
        {d.total > d.size && <> <button className="btn btn-ghost btn-sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>이전</button>
          <button className="btn btn-ghost btn-sm" disabled={f.page * d.size >= d.total} onClick={() => setF({ ...f, page: f.page + 1 })}>다음</button></>}</p>
      {d.status === "preview" && (
        <div className="panel" style={{ background: "var(--raised)" }}>
          {model.status !== "published" && <p className="meta" style={{ marginTop: 0 }}>초안 모델의 회차는 공개할 수 없습니다. 모델을 먼저 공개하세요.</p>}
          {d.low_coverage.length > 0 && (
            <label style={{ display: "block" }}><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              {" "}확보율 기준 미만 지표({d.low_coverage.map((x) => x.name).join(", ")})를 검토했고 포함해 공개합니다</label>
          )}
          <input className="input" placeholder="공개 메모(확보율 미만이면 필수)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn btn-signal btn-sm" style={{ marginTop: 8 }} disabled={model.status !== "published"} onClick={publish}>이 회차 공개</button>
        </div>
      )}
      {d.status === "published" && <button className="btn btn-ghost btn-sm" onClick={() => window.confirm("이 회차를 학생 화면에서 내릴까요?") && api.adminHideEvalRun(runId).then(() => { load(); onChanged(); }).catch(err)}>회차 내리기</button>}
    </div>
  );
}
