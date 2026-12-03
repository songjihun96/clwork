import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import Help from "../components/Help";

/** 학생 명단(학교 계정).
 *  2026-12-01 사용자 요청: 선생님 권한 주는 곳을 찾기 쉽게 따로 메뉴로 — 선생님 계정·담당 과목은
 *  위쪽 메뉴 '선생님 권한'(SchoolTeachers, /school/teachers)으로 옮기고, 이 화면(학급·과목)은 학생 명단만 남겼다.
 *  예전에는 '이용권' 화면의 탭이었다가 따로 뺐었다. 선생님 계정 탭은 원래 UDJ 자체 화면에 있던 것을 옮겨 왔다 —
 *  계정 원본은 여전히 UDJ 뿐이라 그 화면도 매 요청을 그대로 전달만 한다. */
export default function SchoolClasses() {
  return (
    <div className="wrap page" style={{ maxWidth: 860 }}>
      <span className="label">학교 관리</span>
      <h1>학생 명단</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        기록해에 들어온 우리 학교 학생을 확인합니다. 선생님 권한 주기·담당 학급·담당 과목은{" "}
        <Link to="/school/teachers">선생님 권한</Link> 메뉴에서 합니다.
      </p>
      <div style={{ marginTop: 16 }}><RosterTab /></div>
    </div>
  );
}

/** 선생님 권한(학교 계정) — 선생님 권한 부여·담당 학급(선생님 계정 탭)과 담당 과목·엑셀 일괄 등록(담당 과목 탭).
 *  2026-12-01 '학급·과목' 안 탭에서 독립 메뉴로 뺐다(찾기 어렵다는 요청). */
export function SchoolTeachers() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "subjects" ? "subjects" : "accounts";
  const tabs = [["accounts", "선생님 계정 · 권한 부여"], ["subjects", "담당 과목 · 엑셀 등록"]];

  return (
    <div className="wrap page" style={{ maxWidth: 860 }}>
      <span className="label">학교 관리</span>
      <h1>선생님 권한</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        우리 학교 선생님에게 기록해 선생님 권한을 주고, 담당 학급과 담당 과목을 정합니다.
        여러 선생님의 담당 과목은 엑셀로 한꺼번에 올릴 수 있습니다.
      </p>

      <div className="row" style={{ gap: 6, margin: "16px 0" }}>
        {tabs.map(([k, label]) => (
          <button key={k} className={`btn btn-sm ${tab === k ? "" : "btn-ghost"}`}
            onClick={() => setParams(k === "accounts" ? {} : { tab: k }, { replace: true })}>{label}</button>
        ))}
      </div>

      {tab === "accounts" && <AccountsTab />}
      {tab === "subjects" && <SubjectsTab />}
    </div>
  );
}

