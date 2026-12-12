import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useSeo } from "../seo";
import { toast } from "../toast";
import { UniversityLogo } from "../components/UniversityCard";
import AdminEvalModels from "../components/AdminEvalModels";
import AdminMetricSources from "../components/AdminMetricSources";

/** 관리자 — 대학·순위·진학 데이터.
 *  대학 기본정보 / 권역 설정 / 순위 출처(이용 권한) / 순위 데이터·검증 / 공시 지표 /
 *  외부 API 동기화 / 학교의 대학 등록 요청 / 학교 진학 실적 검토.
 *  공개 여부는 서버가 다시 확인한다(권한 미확인 출처·검증 전 순위는 공개 불가). */
const TABS = [
  ["univ", "대학 목록"], ["eval", "UDJ 평가 모델"], ["regions", "권역 설정"], ["sources", "순위 출처"], ["rankings", "순위 데이터·검증"],
  ["metrics", "공시 지표"], ["sync", "외부 API 동기화"], ["requests", "등록 요청"], ["review", "학교 실적 검토"],
];

export default function AdminUniversities() {
  useSeo({ title: "대학·진학 데이터 관리", path: "/admin/universities", noindex: true });
  const [tab, setTab] = useState("univ");
  return (
    <div className="wrap" style={{ padding: "24px 0 60px" }}>
      <Link to="/admin" className="btn btn-ghost btn-sm">← 관리자</Link> <Link to="/universities" className="btn btn-ghost btn-sm">학생 화면(대학 정보) 보기</Link>
      <h1 style={{ margin: "12px 0 4px" }}>대학·진학 데이터</h1>
      <p className="meta" style={{ marginTop: 0 }}>
        순위는 이용 권한(라이선스·상업적 이용·재배포)이 확인된 출처 + 원본과 대조한 행만 공개됩니다.
        UDJ 가 계산한 권역 순위는 공식 순위와 따로 표시됩니다.
      </p>
      <div className="tabs" role="tablist" style={{ flexWrap: "wrap" }}>
        {TABS.map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`tab ${tab === k ? "active" : ""}`}
            onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      <div style={{ marginTop: 16 }}>
        {tab === "univ" && <UnivTab />}
        {tab === "eval" && <AdminEvalModels />}
        {tab === "regions" && <RegionsTab />}
        {tab === "sources" && <SourcesTab />}
        {tab === "rankings" && <RankingsTab />}
        {tab === "metrics" && <MetricsTab />}
        {tab === "sync" && <SyncTab />}
        {tab === "requests" && <RequestsTab />}
        {tab === "review" && <ReviewTab />}
      </div>
    </div>
  );
}

const err = (e) => toast.error(e.message || String(e));
const d10 = (v) => (v ? String(v).slice(0, 10) : "—");

function Field({ label, children, hint }) {
  return (
    <div className="field">
      <label className="label">{label}</label>
      {children}
      {hint && <span className="meta" style={{ fontSize: 12 }}>{hint}</span>}
    </div>
  );
}

