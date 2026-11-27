import { useEffect, useState } from "react";
import { api } from "../api";
import { toast } from "../toast";

/** 관리자 — 대학알리미 공시 지표 API 연결.
 *  ① 추천 연결에서 오퍼레이션을 고른다 → ② '응답 미리보기'(서버가 키로 3건만 받아 태그·예시 값을 보여 줌)
 *  → ③ 지표 값 태그·단위·기준 연도를 고르고 저장 → ④ 동기화 → ⑤ 원본과 대조해 묶음 검증.
 *  응답 항목 이름은 미리보기로 실제 응답을 보고 고른다(추측해 넣지 않는다). */
const err = (e) => toast.error(e.message || String(e));
const YEAR = new Date().getFullYear() - 2;

export default function AdminMetricSources({ onChanged }) {
  const [d, setD] = useState(null);
  const [groups, setGroups] = useState([]);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState("");
  const [year, setYear] = useState(String(YEAR + 1));
  const load = () => {
    api.adminMetricSources().then(setD).catch(err);
    api.adminMetricGroups().then(setGroups).catch(() => {});
  };
  useEffect(() => { load(); }, []);
  // 받는 중인 연결이 있으면 3초마다 진행 상황을 새로 받는다(학교별 호출은 몇 분 걸린다).
  const anyRunning = !!d?.items.some((x) => x.running);
  useEffect(() => {
    if (!anyRunning) return undefined;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [anyRunning]);
  if (!d) return <p className="meta">불러오는 중…</p>;
  const have = new Set(d.items.map((s) => s.code));
  const sync = async (s) => {
    setBusy(String(s.id));
    try {
      await api.adminSyncMetricSource(s.id);
      toast(`${s.name}: 받기 시작했습니다. 학교별로 부르므로 몇 분 걸립니다(이 화면에서 진행 상황이 보입니다).`);
      load(); onChanged && onChanged();
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const syncAll = async (auto = false) => {
    setBusy(auto ? "auto" : "all");
    try {
      const r = await api.adminSyncAllMetricSources(auto);
      // 값 태그·단위를 아직 안 정한 연결은 받지 않는다 — 시작한 것과 건너뛴 것을 따로 알린다.
      toast(r.started
        ? `${r.started}개 지표 받기 시작(차례로 진행)${r.skipped.length ? ` · 미설정으로 건너뜀 ${r.skipped.length}개` : ""}`
        : `받기 시작한 지표가 없습니다 — ${r.skipped.length}개 미설정(수정 → 응답 미리보기로 정하세요)`,
        r.started ? "ok" : "error");
      load();
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const setAllYear = async () => {
    if (!window.confirm(`켜진 지표 연결의 공시년도를 모두 ${year}년으로 바꿀까요? 이미 받은 값은 연도별로 그대로 남습니다.`)) return;
    setBusy("year");
    try {
      const r = await api.adminSetMetricYear(Number(year));
      toast(`${r.changed}개를 ${year}년으로 바꿨습니다${r.skipped.length ? ` · 건너뜀 ${r.skipped.map((x) => `${x.name}(${x.reason})`).join(", ")}` : ""}. '자동 설정 후 모두 받기'로 받으세요.`);
      load();
    } catch (e) { err(e); } finally { setBusy(""); }
  };
  const verify = (g, status) => {
    const note = status === "verified" ? window.prompt("무엇과 대조했나요? (예: 대학알리미 공시 화면 5곳 대조)", "") : "검증 취소";
    if (status === "verified" && !note) return;
    api.adminVerifyMetricGroup({ code: g.code, source: g.source, base_year: g.base_year, unit: g.unit, verify_status: status, note })
      .then((r) => { toast(`${r.rows}건을 ${status === "verified" ? "검증됨" : "검증 전"}으로 바꿨습니다.`); load(); onChanged && onChanged(); }).catch(err);
  };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>대학알리미 API 지표 연결</h3>
        {!d.key_set && <div className="notice notice-error">서버에 ACADEMYINFO_API_KEY 가 없습니다. .env 에 넣고 재시작하세요.</div>}
        <p className="meta" style={{ marginTop: 0 }}>
          학생 현황·교원·연구 현황·재정 현황 서비스를 활용신청한 같은 키로 받습니다. 받은 값은 '검증 전'으로 들어가고,
          원본과 대조해 아래 '지표 묶음'에서 검증해야 학생 화면·평가 모델에 쓰입니다.
        </p>
        <h4 style={{ margin: "8px 0" }}>추천 연결</h4>
        <div style={{ display: "grid", gap: 6, gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
          {d.presets.map((p) => (
            <div key={p.code} className="notice" style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
              <span style={{ minWidth: 0 }}><b>{p.name}</b><span className="meta" style={{ display: "block", fontSize: 11.5, wordBreak: "break-all" }}>{p.operation}</span></span>
              {have.has(p.code)
                ? <span className="badge" style={{ flexShrink: 0 }}>연결됨</span>
                : <button className="btn btn-ghost btn-sm" style={{ flexShrink: 0, whiteSpace: "nowrap" }} onClick={() => setEdit({ ...p, svy_year: YEAR, base_year: "", id_field: "schlId", value_field: "", unit: "", row_filter: "", extra_params: "", enabled: true, per_school: true })}>연결 만들기</button>}
            </div>
          ))}
        </div>
      </div>

      {edit && <SourceEditor key={edit.id || edit.code} init={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}

      <div className="panel">
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>연결한 지표</h3>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <span className="meta">공시년도</span>
            <select className="input" style={{ width: 90, padding: "4px 8px" }} value={year} onChange={(e) => setYear(e.target.value)}>
              {Array.from({ length: 8 }, (_, i) => YEAR + 2 - i).map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
            <button className="btn btn-ghost btn-sm" disabled={!!busy || !d.items.length} onClick={setAllYear}>{busy === "year" ? "바꾸는 중…" : "모두 이 연도로"}</button>
            <button className="btn btn-signal btn-sm" disabled={!!busy || !d.items.length} onClick={() => syncAll(true)}
              title="값 태그·단위를 안 정한 연결은 미리보기로 자동으로 정한 뒤 받습니다(값 칸이 하나이고 코드표에 단위가 있을 때만)">
              {busy === "auto" ? "시작하는 중…" : "자동 설정 후 모두 받기"}</button>
            <button className="btn btn-ghost btn-sm" disabled={!!busy || !d.items.length} onClick={() => syncAll(false)}>{busy === "all" ? "동기화 중…" : "설정된 것만 받기"}</button>
          </div>
        </div>
        {d.items.length === 0 ? <p className="meta">아직 연결한 지표가 없습니다. 위 추천 연결에서 시작하세요.</p> : (
          <table className="table" style={{ marginTop: 8, fontSize: 13 }}>
            <thead><tr><th>지표</th><th>공시년도·기준 연도</th><th>값 태그·단위</th><th>마지막 동기화</th><th>메시지</th><th /></tr></thead>
            <tbody>{d.items.map((s) => (
              <tr key={s.id}>
                <td><b>{s.name}</b><div className="meta" style={{ fontSize: 11.5 }}>{s.code} · {s.operation}</div></td>
                <td>{s.svy_year} · {s.base_year || s.svy_year}</td>
                <td>{s.ready ? `${s.value_field} · ${s.unit}` : <span className="badge badge-muted">자동 설정 대기</span>}{s.row_filter && <div className="meta" style={{ fontSize: 11.5 }}>조건 {s.row_filter}</div>}</td>
                <td>{s.running
                  ? <b>받는 중 {s.progress_done}/{s.progress_total || "?"}</b>
                  : s.last_synced_at ? `${String(s.last_synced_at).slice(0, 16).replace("T", " ")} · ${({ success: "성공", partial: "일부", failed: "실패" })[s.last_status] || s.last_status}` : "—"}</td>
                <td style={{ fontSize: 12, maxWidth: 280 }}>{s.last_message || "—"}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button className="btn btn-ghost btn-sm" disabled={!s.ready || !!busy || s.running} onClick={() => sync(s)}>{busy === String(s.id) ? "동기화 중…" : "동기화"}</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...s, base_year: s.base_year || "" })}>수정</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => window.confirm("연결 설정을 지울까요? 이미 받은 지표 값은 남습니다.") && api.adminDeleteMetricSource(s.id).then(load).catch(err)}>삭제</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>

      <div className="panel">
        <h3 style={{ marginTop: 0 }}>지표 묶음 — 원본 대조 후 검증</h3>
        <p className="meta" style={{ marginTop: 0 }}>몇 개 대학을 골라 대학알리미 화면의 값과 맞는지 확인한 뒤 '검증됨'으로 바꾸세요. 검증된 묶음만 학생 화면과 평가 모델 연결 후보에 나옵니다.</p>
        {groups.length === 0 ? <p className="meta">받은 지표가 없습니다.</p> : (
          <table className="table" style={{ fontSize: 13 }}>
            <thead><tr><th>지표</th><th>출처</th><th>기준 연도</th><th>단위</th><th>대학 수</th><th>검증</th><th>값 범위</th><th /></tr></thead>
            <tbody>{groups.map((g) => (
              <tr key={`${g.code}|${g.source}|${g.base_year}|${g.unit}`}>
                <td><b>{g.name}</b><div className="meta" style={{ fontSize: 11.5 }}>{g.code}</div></td>
                <td>{g.source}</td><td>{g.base_year}</td><td>{g.unit}</td><td>{g.count}</td>
                <td>{g.verified === g.count ? "검증됨" : g.verified ? `${g.verified}/${g.count}` : "검증 전"}</td>
                <td>{g.min?.toLocaleString()} ~ {g.max?.toLocaleString()}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {g.verified < g.count && <button className="btn btn-ghost btn-sm" onClick={() => verify(g, "verified")}>검증됨으로</button>}
                  {g.verified > 0 && <button className="btn btn-ghost btn-sm" onClick={() => verify(g, "unverified")}>검증 전으로</button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function SourceEditor({ init, onClose, onSaved }) {
  const [s, setS] = useState(init);
  const [probe, setProbe] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setS({ ...s, [k]: v });
  const runProbe = async () => {
    setBusy(true);
    try {
      const r = await api.adminProbeMetricSource({ service_url: s.service_url, operation: s.operation, svy_year: Number(s.svy_year),
        extra_params: s.extra_params || "", per_school: !!s.per_school, id_field: s.id_field || "schlId",
        code: s.code || "", find_year: true });
      setProbe({ ...r, asked_year: Number(s.svy_year) });
      // 그 해에 값이 없어 이전 공시년도에서 찾았으면 공시년도를 그 해로 바꿔 둔다(저장해야 반영).
      if (r.found_year && r.found_year !== Number(s.svy_year)) setS((x) => ({ ...x, svy_year: r.found_year, base_year: "" }));
      // 값 칸이 하나뿐이고 코드표에 단위가 있으면 서버가 정한 값 태그·단위를 미리 채운다(관리자가 바꿀 수 있다).
      if (r.auto) setS((x) => ({ ...x, value_field: x.value_field || r.auto.value_field, unit: x.unit || r.auto.unit }));
      else if (r.indicator_hint?.unit && !s.unit) setS((x) => ({ ...x, unit: r.indicator_hint.unit }));
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  // 값 태그·단위가 아직 없는 연결을 열면 미리보기를 바로 돌린다(누를 필요 없게).
  useEffect(() => {
    if (init.id && !(init.value_field && init.unit)) runProbe();
  }, [init.id]);
  const save = () => {
    const body = { ...s, svy_year: Number(s.svy_year), base_year: s.base_year ? Number(s.base_year) : null };
    (s.id ? api.adminUpdateMetricSource(s.id, body) : api.adminCreateMetricSource(body))
      .then(() => { toast("저장했습니다."); onSaved(); }).catch(err);
  };
  const inp = (k, w, ph) => <input className="input" style={{ width: w }} value={s[k] ?? ""} placeholder={ph} onChange={(e) => set(k, e.target.value)} />;
  return (
    <div className="panel" style={{ border: "2px solid var(--signal)" }}>
      <h3 style={{ marginTop: 0 }}>{s.id ? "지표 연결 수정" : "지표 연결 만들기"} — {s.name}</h3>
      <div className="adm-form-grid">
        <div className="field"><label className="label">지표 코드</label>{inp("code")}</div>
        <div className="field"><label className="label">지표 이름</label>{inp("name")}</div>
        <div className="field"><label className="label">서비스 주소</label>{inp("service_url")}</div>
        <div className="field"><label className="label">오퍼레이션</label>{inp("operation")}</div>
        <div className="field"><label className="label">공시년도(svyYr)</label>{inp("svy_year", 100)}</div>
        <div className="field"><label className="label">추가 요청 변수(선택)</label>{inp("extra_params", undefined, "이름=값,이름=값")}</div>
      </div>
      <label style={{ display: "block", margin: "6px 0" }}>
        <input type="checkbox" checked={!!s.per_school} onChange={(e) => set("per_school", e.target.checked)} />
        {" "}학교별로 부르기(학교 ID 를 하나씩 넣어야 값이 오는 대학비교통계 — 미리보기는 대학 목록 앞쪽 학교로, 값이 올 때까지 최대 5곳 봅니다)
      </label>
      <button className="btn btn-sm" disabled={busy} onClick={runProbe}>{busy ? "받는 중…" : "응답 미리보기(3건)"}</button>
      {probe && (
        <div style={{ marginTop: 10 }}>
          <p className="meta">전체 {probe.total_count ?? "?"}건 · 아래에서 지표 값이 든 태그를 고르세요(숫자 태그만 고를 수 있음).</p>
          {probe.total_count === 0 && <div className="notice notice-error">응답이 비어 있습니다({probe.asked_year}년부터 2년 전까지, 앞쪽 학교 5곳). '학교별로 부르기'를 켜거나 공시년도를 바꿔 보세요.</div>}
          {probe.indicator_hint && (
            <div className="notice notice-info">주요지표 코드표: 지표 번호 {probe.indicator_hint.indctId} = <b>{probe.indicator_hint.name}</b> · 단위 <b>{probe.indicator_hint.unit}</b>
              {" "}— 지표 이름·단위가 맞는지 확인하세요.</div>
          )}
          {probe.found_year && probe.found_year !== probe.asked_year && (
            <div className="notice">{probe.asked_year}년에는 값이 없어 <b>{probe.found_year}년</b> 응답을 보여 줍니다 — 공시년도를 {probe.found_year}로 바꿔 두었습니다.</div>
          )}
          {probe.auto
            ? <div className="notice">자동으로 골랐습니다: 값 태그 <b>{probe.auto.value_field}</b> · 단위 <b>{probe.auto.unit}</b> — 바로 <b>저장</b>하면 됩니다.</div>
            : probe.auto_reason && <div className="notice notice-error">자동으로 못 골랐습니다: {probe.auto_reason}</div>}
          <div className="nm-table-wrap">
            <table className="table" style={{ fontSize: 12.5 }}>
              <thead><tr><th>값으로 쓰기</th><th>태그</th><th>예시 값(3건)</th></tr></thead>
              <tbody>{probe.fields.map((f) => (
                <tr key={f.name}>
                  <td><input type="radio" name="vf" disabled={!f.numeric} checked={s.value_field === f.name} onChange={() => set("value_field", f.name)} /></td>
                  <td><b>{f.name}</b></td><td>{f.samples.join(" · ")}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <p className="meta">같은 학교가 여러 줄로 오면(예: 구분별) '줄 고르기 조건'에 태그=값을 적으세요. 기준 연도가 응답에 따로 있으면 그 값을 적으세요(비우면 공시년도).</p>
        </div>
      )}
      <div className="adm-form-grid" style={{ marginTop: 8 }}>
        <div className="field"><label className="label">값 태그</label>{inp("value_field", 160)}</div>
        <div className="field"><label className="label">단위</label>{inp("unit", 80, "% · 명 · 천원")}</div>
        <div className="field"><label className="label">기준 연도(선택)</label>{inp("base_year", 100)}</div>
        <div className="field"><label className="label">학교 ID 태그</label>{inp("id_field", 120)}</div>
        <div className="field"><label className="label">줄 고르기 조건(선택)</label>{inp("row_filter", undefined, "태그=값")}</div>
        <div className="field"><label className="label">출처 표기</label>{inp("source_label")}</div>
      </div>
      <div className="row" style={{ gap: 8, marginTop: 8 }}>
        <button className="btn btn-signal" onClick={save}>저장</button>
        <button className="btn btn-ghost" onClick={onClose}>닫기</button>
      </div>
    </div>
  );
}