function AccountsTab() {
  const [teachers, setTeachers] = useState(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState(null);   // { mode: "grant"|"edit", user }
  const [className, setClassName] = useState("");

  const load = () => api.teacherAccounts().then(setTeachers).catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { load(); }, []);

  const search = async () => {
    if (q.trim().length < 2) return setMsg({ type: "error", text: "2글자 이상 입력해주세요." });
    setBusy(true); setMsg(null);
    try { setResults(await api.searchTeacherAccounts(q.trim())); }
    catch (e) { setMsg({ type: "error", text: e.message }); }
    finally { setBusy(false); }
  };

  const openGrant = (u) => { setClassName(""); setTarget({ mode: "grant", user: u }); };
  const openEdit = (t) => { setClassName(t.class_name || ""); setTarget({ mode: "edit", user: t }); };

  const confirmTarget = async () => {
    setMsg(null);
    try {
      if (target.mode === "grant") {
        await api.grantTeacherAccount(target.user.id, className);
        setMsg({ type: "ok", text: `${target.user.name} 님에게 선생님 권한을 부여했습니다.` });
        setResults(null); setQ("");
      } else {
        await api.updateTeacherAccount(target.user.id, { class_name: className });
        setMsg({ type: "ok", text: "담당 학급을 변경했습니다." });
      }
      setTarget(null); load();
    } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  const toggle = async (t) => {
    try { await api.updateTeacherAccount(t.id, { is_active: !t.is_active }); load(); }
    catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  const revoke = async (t) => {
    if (!window.confirm(`${t.name} 선생님의 권한을 해제할까요?\n계정은 삭제되지 않고 일반 사용자로 돌아갑니다.`)) return;
    try { await api.revokeTeacherAccount(t.id); load(); }
    catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  if (!teachers) return <p className="meta">불러오는 중…</p>;

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="panel">
        <b>선생님 권한 부여</b>
        <p className="meta" style={{ marginTop: 4, lineHeight: 1.6 }}>
          선생님이 먼저 우리동네 직업계고에 일반 회원가입을 한 뒤, 그 계정을 아래에서
          찾아 선생님 권한을 부여하세요. 비밀번호는 선생님 본인이 정한 것을 그대로
          쓰므로 학교가 따로 관리할 필요가 없습니다.
        </p>
        <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <input className="input" style={{ flex: 1, minWidth: 220 }} value={q}
            placeholder="이메일 / 이름 / 연락처"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className="btn btn-sm" onClick={search} disabled={busy}>
            {busy ? "검색 중…" : "검색"}
          </button>
        </div>

        {results && (
          <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
            {results.length === 0 ? (
              <p className="meta">검색 결과가 없습니다. 선생님이 회원가입을 했는지 확인해 주세요.</p>
            ) : results.map((u) => (
              <div key={u.id} className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{u.name}</div>
                  <div className="meta">{u.email}{u.phone ? ` · ${u.phone}` : ""}</div>
                </div>
                {u.is_our_teacher ? (
                  <span className="badge badge-done">이미 우리 학교 선생님</span>
                ) : u.other_school ? (
                  <span className="badge">다른 학교 선생님</span>
                ) : (
                  <button className="btn btn-sm" onClick={() => openGrant(u)}>선생님 권한 부여</button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {target && (
        <div className="panel" style={{ borderColor: "var(--accent, var(--signal))" }}>
          <b>{target.mode === "grant" ? `${target.user.name} 님에게 권한 부여` : `${target.user.name} 선생님 학급 변경`}</b>
          <div className="field" style={{ marginTop: 10, maxWidth: 260 }}>
            <label className="label">담당 학급 (예: 2학년 3반)</label>
            <input className="input" value={className} onChange={(e) => setClassName(e.target.value)} />
          </div>
          <div className="row" style={{ gap: 8, marginTop: 12 }}>
            <button className="btn btn-sm" onClick={confirmTarget}>
              {target.mode === "grant" ? "권한 부여" : "학급 저장"}
            </button>
            <button className="btn btn-sm btn-ghost" onClick={() => setTarget(null)}>취소</button>
          </div>
        </div>
      )}

      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}

      <div className="panel">
        <b>우리 학교 선생님 ({teachers.length})</b>
        {teachers.length === 0 ? (
          <p className="meta" style={{ marginTop: 10 }}>아직 등록된 선생님이 없습니다.</p>
        ) : (
          <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
            {teachers.map((t) => (
              <div key={t.id} className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>
                    {t.name} <span className="meta">{t.class_name}</span>
                    {!t.is_active && <span className="badge" style={{ marginLeft: 6 }}>정지됨</span>}
                  </div>
                  <div className="meta">{t.email}</div>
                </div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  <button className="btn btn-sm btn-ghost" onClick={() => openEdit(t)}>학급 변경</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => toggle(t)}>{t.is_active ? "정지" : "활성화"}</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => revoke(t)}>권한 해제</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function RosterTab() {
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [offset, setOffset] = useState(0);
  const LIMIT = 20;

  useEffect(() => {
    api.schoolStudents({ q, limit: LIMIT, offset })
      .then(setData).catch(() => setData({ total: 0, items: [] }));
  }, [q, offset]);

  useEffect(() => { setOffset(0); }, [q]);

  if (!data) return <p className="meta">불러오는 중…</p>;

  const page = Math.floor(offset / LIMIT) + 1;
  const last = Math.max(1, Math.ceil(data.total / LIMIT));

  return (
    <div className="panel">
      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <b>학생 {data.total}명</b>
        <input className="input" value={term} style={{ maxWidth: 220 }}
          placeholder="이름·반으로 찾기"
          onChange={(e) => setTerm(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && setQ(term)} />
        <button className="btn btn-sm" onClick={() => setQ(term)}>찾기</button>
      </div>

      {data.items.length === 0 ? (
        <p className="meta" style={{ marginTop: 12 }}>
          {q ? "찾는 학생이 없습니다." : "등록된 학생이 없습니다."}
        </p>
      ) : (
        <>
          <table style={{ width: "100%", fontSize: 13.5, marginTop: 12 }}>
            <thead>
              <tr style={{ color: "var(--steel-light)", textAlign: "left" }}>
                <th>이름</th><th>학년·반</th>
                <th>재학생 인증<Help text="담당 선생님이 기록해 '재학생 인증' 메뉴에서 인증하는 절차입니다. 인증돼야 학생이 일지를 선생님께 제출할 수 있습니다." /></th>
                <th>이용권</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((s) => (
                <tr key={s.user_id}>
                  <td style={{ padding: "6px 0" }}>{s.name}</td>
                  <td>{s.class_name || (s.grade ? `${s.grade}학년` : "—")}</td>
                  <td>{s.verified
                    ? <span className="badge badge-done">인증됨</span>
                    : <span className="meta">미인증</span>}</td>
                  <td>{s.has_seat
                    ? <span className="badge badge-done">이용 중</span>
                    : <span className="meta">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="row" style={{ gap: 10, marginTop: 14, alignItems: "center" }}>
            <button className="btn btn-sm" disabled={offset === 0}
              onClick={() => setOffset(offset - LIMIT)}>이전</button>
            <span className="meta">{page} / {last} 쪽</span>
            <button className="btn btn-sm" disabled={offset + LIMIT >= data.total}
              onClick={() => setOffset(offset + LIMIT)}>다음</button>
          </div>
        </>
      )}

      <p className="meta" style={{ marginTop: 12, lineHeight: 1.7 }}>
        재학생 인증은 담당 선생님이 기록해의 <b>재학생 인증</b> 메뉴에서 합니다.
        인증한 선생님의 학급 학생이 됩니다.
        인증되지 않은 학생도 이용권은 받을 수 있지만, 일지를 선생님께 제출하려면
        인증이 필요합니다.
      </p>
    </div>
  );
}

function SubjectsTab() {
  const [teachers, setTeachers] = useState(null);
  const [picked, setPicked] = useState(null);       // 선택한 선생님
  const [subjectList, setSubjectList] = useState([]); // 그 선생님의 담당 과목
  const [options, setOptions] = useState([]);         // 학교 전체 과목 목록
  const [addId, setAddId] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadTeachers = () =>
    api.schoolTeachers().then(setTeachers).catch((e) => setMsg({ type: "error", text: e.message }));

  useEffect(() => {
    loadTeachers();
    api.journalSubjects().then((s) => setOptions(s?.subject_options || [])).catch(() => {});
  }, []);

  const openTeacher = (t) => {
    setPicked(t);
    setMsg(null);
    api.teacherSubjects(t.id).then(setSubjectList).catch((e) => setMsg({ type: "error", text: e.message }));
  };

  const add = async () => {
    if (!picked || !addId) return;
    setBusy(true); setMsg(null);
    try {
      await api.addTeacherSubject(picked.id, parseInt(addId, 10));
      setAddId("");
      openTeacher(picked);
      loadTeachers();
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const remove = async (assignmentId) => {
    setBusy(true); setMsg(null);
    try {
      await api.removeTeacherSubject(picked.id, assignmentId);
      openTeacher(picked);
      loadTeachers();
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  if (!teachers) return <p className="meta">불러오는 중…</p>;

  return (
    <div style={{ display: "grid", gap: 14 }}>
    <ExcelImport onDone={() => { loadTeachers(); if (picked) openTeacher(picked); }} />
    <div className="row" style={{ gap: 14, alignItems: "flex-start", flexWrap: "wrap" }}>
      <div className="panel" style={{ flex: "1 1 260px", minWidth: 240 }}>
        <b>선생님 {teachers.length}명</b>
        <p className="meta" style={{ marginTop: 4, lineHeight: 1.6 }}>
          담당 학급은 위 <b>선생님 계정</b> 탭에서 정합니다. 여기서는
          수업일지를 볼 수 있는 <b>담당 과목</b>
          <Help text="담임 학급(1명당 1개)과 별개 개념입니다. 담당 과목으로 정해두면 담임이 아니어도 학생이 그 과목으로 제출한 수업일지를 볼 수 있습니다. 한 선생님이 여러 과목을 맡을 수 있습니다." />
          만 정합니다.
        </p>
        {teachers.length === 0 ? (
          <p className="meta" style={{ marginTop: 10 }}>등록된 선생님이 없습니다.</p>
        ) : (
          <div style={{ display: "grid", gap: 6, marginTop: 10 }}>
            {teachers.map((t) => (
              <button key={t.id}
                className={`btn btn-sm ${picked?.id === t.id ? "" : "btn-ghost"}`}
                style={{ justifyContent: "space-between", display: "flex" }}
                onClick={() => openTeacher(t)}>
                <span>{t.name}{t.class_name ? ` · ${t.class_name} 담임` : ""}</span>
                <span className="meta">담당 과목 {t.subject_count}개</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="panel" style={{ flex: "1 1 300px", minWidth: 260 }}>
        {!picked ? (
          <p className="meta">왼쪽에서 선생님을 골라주세요.</p>
        ) : (
          <>
            <b>{picked.name} 선생님 담당 과목</b>
            <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
              <select className="select" value={addId} style={{ maxWidth: 220 }}
                onChange={(e) => setAddId(e.target.value)}>
                <option value="">과목 선택</option>
                {options
                  .filter((o) => !subjectList.some((s) => s.subject_id === o.id))
                  .map((o) => (
                    <option key={o.id} value={o.id}>
                      {[o.department, o.grade ? `${o.grade}학년` : "", o.name]
                        .filter(Boolean).join(" · ")}
                    </option>
                  ))}
              </select>
              <button className="btn btn-sm btn-primary" onClick={add} disabled={busy || !addId}>
                추가
              </button>
            </div>

            {subjectList.length === 0 ? (
              <p className="meta" style={{ marginTop: 12 }}>아직 담당 과목이 없습니다.</p>
            ) : (
              <div style={{ display: "grid", gap: 6, marginTop: 12 }}>
                {subjectList.map((s) => (
                  <div key={s.id} className="row"
                    style={{ justifyContent: "space-between", alignItems: "center" }}>
                    <span>
                      {[s.department, s.grade ? `${s.grade}학년` : "", s.subject_name]
                        .filter(Boolean).join(" · ")}
                    </span>
                    <button className="btn btn-sm btn-ghost" onClick={() => remove(s.id)}
                      disabled={busy}>제거</button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
        {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 12 }}>{msg.text}</div>}
      </div>
    </div>
    </div>
  );
}

/** 엑셀로 선생님 권한 + 담당 과목 한꺼번에(2026-12-01).
 *  양식(선생님 이메일 · 담당 과목)을 받아 채워 올리면 먼저 미리보기 → [등록하기]로 반영.
 *  아직 우리 학교 선생님이 아닌 가입 계정에는 선생님 권한도 함께 준다. 엑셀에 없는 과목은 지우지 않는다. */
function ExcelImport({ onDone }) {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [inputKey, setInputKey] = useState(0);

  const run = async (dryRun, f = file) => {
    if (!f) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.importTeacherSubjects(f, dryRun);
      setResult(r);
      if (!dryRun) {
        const s = r.summary;
        setMsg({ type: s.error ? "info" : "ok",
          text: `${s.ok}명 등록했습니다(선생님 권한 ${s.grant}명, 과목 ${s.subjects}개).`
            + (s.error ? ` ${s.error}명은 아래 사유로 빠졌습니다.` : "") });
        setFile(null); setInputKey((k) => k + 1);
        onDone && onDone();
      }
    } catch (e) {
      setResult(null);
      setMsg({ type: "error", text: e.message });
    } finally { setBusy(false); }
  };

  const pick = (e) => {
    const f = e.target.files?.[0] || null;
    setFile(f); setResult(null); setMsg(null);
    if (f) run(true, f);
  };

  const template = async () => {
    try { await api.teacherSubjectTemplate(); } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  const s = result?.summary;
  return (
    <div className="panel">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <b>엑셀로 한꺼번에 등록</b>
        <button className="btn btn-sm btn-ghost" onClick={template}>양식 내려받기</button>
      </div>
      <p className="meta" style={{ marginTop: 4, lineHeight: 1.6 }}>
        양식에 <b>선생님 이메일</b>과 <b>담당 과목</b>을 적어 올리면, 먼저 미리보기를 보여 드립니다.
        아직 우리 학교 선생님이 아닌 이메일에는 선생님 권한도 함께 줍니다(선생님이 먼저 회원가입해 있어야 합니다).
        엑셀에 없는 과목은 지우지 않습니다.
      </p>
      <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
        <input key={inputKey} type="file" accept=".xlsx,.csv" onChange={pick} disabled={busy} />
        {busy && <span className="meta">확인하는 중…</span>}
      </div>

      {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 12 }}>{msg.text}</div>}

      {result && (
        <div style={{ marginTop: 12 }}>
          <div className="meta" style={{ marginBottom: 6 }}>
            {result.dry_run ? "미리보기" : "등록 결과"} · 선생님 {s.teachers}명 중 <b>{s.ok}명 {result.dry_run ? "등록 가능" : "등록"}</b>
            {s.grant ? ` (선생님 권한 ${result.dry_run ? "줄" : "준"} 분 ${s.grant}명)` : ""}
            {` · 과목 ${s.subjects}개`}
            {s.error ? <> · <span style={{ color: "var(--danger, #b4232c)" }}>{s.error}명 확인 필요</span></> : null}
          </div>
          <div style={{ overflowX: "auto" }}>
            <table className="table" style={{ width: "100%", fontSize: 13 }}>
              <thead><tr><th>줄</th><th>이메일</th><th>이름</th><th>담당 과목</th><th>결과</th></tr></thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.rows.join(",") + r.email}>
                    <td className="meta">{r.rows.join(", ")}</td>
                    <td>{r.email || <span className="meta">(비어 있음)</span>}</td>
                    <td>{r.name || <span className="meta">-</span>}</td>
                    <td>{r.subjects.length ? r.subjects.join(", ") : <span className="meta">-</span>}</td>
                    <td style={{ color: r.status === "ok" ? "inherit" : "var(--danger, #b4232c)" }}>
                      {r.status === "ok" && r.action === "grant" ? <span className="badge" style={{ marginRight: 4 }}>권한 부여</span> : null}
                      {r.message}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.dry_run && (
            <div className="row" style={{ gap: 8, marginTop: 10 }}>
              <button className="btn btn-sm" onClick={() => run(false)} disabled={busy || !s.ok}>
                {busy ? "등록하는 중…" : `${s.ok}명 등록하기`}
              </button>
              <button className="btn btn-sm btn-ghost" onClick={() => { setResult(null); setFile(null); setInputKey((k) => k + 1); }}>
                취소
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