/** CSV/엑셀 가져오기 — 먼저 검사(미리보기), 확인 후 같은 파일로 반영. */
function ImportBox({ title, path, params = {}, columns, extra, onDone, renderPreview }) {
  const [file, setFile] = useState(null);
  const [rep, setRep] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (commit) => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await api.adminImportFile(path, file, { ...params, commit: commit ? "true" : "false" });
      setRep(r);
      if (commit) { toast("반영했습니다."); onDone && onDone(); }
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>{title}</h3>
      <p className="meta" style={{ marginTop: 0 }}>열: {columns}. 전체를 먼저 검사하고, 오류가 하나라도 있으면 아무것도 반영하지 않습니다.</p>
      {extra}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <input type="file" accept=".csv,.xlsx" onChange={(e) => { setFile(e.target.files[0] || null); setRep(null); }} />
        <button className="btn btn-sm" disabled={!file || busy} onClick={() => run(false)}>검사(미리보기)</button>
        <button className="btn btn-signal btn-sm" disabled={!rep || rep.error_count > 0 || rep.committed || busy}
          onClick={() => run(true)}>반영</button>
      </div>
      {rep && (
        <div style={{ marginTop: 10 }}>
          <p className="meta">
            전체 {rep.total}행 · 정상 {rep.valid} · 오류 {rep.error_count}
            {rep.to_create != null && ` · 추가 ${rep.to_create} · 갱신 ${rep.to_update}`}
            {rep.without_total != null && ` · 평가 대상 수 없음 ${rep.without_total}(백분위 계산 안 함)`}
            {rep.committed && " · 반영 완료"}
          </p>
          {rep.errors?.length > 0 && (
            <ul className="notice notice-error" style={{ paddingLeft: 24 }}>
              {rep.errors.slice(0, 30).map((e) => <li key={e.row}>{e.row}행: {e.messages.join(", ")}</li>)}
            </ul>
          )}
          {renderPreview ? renderPreview(rep.preview || []) : (
            <pre style={{ fontSize: 12, maxHeight: 200, overflow: "auto", background: "var(--raised)", padding: 8 }}>
              {JSON.stringify((rep.preview || []).slice(0, 10), null, 1)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  대학 목록
// ══════════════════════════════════════════════════════════════
const EMPTY_UNIV = {
  name: "", external_id: "", university_type: "4_YEAR", founding_type: "", region: "", sido: "", address: "",
  homepage: "", status: "", campus_type: "main", parent_id: null, is_active: true,
  institution_type: "", aliases: "", mark_checked: false,
  logo_source_url: "", logo_license: "unverified", logo_note: "", reason: "",
};

function UnivTab() {
  const [f, setF] = useState({ q: "", university_type: "", region: "", logo: "", location: "", page: 1 });
  const [d, setD] = useState(null);
  const [edit, setEdit] = useState(null);
  const load = () => api.adminUniversities({ ...f, size: 30 }).then(setD).catch(err);
  useEffect(() => { load(); }, [JSON.stringify(f)]);
  const L = d?.labels;
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input className="input" style={{ maxWidth: 220 }} placeholder="대학명 검색" value={f.q}
            onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} />
          <select className="select" value={f.university_type} onChange={(e) => setF({ ...f, university_type: e.target.value, page: 1 })}>
            <option value="">유형 전체</option>{L?.university_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
          <select className="select" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value, page: 1 })}>
            <option value="">지역 전체</option>{L?.regions.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
          <select className="select" value={f.logo} onChange={(e) => setF({ ...f, logo: e.target.value, page: 1 })}>
            <option value="">로고 전체</option><option value="none">로고 없음</option>
            <option value="unverified">권한 확인 전</option><option value="verified">권한 확인됨</option>
          </select>
          <select className="select" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value, page: 1 })}>
            <option value="">캠퍼스 전체</option><option value="unknown">소재 시·도 모름</option><option value="branch">분교·캠퍼스만</option>
          </select>
          <button className="btn btn-signal btn-sm" onClick={() => setEdit({ ...EMPTY_UNIV })}>+ 대학 추가</button>
        </div>
      </div>

      {edit && <UnivForm init={edit} L={L} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}

      <div className="panel">
        {!d ? <p className="meta">불러오는 중…</p> : d.items.length === 0 ? <p className="meta">대학이 없습니다. 추가하거나 CSV로 가져오세요.</p> : (
          <div className="nm-table-wrap">
            <table className="table">
              <thead><tr><th /><th>대학</th><th>유형</th><th>시·도</th><th>캠퍼스</th><th>외부 ID</th><th>로고</th><th>진학 행</th><th>순위</th><th>상태</th><th /></tr></thead>
              <tbody>
                {d.items.map((u) => (
                  <tr key={u.id}>
                    <td><UniversityLogo university={{ ...u, logo_url: u.logo_url }} size={32} /></td>
                    <td><b>{u.name}</b><div className="meta" style={{ fontSize: 12 }}>{u.source_label}</div></td>
                    <td>{u.university_type_label}</td>
                    <td>{u.sido || <span className="badge badge-muted">모름</span>}</td>
                    <td>{u.campus_label}</td>
                    <td>{u.external_id || "—"}</td>
                    <td>{u.logo_url ? (u.logo_public ? "공개" : u.logo_license_label) : "없음"}</td>
                    <td>{u.record_rows}</td>
                    <td>{u.ranking_rows}</td>
                    <td>{u.is_active ? "사용" : "중지"}</td>
                    <td><button className="btn btn-ghost btn-sm" onClick={() => api.adminUniversity(u.id).then((x) => setEdit({ ...EMPTY_UNIV, ...x.university }))}>수정</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > d.size && (
          <div className="row" style={{ gap: 8, marginTop: 10 }}>
            <button className="btn btn-ghost btn-sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>이전</button>
            <span className="meta">{f.page} / {Math.ceil(d.total / d.size)} (총 {d.total})</span>
            <button className="btn btn-ghost btn-sm" disabled={f.page * d.size >= d.total} onClick={() => setF({ ...f, page: f.page + 1 })}>다음</button>
          </div>
        )}
      </div>

      <ImportBox title="대학 목록 CSV 가져오기" path="/api/admin/universities/import"
        columns="대학명*, 대학유형*, 외부ID, 설립유형, 시도, 지역, 주소, 홈페이지, 상태, 캠퍼스구분(본교/분교/캠퍼스), 본교(분교일 때 본교 외부ID·이름)"
        params={{ source_note: "관리자 CSV" }} onDone={load} />
    </div>
  );
}

function UnivPickerInline({ value, onPick, placeholder = "대학 검색", mainOnly = false }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState([]);
  useEffect(() => {
    if (q.trim().length < 1) { setItems([]); return; }
    const t = setTimeout(() => api.adminUniversities({ q, size: 10 }).then((r) => setItems(
      r.items.filter((u) => !mainOnly || u.campus_type === "main"))).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <div className="univ-picker">
      <input className="input" placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)} />
      {value ? <span className="meta" style={{ fontSize: 12 }}> 선택: #{value}</span> : null}
      {items.length > 0 && (
        <ul className="univ-picker-list">
          {items.map((u) => (
            <li key={u.id} onMouseDown={(e) => { e.preventDefault(); onPick(u); setQ(u.name); setItems([]); }}>
              <b>{u.name}</b><span>#{u.id} · {u.university_type_label} · {u.sido || "시·도 모름"} · {u.campus_label}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function UnivForm({ init, L, onClose, onSaved }) {
  const [u, setU] = useState(init);
  const [similar, setSimilar] = useState([]);
  const [logoFile, setLogoFile] = useState(null);
  const set = (k, v) => setU({ ...u, [k]: v });
  const checkSimilar = () => {
    if (!u.name.trim()) return;
    api.adminSimilarUniversities(u.name, u.external_id).then((r) => setSimilar(r.filter((x) => x.id !== u.id))).catch(() => {});
  };
  const save = async () => {
    try {
      const body = { ...u, parent_id: u.campus_type === "main" ? null : u.parent_id };
      const saved = u.id ? await api.adminUpdateUniversity(u.id, body) : await api.adminCreateUniversity(body);
      if (logoFile) {
        await api.adminUploadUniversityLogo(saved.id, logoFile, {
          source_url: u.logo_source_url, license: u.logo_license, note: u.logo_note });
      }
      toast("저장했습니다.");
      onSaved();
    } catch (e) { err(e); }
  };
  return (
    <div className="panel" style={{ border: "2px solid var(--signal)" }}>
      <h3 style={{ marginTop: 0 }}>{u.id ? `대학 수정 #${u.id}` : "대학 추가"}</h3>
      <div className="adm-form-grid">
        <Field label="대학명*"><input className="input" value={u.name} onChange={(e) => set("name", e.target.value)} onBlur={checkSimilar} /></Field>
        <Field label="외부 ID (대학알리미 학교코드 등)"><input className="input" value={u.external_id || ""} onChange={(e) => set("external_id", e.target.value)} onBlur={checkSimilar} /></Field>
        <Field label="대학 유형*">
          <select className="select" value={u.university_type} onChange={(e) => set("university_type", e.target.value)}>
            {L?.university_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </Field>
        <Field label="세부 학교 유형" hint="UDJ 비교 평가는 이 유형끼리만 비교합니다. 원본 표기에 맞춰 넓힐 수 있습니다.">
          <input className="input" list="inst-types" value={u.institution_type || ""} onChange={(e) => set("institution_type", e.target.value)} placeholder="일반대학·전문대학·교육대학…" />
          <datalist id="inst-types">{["일반대학", "전문대학", "교육대학", "산업대학", "사이버대학", "기타"].map((t) => <option key={t} value={t} />)}</datalist>
        </Field>
        <Field label="설립 유형"><input className="input" value={u.founding_type || ""} onChange={(e) => set("founding_type", e.target.value)} placeholder="국립·공립·사립" /></Field>
        <Field label="별칭·옛 이름(쉼표)" hint="검색에 씁니다."><input className="input" value={u.aliases || ""} onChange={(e) => set("aliases", e.target.value)} /></Field>
        <Field label="캠퍼스 소재 시·도" hint="비우면 주소에서 찾습니다. 권역 비교에 씁니다.">
          <input className="input" value={u.sido || ""} onChange={(e) => set("sido", e.target.value)} placeholder="서울·경기·충남…" />
        </Field>
        <Field label="주소"><input className="input" value={u.address || ""} onChange={(e) => set("address", e.target.value)} /></Field>
        <Field label="홈페이지"><input className="input" value={u.homepage || ""} onChange={(e) => set("homepage", e.target.value)} placeholder="https://" /></Field>
        <Field label="캠퍼스 구분">
          <select className="select" value={u.campus_type} onChange={(e) => set("campus_type", e.target.value)}>
            <option value="main">본교</option><option value="branch">분교</option><option value="campus">캠퍼스</option>
          </select>
        </Field>
        {u.campus_type !== "main" && (
          <Field label="본교*" hint="같은 대학은 권역 비교에서 한 번만 셉니다.">
            <UnivPickerInline value={u.parent_id} mainOnly onPick={(x) => set("parent_id", x.id)} placeholder="본교 검색" />
          </Field>
        )}
        <Field label="사용">
          <label><input type="checkbox" checked={!!u.is_active} onChange={(e) => set("is_active", e.target.checked)} /> 학생·학교 화면에 사용</label>
        </Field>
      </div>
      {similar.length > 0 && (
        <div className="notice notice-info" style={{ marginTop: 8 }}>
          비슷한 대학이 있습니다 — 중복 등록이 아닌지 확인하세요: {similar.map((x) => `${x.name}(#${x.id}${x.external_id ? `, ${x.external_id}` : ""})`).join(", ")}
        </div>
      )}
      <h4 style={{ margin: "14px 0 6px" }}>로고</h4>
      <div className="adm-form-grid">
        <Field label="로고 파일" hint={u.logo_url ? `현재: ${u.logo_url}` : "없음 — 대학명 글자로 대체"}>
          <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={(e) => setLogoFile(e.target.files[0] || null)} />
        </Field>
        <Field label="로고 출처 URL"><input className="input" value={u.logo_source_url || ""} onChange={(e) => set("logo_source_url", e.target.value)} placeholder="https://" /></Field>
        <Field label="사용 권한" hint="'확인됨'만 학생 화면에 보입니다.">
          <select className="select" value={u.logo_license} onChange={(e) => set("logo_license", e.target.value)}>
            <option value="unverified">확인 전</option><option value="verified">확인됨</option><option value="rejected">사용 불가</option>
          </select>
        </Field>
        <Field label="권한 확인 메모"><input className="input" value={u.logo_note || ""} onChange={(e) => set("logo_note", e.target.value)} placeholder="예: 대학 홍보팀 회신 메일(날짜)" /></Field>
      </div>
      {u.id && u.logo_url && (
        <button className="btn btn-ghost btn-sm" onClick={() => api.adminRemoveUniversityLogo(u.id).then(() => { toast("로고를 지웠습니다."); onSaved(); }).catch(err)}>로고 지우기</button>
      )}
      {u.id && <ExternalIds id={u.id} />}
      <Field label="변경 사유 (이력에 남음)"><input className="input" value={u.reason || ""} onChange={(e) => set("reason", e.target.value)} /></Field>
      <label style={{ display: "block", margin: "6px 0" }}>
        <input type="checkbox" checked={!!u.mark_checked} onChange={(e) => set("mark_checked", e.target.checked)} /> 공식 자료와 대조해 확인함(최종 확인일 = 오늘){u.checked_at ? ` · 마지막 확인 ${String(u.checked_at).slice(0, 10)}` : ""}
      </label>
      <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <button className="btn btn-signal" onClick={save}>저장</button>
        <button className="btn btn-ghost" onClick={onClose}>닫기</button>
      </div>
    </div>
  );
}

/** 외부 ID 매핑 — 옛 코드·다른 출처 코드를 같은 대학에 잇는다(명칭 변경·통폐합). */
function ExternalIds({ id }) {
  const [rows, setRows] = useState([]);
  const [f, setF] = useState({ provider: "academyinfo", external_id: "", note: "" });
  const load = () => api.adminExternalIds(id).then(setRows).catch(err);
  useEffect(() => { load(); }, [id]);
  return (
    <div style={{ margin: "10px 0" }}>
      <h4 style={{ margin: "8px 0 6px" }}>외부 ID 매핑</h4>
      {rows.length > 0 && (
        <ul style={{ margin: "0 0 6px", paddingLeft: 18, fontSize: 13 }}>
          {rows.map((r) => <li key={r.id}>{r.provider} · {r.external_id} {r.note && `(${r.note})`}{" "}
            <button className="btn btn-ghost btn-sm" onClick={() => {
              if (!window.confirm(`외부 ID '${r.provider} · ${r.external_id}' 연결을 삭제할까요?`)) return;
              api.adminDeleteExternalId(r.id).then(load).catch(err);
            }}>삭제</button></li>)}
        </ul>
      )}
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <input className="input" style={{ width: 120 }} value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value })} />
        <input className="input" style={{ width: 140 }} placeholder="외부 ID" value={f.external_id} onChange={(e) => setF({ ...f, external_id: e.target.value })} />
        <input className="input" style={{ width: 200 }} placeholder="메모(예: 통폐합 전 코드)" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        <button className="btn btn-ghost btn-sm" disabled={!f.external_id.trim()}
          onClick={() => api.adminAddExternalId(id, f).then(() => { setF({ ...f, external_id: "", note: "" }); load(); }).catch(err)}>추가</button>
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  권역 설정
// ══════════════════════════════════════════════════════════════
function RegionsTab() {
  const [d, setD] = useState(null);
  const [groups, setGroups] = useState([]);
  const [reason, setReason] = useState("");
  const load = () => api.adminRegions().then((r) => {
    setD(r);
    setGroups(r.groups.map((g) => ({ code: g.code, name: g.name, sidos: [...g.sidos] })));
  }).catch(err);
  useEffect(() => { load(); }, []);
  if (!d) return <p className="meta">불러오는 중…</p>;
  const owner = {};
  groups.forEach((g) => g.sidos.forEach((s) => { owner[s] = g.code; }));
  const assign = (sido, code) => setGroups(groups.map((g) => ({
    ...g, sidos: g.code === code ? [...new Set([...g.sidos, sido])] : g.sidos.filter((x) => x !== sido) })));
  const save = () => api.adminSaveRegions({ groups, reason })
    .then((r) => { setD(r); toast("권역 설정을 저장했습니다. 권역 비교에 바로 반영됩니다."); }).catch(err);
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>권역</h3>
        <p className="meta" style={{ marginTop: 0 }}>대학의 권역은 캠퍼스 소재 시·도로 정합니다. 소재 시·도를 모르는 대학 {d.unknown_location}곳은 권역 비교에서 빠집니다(대학 목록 → '소재 시·도 모름').</p>
        <table className="table">
          <thead><tr><th>코드</th><th>이름</th><th>시·도</th><th>대학 수</th><th /></tr></thead>
          <tbody>
            {groups.map((g, i) => (
              <tr key={i}>
                <td><input className="input" style={{ width: 140 }} value={g.code} onChange={(e) => setGroups(groups.map((x, j) => j === i ? { ...x, code: e.target.value.toUpperCase() } : x))} /></td>
                <td><input className="input" style={{ width: 120 }} value={g.name} onChange={(e) => setGroups(groups.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} /></td>
                <td>{g.sidos.join(", ") || "—"}</td>
                <td>{d.groups.find((x) => x.code === g.code)?.universities ?? "—"}</td>
                <td><button className="btn btn-ghost btn-sm" disabled={g.sidos.length > 0} title="시·도를 먼저 다른 권역으로 옮기세요"
                  onClick={() => setGroups(groups.filter((_, j) => j !== i))}>삭제</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <button className="btn btn-ghost btn-sm" onClick={() => setGroups([...groups, { code: `NEW${groups.length + 1}`, name: "새 권역", sidos: [] }])}>+ 권역 추가</button>
      </div>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>시·도 → 권역</h3>
        <div style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))" }}>
          {d.all_sidos.map((s) => (
            <label key={s} className="row" style={{ gap: 6 }}>
              <b style={{ width: 40 }}>{s}</b>
              <select className="select" value={owner[s] || ""} onChange={(e) => assign(s, e.target.value)}>
                <option value="">(미지정)</option>
                {groups.map((g) => <option key={g.code} value={g.code}>{g.name}</option>)}
              </select>
            </label>
          ))}
        </div>
        <Field label="변경 사유 (이력에 남음)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          <button className="btn btn-signal" onClick={save}>저장</button>
          <button className="btn btn-ghost" onClick={() => setGroups(d.defaults.map((g) => ({ ...g })))}>기본 7개 권역으로 되돌리기(저장 전)</button>
        </div>
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  순위 출처
// ══════════════════════════════════════════════════════════════
const EMPTY_SRC = {
  provider: "", system_name: "", scope: "domestic", scope_region: "", target_desc: "", method_desc: "",
  homepage: "", delivery: "csv", license_status: "unverified", commercial_use: "unknown", redistribution: "unknown",
  attribution: "", license_evidence: "", valid_until: "", memo: "",
};

function SourcesTab() {
  const [d, setD] = useState(null);
  const [edit, setEdit] = useState(null);
  const load = () => api.adminRankingSources().then(setD).catch(err);
  useEffect(() => { load(); }, []);
  if (!d) return <p className="meta">불러오는 중…</p>;
  const Lb = d.labels;
  const sel = (k, opts) => (
    <select className="select" value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })}>
      {Object.entries(opts).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  const txt = (k, ph) => <input className="input" value={edit[k] || ""} placeholder={ph} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />;
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="notice notice-info">
        QS·THE 같은 순위는 공식 API·정식 계약이나 서면 허락으로 <b>상업적 이용·재배포 권한을 확인</b>한 뒤에만 '확인됨'으로 두세요.
        웹페이지를 긁어 오거나 출처가 불분명한 파일을 쓰지 않습니다. 세 항목(라이선스·상업적 이용·재배포)이 모두 확인돼야 공개됩니다.
      </div>
      <div className="panel">
        <button className="btn btn-signal btn-sm" onClick={() => setEdit({ ...EMPTY_SRC })}>+ 순위 출처 추가</button>
        <table className="table" style={{ marginTop: 10 }}>
          <thead><tr><th>제공 기관 · 체계</th><th>범위</th><th>제공 방식</th><th>라이선스</th><th>상업 이용</th><th>재배포</th><th>공개 가능</th><th>순위 행</th><th /></tr></thead>
          <tbody>
            {d.items.map((s) => (
              <tr key={s.id}>
                <td><b>{s.provider}</b><div className="meta" style={{ fontSize: 12 }}>{s.system_name}</div></td>
                <td>{s.scope_label}{s.scope_region ? ` · ${s.scope_region}` : ""}</td>
                <td>{s.delivery_label}</td><td>{s.license_label}</td><td>{s.commercial_label}</td><td>{s.redistribution_label}</td>
                <td>{s.publishable ? "예" : <span className="badge badge-muted">아니오</span>}</td>
                <td>{s.ranking_rows}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...s })}>수정</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {edit && (
        <div className="panel" style={{ border: "2px solid var(--signal)" }}>
          <h3 style={{ marginTop: 0 }}>{edit.id ? "순위 출처 수정" : "순위 출처 추가"}</h3>
          <div className="adm-form-grid">
            <Field label="제공 기관*">{txt("provider")}</Field>
            <Field label="순위 체계명*">{txt("system_name", "예: ○○ 대학평가 종합")}</Field>
            <Field label="순위 범위">{sel("scope", Lb.scope)}</Field>
            {edit.scope === "intl_region" && <Field label="국제 권역 이름*">{txt("scope_region", "예: 아시아")}</Field>}
            <Field label="공식 홈페이지">{txt("homepage", "https://")}</Field>
            <Field label="데이터 제공 방식">{sel("delivery", Lb.delivery)}</Field>
            <Field label="라이선스 확인">{sel("license_status", Lb.license)}</Field>
            <Field label="상업적 이용">{sel("commercial_use", Lb.yes_no)}</Field>
            <Field label="재배포(화면 게시)">{sel("redistribution", Lb.yes_no)}</Field>
            <Field label="확인 근거" hint="'확인됨'이면 필수(계약 번호·회신 메일 등)">{txt("license_evidence")}</Field>
            <Field label="이용 기간·기준 연도">{txt("valid_until")}</Field>
          </div>
          <Field label="출처 표기 (화면에 그대로)">{txt("attribution", "예: 출처: ○○ 대학평가 2026")}</Field>
          <Field label="평가 대상">{txt("target_desc", "예: 국내 4년제 대학 중 ○○ 기준 충족 대학")}</Field>
          <Field label="순위 산정 방법(출처가 밝힌 대로)">{txt("method_desc")}</Field>
          <Field label="메모"><textarea className="input" rows={3} value={edit.memo || ""} onChange={(e) => setEdit({ ...edit, memo: e.target.value })} /></Field>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn btn-signal" onClick={() => api.adminSaveRankingSource(edit.id, edit).then(() => { toast("저장했습니다."); setEdit(null); load(); }).catch(err)}>저장</button>
            {edit.id && <button className="btn btn-ghost" onClick={() => window.confirm("이 출처를 지울까요?") && api.adminDeleteRankingSource(edit.id).then(() => { setEdit(null); load(); }).catch(err)}>삭제</button>}
            <button className="btn btn-ghost" onClick={() => setEdit(null)}>닫기</button>
          </div>
        </div>
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  순위 데이터 · 검증 · 전국/권역 미리보기
// ══════════════════════════════════════════════════════════════
const EMPTY_RANK = { university_id: null, source_id: "", field: "overall", field_name: "종합", base_year: new Date().getFullYear(),
  rank_text: "", total_ranked: "", source_url: "", verify_status: "unverified", is_public: false, reason: "" };

function RankingsTab() {
  const [sources, setSources] = useState([]);
  const [f, setF] = useState({ source_id: "", base_year: "", q: "", status: "", page: 1 });
  const [d, setD] = useState(null);
  const [edit, setEdit] = useState(null);
  const [editions, setEditions] = useState(null);
  const [preview, setPreview] = useState(null);
  const [imp, setImp] = useState({ source_id: "", verified: false, publish: false });
  useEffect(() => { api.adminRankingSources().then((r) => setSources(r.items)).catch(err); }, []);
  const load = () => api.adminRankings({ ...f, size: 50 }).then(setD).catch(err);
  const loadEd = () => api.adminRankingEditions().then(setEditions).catch(err);
  useEffect(() => { load(); }, [JSON.stringify(f)]);
  useEffect(() => { loadEd(); }, []);
  const pub = (r, is_public, verify_status) => api.adminPublishRanking(r.id, { is_public, verify_status })
    .then(() => { load(); loadEd(); }).catch(err);
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>순위 검증 — 비교 대상 수 · 전체 목록 · 소재지 · 중복</h3>
        <p className="meta" style={{ marginTop: 0 }}>권역 내 위치(UDJ 계산)는 전국 순위의 전체 목록이 들어와 있고 모든 대학의 소재지가 확인될 때만 계산됩니다.</p>
        {!editions ? <p className="meta">불러오는 중…</p> : editions.length === 0 ? <p className="meta">등록된 순위가 없습니다.</p> : (
          <table className="table">
            <thead><tr><th>출처</th><th>분야·연도</th><th>행(공개)</th><th>대학(묶음)</th><th>평가 대상</th><th>권역 계산</th><th>확인할 것</th><th /></tr></thead>
            <tbody>
              {editions.map((e, i) => (
                <tr key={i}>
                  <td>{e.source?.provider}<div className="meta" style={{ fontSize: 12 }}>{e.source?.scope_label}{e.source?.publishable ? "" : " · 공개 불가 출처"}</div></td>
                  <td>{e.field_name} · {e.base_year}</td>
                  <td>{e.rows} ({e.public_rows})</td>
                  <td>{e.verified_groups}</td>
                  <td>{e.total_ranked ?? "—"}</td>
                  <td>{e.region_ready ? "가능" : "불가"}</td>
                  <td style={{ fontSize: 12.5 }}>
                    {e.problems.join(" / ") || "—"}
                    {e.duplicates.length > 0 && <div>중복 묶음: {e.duplicates.map((x) => x.names.join("·")).join(", ")}</div>}
                  </td>
                  <td><button className="btn btn-ghost btn-sm" onClick={() => api.adminRankingPreview(e.source.id, e.field_name, e.base_year).then(setPreview).catch(err)}>전국·권역 미리보기</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {preview && (
        <div className="panel" style={{ border: "2px dashed var(--line)" }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ margin: 0 }}>미리보기 — {preview.source.provider} {preview.field_name} {preview.base_year}</h3>
            <button className="btn btn-ghost btn-sm" onClick={() => setPreview(null)}>닫기</button>
          </div>
          <p className="meta">{preview.note}</p>
          {!preview.available ? (
            <div className="notice notice-error">계산하지 않음: {preview.problems.join(" / ")}</div>
          ) : (
            <div style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))" }}>
              {preview.regions.map((g) => (
                <div key={g.code}>
                  <b>{g.name}</b> <span className="meta">비교 대상 {g.region_total}곳</span>
                  <table className="univ-year-table">
                    <thead><tr><th>대학</th><th>시·도</th><th>전국(공식)</th><th>권역(UDJ)</th><th>상위</th></tr></thead>
                    <tbody>
                      {g.rows.map((r) => (
                        <tr key={r.group_id}><td>{r.name}</td><td>{r.sido}</td><td>{r.national_rank_text}</td><td>{r.region_rank_text}</td><td>{r.percentile_label}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="panel">
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <select className="select" value={f.source_id} onChange={(e) => setF({ ...f, source_id: e.target.value, page: 1 })}>
            <option value="">출처 전체</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.provider} · {s.system_name}</option>)}
          </select>
          <input className="input" style={{ width: 100 }} placeholder="기준 연도" value={f.base_year} onChange={(e) => setF({ ...f, base_year: e.target.value.replace(/\D/g, ""), page: 1 })} />
          <input className="input" style={{ width: 180 }} placeholder="대학명" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} />
          <select className="select" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}>
            <option value="">상태 전체</option><option value="public">공개</option><option value="hidden">비공개</option><option value="unverified">검증 전</option>
          </select>
          <button className="btn btn-signal btn-sm" onClick={() => setEdit({ ...EMPTY_RANK })}>+ 순위 추가</button>
        </div>
        {edit && <RankForm init={edit} sources={sources} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); loadEd(); }} />}
        {d && (
          <table className="table" style={{ marginTop: 10 }}>
            <thead><tr><th>대학</th><th>출처</th><th>범위</th><th>분야·연도</th><th>순위(원본 표기)</th><th>평가 대상</th><th>상위 %</th><th>검증</th><th>공개</th><th /></tr></thead>
            <tbody>
              {d.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.university_name}</td><td>{r.source?.provider}</td><td>{r.scope_label}</td>
                  <td>{r.field_name} · {r.base_year}</td><td>{r.rank_text}</td><td>{r.total_ranked ?? "—"}</td>
                  <td>{r.percentile_label || "계산 안 함"}</td>
                  <td>{r.verify_label}</td>
                  <td>{r.is_public ? "공개" : "비공개"}{!r.source_publishable && <div className="meta" style={{ fontSize: 11 }}>출처 공개 불가</div>}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    {r.verify_status !== "verified" && <button className="btn btn-ghost btn-sm" onClick={() => pub(r, r.is_public, "verified")}>검증됨</button>}
                    <button className="btn btn-ghost btn-sm" onClick={() => pub(r, !r.is_public)}>{r.is_public ? "내리기" : "공개"}</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...EMPTY_RANK, ...r, source_id: r.source?.id, total_ranked: r.total_ranked ?? "" })}>수정</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => window.confirm("이 순위를 지울까요?") && api.adminDeleteRanking(r.id).then(() => { load(); loadEd(); }).catch(err)}>삭제</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <ImportBox title="순위 CSV 가져오기(권한 확인된 출처만)" path="/api/admin/rankings/import"
        params={{ source_id: imp.source_id, verified: imp.verified ? "true" : "false", publish: imp.publish ? "true" : "false" }}
        columns="대학*(이름·외부ID·#id), 순위*(15 · =15 · 1001-1200 · 601+), 기준연도*, 평가대상수, 분야구분, 분야명, 출처URL"
        extra={(
          <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 8 }}>
            <select className="select" value={imp.source_id} onChange={(e) => setImp({ ...imp, source_id: e.target.value })}>
              <option value="">출처를 고르세요</option>
              {sources.filter((s) => s.publishable).map((s) => <option key={s.id} value={s.id}>{s.provider} · {s.system_name}</option>)}
            </select>
            <label><input type="checkbox" checked={imp.verified} onChange={(e) => setImp({ ...imp, verified: e.target.checked })} /> 원본과 대조 완료(검증됨)</label>
            <label><input type="checkbox" checked={imp.publish} disabled={!imp.verified} onChange={(e) => setImp({ ...imp, publish: e.target.checked })} /> 바로 공개</label>
          </div>
        )}
        renderPreview={(rows) => rows.length > 0 && (
          <table className="univ-year-table">
            <thead><tr><th>대학</th><th>분야·연도</th><th>원본 표기</th><th>평가 대상</th><th>상위 %</th><th /></tr></thead>
            <tbody>{rows.map((p, i) => (
              <tr key={i}><td>{p.university_name}</td><td>{p.field_name} · {p.base_year}</td><td>{p.rank_text}</td>
                <td>{p.total_ranked ?? "—"}</td><td>{p.percentile_label || "계산 안 함"}</td><td>{p.update ? "갱신" : "추가"}</td></tr>
            ))}</tbody>
          </table>
        )}
        onDone={() => { load(); loadEd(); }} />
    </div>
  );
}

function RankForm({ init, sources, onClose, onSaved }) {
  const [r, setR] = useState(init);
  const set = (k, v) => setR({ ...r, [k]: v });
  const save = () => api.adminSaveRanking(r.id, {
    ...r, source_id: Number(r.source_id), base_year: Number(r.base_year),
    total_ranked: r.total_ranked === "" || r.total_ranked == null ? null : Number(r.total_ranked),
  }).then(() => { toast("저장했습니다."); onSaved(); }).catch(err);
  return (
    <div className="panel" style={{ border: "2px solid var(--signal)", marginTop: 10 }}>
      <div className="adm-form-grid">
        <Field label="대학*"><UnivPickerInline value={r.university_id} onPick={(u) => set("university_id", u.id)} /></Field>
        <Field label="출처*">
          <select className="select" value={r.source_id} onChange={(e) => set("source_id", e.target.value)}>
            <option value="">고르세요</option>{sources.filter((s) => s.license_status !== "rejected").map((s) => <option key={s.id} value={s.id}>{s.provider} · {s.system_name}</option>)}
          </select>
        </Field>
        <Field label="분야">
          <select className="select" value={r.field} onChange={(e) => set("field", e.target.value)}><option value="overall">종합</option><option value="subject">계열·분야별</option></select>
        </Field>
        <Field label="분야명"><input className="input" value={r.field_name} onChange={(e) => set("field_name", e.target.value)} /></Field>
        <Field label="기준 연도*"><input className="input" value={r.base_year} onChange={(e) => set("base_year", e.target.value.replace(/\D/g, ""))} /></Field>
        <Field label="순위(원본 표기)*" hint="15 · =15(공동) · 1001-1200(구간) · 601+(평가 대상 수 필요)"><input className="input" value={r.rank_text} onChange={(e) => set("rank_text", e.target.value)} /></Field>
        <Field label="평가 대상 대학 수" hint="모르면 비워 두세요 — 백분위를 계산하지 않습니다."><input className="input" value={r.total_ranked} onChange={(e) => set("total_ranked", e.target.value.replace(/\D/g, ""))} /></Field>
        <Field label="출처 URL"><input className="input" value={r.source_url || ""} onChange={(e) => set("source_url", e.target.value)} placeholder="https://" /></Field>
        <Field label="검증">
          <select className="select" value={r.verify_status} onChange={(e) => set("verify_status", e.target.value)}><option value="unverified">검증 전</option><option value="verified">검증됨</option><option value="rejected">오류</option></select>
        </Field>
        <Field label="공개"><label><input type="checkbox" checked={!!r.is_public} onChange={(e) => set("is_public", e.target.checked)} /> 학생 화면에 공개</label></Field>
      </div>
      <Field label="변경 사유"><input className="input" value={r.reason || ""} onChange={(e) => set("reason", e.target.value)} /></Field>
      <div className="row" style={{ gap: 8, marginTop: 8 }}>
        <button className="btn btn-signal" disabled={!r.university_id || !r.source_id || !r.rank_text} onClick={save}>저장</button>
        <button className="btn btn-ghost" onClick={onClose}>닫기</button>
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  공시 지표
// ══════════════════════════════════════════════════════════════
function MetricsTab() {
  const [settings, setSettings] = useState(null);
  const [verified, setVerified] = useState(false);
  const [pv, setPv] = useState({ code: "", source: "", base_year: "" });
  const [preview, setPreview] = useState(null);
  const load = () => api.adminMetricRankSettings().then(setSettings).catch(err);
  useEffect(() => { load(); }, []);
  const setRow = (i, k, v) => setSettings(settings.map((s, j) => (j === i ? { ...s, [k]: v } : s)));
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <AdminMetricSources onChanged={load} />
      <ImportBox title="공시 지표 CSV 가져오기" path="/api/admin/university-metrics/import"
        params={{ verified: verified ? "true" : "false" }}
        columns="대학*, 지표코드*, 지표명*, 값*, 단위, 기준연도*, 출처*, 출처URL"
        extra={<label style={{ display: "block", marginBottom: 8 }}><input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} /> 원본과 대조 완료(검증됨 — 학생 화면에 공개)</label>}
        onDone={load} />
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>지표별 권역 순위 (UDJ 계산)</h3>
        <p className="meta" style={{ marginTop: 0 }}>켠 지표만 권역 순위를 냅니다. 같은 지표·출처·기준 연도 값이 있는 대학끼리만 비교하고, 값이 없는 대학은 뺍니다. 여러 지표를 합산한 종합 점수는 만들지 않습니다.</p>
        {!settings ? <p className="meta">불러오는 중…</p> : settings.length === 0 ? <p className="meta">먼저 공시 지표를 가져오세요.</p> : (
          <>
            <table className="table">
              <thead><tr><th>지표 코드</th><th>표시 이름</th><th>방향</th><th>산정 기준 설명</th><th>순위 계산</th></tr></thead>
              <tbody>
                {settings.map((s, i) => (
                  <tr key={s.code}>
                    <td>{s.code}{s.new && <span className="badge" style={{ marginLeft: 4 }}>새 지표</span>}</td>
                    <td><input className="input" value={s.label} onChange={(e) => setRow(i, "label", e.target.value)} /></td>
                    <td><select className="select" value={s.higher_is_better ? "1" : "0"} onChange={(e) => setRow(i, "higher_is_better", e.target.value === "1")}><option value="1">높을수록 좋음</option><option value="0">낮을수록 좋음</option></select></td>
                    <td><input className="input" value={s.method_note} onChange={(e) => setRow(i, "method_note", e.target.value)} /></td>
                    <td><input type="checkbox" checked={s.enabled} onChange={(e) => setRow(i, "enabled", e.target.checked)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <button className="btn btn-signal btn-sm" style={{ marginTop: 8 }} onClick={() => api.adminSaveMetricRankSettings(settings.map(({ code, label, higher_is_better, enabled, method_note }) => ({ code, label, higher_is_better, enabled, method_note }))).then((r) => { setSettings(r); toast("저장했습니다."); }).catch(err)}>저장</button>
          </>
        )}
      </div>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>지표 권역 순위 미리보기</h3>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input className="input" style={{ width: 140 }} placeholder="지표 코드" value={pv.code} onChange={(e) => setPv({ ...pv, code: e.target.value })} />
          <input className="input" style={{ width: 200 }} placeholder="출처(정확히)" value={pv.source} onChange={(e) => setPv({ ...pv, source: e.target.value })} />
          <input className="input" style={{ width: 100 }} placeholder="기준 연도" value={pv.base_year} onChange={(e) => setPv({ ...pv, base_year: e.target.value.replace(/\D/g, "") })} />
          <button className="btn btn-sm" onClick={() => api.adminMetricRegionPreview(pv).then(setPreview).catch(err)}>미리보기</button>
        </div>
        {preview && (
          <div style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", marginTop: 10 }}>
            {preview.regions.length === 0 && <p className="meta">검증된 값이 없습니다.</p>}
            {preview.regions.map((g) => (
              <div key={g.code}><b>{g.name}</b> <span className="meta">비교 대상 {g.region_total}곳</span>
                <table className="univ-year-table"><tbody>{g.rows.map((r) => <tr key={r.group_id}><td>{r.rank}위</td><td>{r.name}</td><td>{r.value}</td></tr>)}</tbody></table>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  외부 API 동기화
// ══════════════════════════════════════════════════════════════
function SyncTab() {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = () => api.adminUniversitySync().then(setD).catch(err);
  useEffect(() => { load(); }, []);
  if (!d) return <p className="meta">불러오는 중…</p>;
  const run = async () => {
    setBusy(true);
    try {
      const r = await api.adminRunUniversitySync();
      toast(r.status === "skipped" ? `실행하지 않음: ${r.message}` : `동기화 ${r.status} — 추가 ${r.created} · 갱신 ${r.updated} · 실패 ${r.failed}`,
        r.status === "success" ? "ok" : "error");
      load();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>{d.provider}</h3>
        {d.configured ? <div className="notice notice-ok">설정 완료 — 동기화를 실행할 수 있습니다.</div> : (
          <div className="notice notice-error">
            설정 필요: {d.missing.join(", ")}{d.map_error ? ` · ${d.map_error}` : ""}.
            서버 .env 에 넣고 다시 시작하세요(backend/.env.example 참고). 그동안 대학은 직접 입력·CSV 로 넣을 수 있습니다.
          </div>
        )}
        <dl className="adm-kv" style={{ marginTop: 10 }}>
          <div><dt>인증키</dt><dd>{d.has_key ? "설정됨(값은 표시하지 않음)" : "없음"}</dd></div>
          <div><dt>요청 주소</dt><dd>{d.url_set ? "설정됨" : "없음"}</dd></div>
          <div><dt>필드 대응</dt><dd>{Object.keys(d.field_map).length ? Object.entries(d.field_map).map(([k, v]) => `${k}←${v}`).join(", ") : "없음"}</dd></div>
          <div><dt>마지막 성공</dt><dd>{d.last_success ? `${d10(d.last_success.finished_at)} (추가 ${d.last_success.created} · 갱신 ${d.last_success.updated} · 실패 ${d.last_success.failed})` : "없음"}</dd></div>
          <div><dt>마지막 실패</dt><dd>{d.last_failure ? `${d10(d.last_failure.finished_at)} — ${d.last_failure.message}` : "없음"}</dd></div>
          <div><dt>대학 수</dt><dd>{d.universities} (API 에서 온 대학 {d.from_api})</dd></div>
        </dl>
        <button className="btn btn-signal" disabled={busy} onClick={run}>{busy ? "동기화 중…" : "수동 동기화 실행"}</button>
      </div>
      <div className="panel">
        <h3 style={{ marginTop: 0 }}>최근 기록</h3>
        <table className="table">
          <thead><tr><th>시작</th><th>상태</th><th>받음</th><th>추가</th><th>갱신</th><th>실패</th><th>메시지</th></tr></thead>
          <tbody>{d.logs.map((x) => (
            <tr key={x.id}><td>{String(x.started_at).slice(0, 16).replace("T", " ")}</td><td>{({ success: "성공", partial: "일부 성공", failed: "실패", skipped: "건너뜀(설정 필요)", running: "진행 중" })[x.status] || x.status}</td>
              <td>{x.fetched}</td><td>{x.created}</td><td>{x.updated}</td><td>{x.failed}</td><td style={{ fontSize: 12 }}>{x.message}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  학교의 대학 등록 요청
// ══════════════════════════════════════════════════════════════
function RequestsTab() {
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState(null);
  const [link, setLink] = useState({});
  const load = () => api.adminUniversityRequests(status).then(setRows).catch(err);
  useEffect(() => { load(); }, [status]);
  const decide = (r, approve) => {
    const note = approve ? "" : window.prompt("반려 사유(학교 화면에 보입니다)", "") ;
    if (!approve && note === null) return;
    api.adminDecideUniversityRequest(r.id, { approve, university_id: link[r.id] || null, note: note || "" })
      .then((x) => { toast(approve ? `등록했습니다. 연결된 진학 행 ${x.linked_records}개` : "반려했습니다."); load(); }).catch(err);
  };
  return (
    <div className="panel">
      <select className="select" value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="pending">검토 중</option><option value="approved">등록됨</option><option value="rejected">반려</option><option value="">전체</option>
      </select>
      {!rows ? <p className="meta">불러오는 중…</p> : rows.length === 0 ? <p className="meta">요청이 없습니다.</p> : (
        <table className="table" style={{ marginTop: 10 }}>
          <thead><tr><th>학교</th><th>요청 대학</th><th>유형·지역</th><th>홈페이지·메모</th><th>상태</th><th>처리</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}>
              <td>{r.school_name}</td><td><b>{r.name}</b></td><td>{r.university_type_label} · {r.region_label}</td>
              <td style={{ fontSize: 12 }}>{r.homepage}<div>{r.note}</div></td><td>{r.status_label}</td>
              <td>{r.status === "pending" && (
                <div style={{ display: "grid", gap: 6, minWidth: 220 }}>
                  <UnivPickerInline value={link[r.id]} placeholder="이미 있는 대학이면 골라 연결" onPick={(u) => setLink({ ...link, [r.id]: u.id })} />
                  <div className="row" style={{ gap: 6 }}>
                    <button className="btn btn-signal btn-sm" onClick={() => decide(r, true)}>{link[r.id] ? "골라 연결" : "새로 등록"}</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => decide(r, false)}>반려</button>
                  </div>
                </div>
              )}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════
//  학교 진학 실적 검토
// ══════════════════════════════════════════════════════════════
function ReviewTab() {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [sel, setSel] = useState(null);
  const load = () => api.adminAdmissionReview(q).then(setRows).catch(err);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [q]);
  const open = (sid) => api.adminAdmissionReviewDetail(sid).then(setSel).catch(err);
  const hold = (h) => {
    const reason = h ? window.prompt("보류 사유(학교 화면에 그대로 보입니다)", "") : "";
    if (h && !reason) return;
    api.adminAdmissionHold(sel.school.id, h, reason || "").then(() => { toast(h ? "보류했습니다." : "보류를 풀었습니다."); open(sel.school.id); load(); }).catch(err);
  };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <input className="input" style={{ maxWidth: 240 }} placeholder="학교명 검색" value={q} onChange={(e) => setQ(e.target.value)} />
        {!rows ? <p className="meta">불러오는 중…</p> : (
          <table className="table" style={{ marginTop: 10 }}>
            <thead><tr><th>학교</th><th>연도</th><th>대학별 행(인원)</th><th>미연결 행</th><th>공개 범위</th><th>관리자 보류</th><th>지금 공개</th><th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.school_id}>
                <td>{r.school_name}{!r.has_perk && <div className="meta" style={{ fontSize: 11 }}>프리미엄 아님</div>}</td>
                <td>{r.years.join(", ") || "—"}</td><td>{r.record_rows} ({r.record_total}명)</td><td>{r.unlinked_rows}</td>
                <td>{r.visibility_label}</td><td>{r.admin_hold ? `보류 — ${r.admin_hold_reason}` : "—"}</td>
                <td>{r.public_now ? "예" : "아니오"}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => open(r.school_id)}>보기</button></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {sel && (
        <div className="panel" style={{ border: "2px solid var(--signal)" }}>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <h3 style={{ margin: 0 }}>{sel.school.name}</h3>
            <div className="row" style={{ gap: 6 }}>
              <Link className="btn btn-ghost btn-sm" to={`/schools/${sel.school.id}/admission`}>공개 화면</Link>
              {sel.settings.admin_hold
                ? <button className="btn btn-signal btn-sm" onClick={() => hold(false)}>보류 풀기</button>
                : <button className="btn btn-ghost btn-sm" onClick={() => hold(true)}>보류(반려)</button>}
              <button className="btn btn-ghost btn-sm" onClick={() => setSel(null)}>닫기</button>
            </div>
          </div>
          {sel.warnings.length > 0 && <ul className="notice notice-info" style={{ paddingLeft: 24 }}>{sel.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
          <h4>연도별 기본 통계</h4>
          <table className="table"><thead><tr><th>연도</th><th>졸업생</th><th>진학</th><th>취업</th><th>기타</th><th>진학률</th><th>취업률</th><th>공개</th></tr></thead>
            <tbody>{sel.stats.map((s) => <tr key={s.year}><td>{s.year}</td><td>{s.total_graduates}</td><td>{s.admission_count}</td><td>{s.employment_count}</td><td>{s.other_count}</td><td>{s.admission_rate ?? "—"}%</td><td>{s.employment_rate ?? "—"}%</td><td>{s.is_published ? "예" : "아니오"}</td></tr>)}</tbody>
          </table>
          <h4>대학별 진학 ({sel.records.length}행)</h4>
          <div className="nm-table-wrap" style={{ maxHeight: 320, overflow: "auto" }}>
            <table className="table"><thead><tr><th>연도</th><th>대학</th><th>연결</th><th>학과</th><th>인원</th><th>공개</th></tr></thead>
              <tbody>{sel.records.map((r) => <tr key={r.id}><td>{r.year}</td><td>{r.university_name}</td><td>{r.university_id ? `#${r.university_id}` : "미연결"}</td><td>{r.department_name}</td><td>{r.student_count}</td><td>{r.is_published ? "예" : "아니오"}</td></tr>)}</tbody>
            </table>
          </div>
          <h4>변경 이력</h4>
          <div style={{ maxHeight: 260, overflow: "auto" }}>
            <table className="table"><thead><tr><th>일시</th><th>누가</th><th>대상</th><th>동작</th><th>사유</th></tr></thead>
              <tbody>{sel.changes.map((c) => <tr key={c.id}><td>{String(c.created_at).slice(0, 16).replace("T", " ")}</td><td>{c.actor_role}</td><td>{c.entity} {c.entity_id}</td><td>{c.action}</td><td>{c.reason}</td></tr>)}</tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
