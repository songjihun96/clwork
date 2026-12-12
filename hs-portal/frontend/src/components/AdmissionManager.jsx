import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { errMsg, okMsg } from "../toast";

/* 학교 관리 → 취업/진학 정보 탭.
 * 프리미엄이 아니면 안내 화면만 보인다. 이건 화면 편의일 뿐이고, 실제로
 * 막는 것은 서버다(모든 관리 API 가 플랜 혜택을 다시 확인한다). */

const CUR_YEAR = new Date().getFullYear();
// 졸업은 2월이라 3월 전에는 작년 졸업생이 가장 최근이다.
const DEFAULT_YEAR = new Date().getMonth() < 2 ? CUR_YEAR - 1 : CUR_YEAR;

const EMPTY_STAT = {
  total_graduates: "", four_year_count: "", junior_college_count: "", other_higher_count: "",
  employment_count: "", other_count: "", same_field_count: "", diff_field_count: "",
  is_published: true,
};
const EMPTY_ROW = {
  university_id: null,
  university_name: "", university_type: "4_YEAR", region: "SEOUL", department_name: "",
  department_category: "ENGINEERING", admission_type: "", student_count: "",
};

/* 2026-11-30 학과별 진학·취업. 학교 계정은 위에서 '학교 전체 / ○○과' 를 골라
 * 입력하고, 학과 선생님 계정은 담당 학과로 고정된다(서버가 막는다). 학과 숫자는
 * 학교 전체 숫자와 따로 넣는다 — 더해서 만들지 않는다. */
export default function AdmissionManager({ onUpgrade }) {
  const [access, setAccess] = useState(null);
  const [dash, setDash] = useState(null);
  const [dept, setDept] = useState("");
  const [year, setYear] = useState(DEFAULT_YEAR);
  const [section, setSection] = useState("stats");
  const [msg, setMsg] = useState(null);

  const loadDash = (d = dept) =>
    api.admissionDashboard(d).then((r) => {
      setDash(r);
      return r;
    }).catch((e) => setMsg(errMsg(e.message)));

  useEffect(() => {
    api.admissionAccess().then((a) => {
      setAccess(a);
      const d0 = a.role === "teacher" ? a.department : "";
      setDept(d0);
      if (a.allowed && !a.needs_department) {
        loadDash(d0).then((d) => d?.years?.[0] && setYear(d.years[0].year));
      }
    }).catch((e) => setMsg(errMsg(e.message)));
  }, []);

  const switchDept = (d) => {
    setDept(d);
    setMsg(null);
    setDash(null);
    if (section === "depts" || section === "teachers") setSection("stats");
    loadDash(d).then((r) => r?.years?.[0] && setYear(r.years[0].year));
  };

  if (!access) return <div className="empty"><p>{msg?.text || "불러오는 중…"}</p></div>;
  const isTeacher = access.role === "teacher";
  if (!access.allowed) {
    return isTeacher
      ? <div className="panel"><p>우리 학교가 프리미엄 플랜이 아니라 진학·취업 정보를 입력할 수 없습니다. 학교 담당자에게 문의해 주세요.</p></div>
      : <SalesPanel access={access} onUpgrade={onUpgrade} />;
  }
  if (access.needs_department) {
    return (
      <div className="panel">
        <h3>담당 학과가 정해지지 않았습니다</h3>
        <p className="adm-note">
          학교 계정의 [학교 관리 → 취업/진학 정보 → 선생님 계정]에서 담당 학과를 정하면
          그 학과의 진학·취업 정보를 입력할 수 있습니다. 학교 담당자에게 요청해 주세요.
        </p>
      </div>
    );
  }
  if (!dash) return <div className="empty"><p>{msg?.text || "불러오는 중…"}</p></div>;

  const L = dash.labels;
  const scopeLabel = dept || "학교 전체";
  const yearRow = dash.years.find((y) => y.year === year);
  const vocational = dash.settings.effective_school_type === "VOCATIONAL_HIGH";
  const yearOptions = Array.from(new Set([...dash.years.map((y) => y.year), DEFAULT_YEAR, year]))
    .sort((a, b) => b - a);
  const departments = dash.scope.departments || [];

  const sections = [
    ["stats", "졸업생 기본 통계"],
    ["records", "주요대학 진학 데이터"],
    ["employment", "취업 데이터"],
    ["employers", "주요 취업처"],
    ["import", "Excel 일괄 업로드"],
    ["settings", dept ? "학과 공개 설정" : "공개 설정"],
    ...(!isTeacher && !dept ? [["depts", "학과별 현황"], ["teachers", "선생님 계정"]] : []),
  ];

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <ScopeBar isTeacher={isTeacher} dept={dept} departments={departments}
        onChange={switchDept} schoolName={dash.school.name} />

      <Dashboard dash={dash} year={year} setYear={setYear} yearOptions={yearOptions}
        yearRow={yearRow} vocational={vocational} dept={dept} />

      {dash.settings.admin_hold && (
        <div className="notice notice-error" role="status">
          <b>관리자 검토 보류 중</b> — 공개 범위와 상관없이 학생·방문자에게 보이지 않습니다.
          사유: {dash.settings.admin_hold_reason || "—"} · 고친 뒤 운영진(news@sinmoon.net)에 알려 주세요.
        </div>
      )}

      <div className="adm-subtabs" role="tablist">
        {sections.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={section === k}
            className={`btn btn-sm ${section === k ? "btn-primary" : "btn-ghost"}`}
            onClick={() => { setSection(k); setMsg(null); }}>
            {label}
          </button>
        ))}
      </div>

      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}

      {section === "stats" && (
        <StatForm key={`${dept}-${year}`} year={year} stat={yearRow?.stat} vocational={vocational}
          dept={dept} scopeLabel={scopeLabel} onSaved={() => loadDash()} setMsg={setMsg} />
      )}
      {section === "records" && (
        <RecordsSection key={dept} year={year} L={L} dept={dept} scopeLabel={scopeLabel}
          reload={loadDash} setMsg={setMsg} />
      )}
      {section === "employment" && (
        <EmploymentForm key={`${dept}-${year}`} year={year} L={L} current={yearRow?.employment || {}}
          stat={yearRow?.stat} dept={dept} scopeLabel={scopeLabel} reload={loadDash} setMsg={setMsg} />
      )}
      {section === "employers" && (
        <div className="panel">
          <h3>{dept ? `${dept} 주요 취업처` : "주요 취업처"}</h3>
          <EmployersEditor key={dept} initial={dash.major_employers || []}
            onSave={async (items) => {
              await api.saveAdmissionEmployers(items, dept);
              await loadDash();
            }} setMsg={setMsg} />
        </div>
      )}
      {section === "import" && <ImportSection key={dept} dept={dept} reload={loadDash} setMsg={setMsg} />}
      {section === "settings" && !dept && (
        <SettingsForm dash={dash} L={L} reload={loadDash} setMsg={setMsg} />
      )}
      {section === "settings" && dept && (
        <DeptSettingsForm key={dept} dash={dash} L={L} isTeacher={isTeacher}
          reload={loadDash} setMsg={setMsg} />
      )}
      {section === "depts" && (
        <DeptOverview departments={departments} L={L} onOpen={switchDept}
          reload={loadDash} setMsg={setMsg} />
      )}
      {section === "teachers" && <TeachersSection departments={departments} reload={loadDash} setMsg={setMsg} />}
    </div>
  );
}

/** 입력 범위 — 학교 계정은 '학교 전체'와 학과 가운데 고르고, 선생님은 담당 학과만 보인다. */
function ScopeBar({ isTeacher, dept, departments, onChange, schoolName }) {
  if (isTeacher) {
    return (
      <div className="panel adm-scope">
        <span className="label">{schoolName} · 담당 학과</span>
        <h3 style={{ margin: "4px 0 0" }}>{dept} 진학·취업 정보 입력</h3>
        <p className="adm-note" style={{ margin: "6px 0 0" }}>
          담당 학과 졸업생의 숫자만 넣습니다. 공개 여부는 학교 계정이 정합니다.
        </p>
      </div>
    );
  }
  return (
    <div className="panel adm-scope">
      <div style={{ display: "flex", gap: 10, alignItems: "end", flexWrap: "wrap" }}>
        <div className="field" style={{ margin: 0 }}>
          <label className="label" htmlFor="adm-scope">입력 범위</label>
          <select id="adm-scope" className="select" value={dept} onChange={(e) => onChange(e.target.value)}>
            <option value="">학교 전체</option>
            {departments.map((d) => (
              <option key={d.name} value={d.name}>{d.name}{d.listed ? "" : " (학과 목록에 없음)"}</option>
            ))}
          </select>
        </div>
        <p className="adm-note" style={{ margin: 0, flex: "1 1 260px" }}>
          {dept
            ? `${dept} 졸업생만의 숫자를 넣습니다. 학교 전체 숫자와 따로 저장되고, 공개 범위도 학과마다 따로 정합니다.`
            : departments.length
              ? "학교 전체 졸업생 숫자입니다. 학과별 숫자는 위에서 학과를 고르거나 학과 선생님 계정을 만들어 입력하세요."
              : "학과별로 입력하려면 [학교 정보] 탭의 학과 목록을 먼저 채워 주세요."}
        </p>
      </div>
    </div>
  );
}

const VIS_HELP = {
  PUBLIC: "누구나 볼 수 있습니다.",
  MEMBERS: "로그인한 회원만 봅니다.",
  STUDENTS: "우리 학교 재학생(인증)만 봅니다.",
  PRIVATE: "학교 계정·선생님만 미리 볼 수 있습니다.",
};

/** 학과 공개 범위. 학교 계정만 바꾸고, 선생님에게는 지금 상태만 보여 준다. */
function DeptSettingsForm({ dash, L, isTeacher, reload, setMsg }) {
  const cur = dash.dept_setting || { visibility: "PRIVATE" };
  const [vis, setVis] = useState(cur.visibility);
  const dept = dash.scope.department;
  const save = async () => {
    try {
      await api.saveAdmissionDeptSettings(dept, vis);
      setMsg(okMsg(`${dept} 공개 범위를 저장했습니다.`));
      reload();
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  if (isTeacher) {
    return (
      <div className="panel">
        <h3>{dept} 공개 상태</h3>
        <p>현재 <b>{L.visibility.find((v) => v.key === cur.visibility)?.label || cur.visibility}</b> — {VIS_HELP[cur.visibility]}</p>
        <p className="adm-note">공개 범위는 학교 계정이 정합니다. 숫자를 다 넣었으면 학교 담당자에게 공개를 요청해 주세요.</p>
      </div>
    );
  }
  return (
    <div className="panel">
      <h3>{dept} 공개 설정</h3>
      <fieldset className="adm-radio">
        <legend className="label">공개 범위 (학과마다 따로)</legend>
        {L.visibility.map((v) => (
          <label key={v.key}>
            <input type="radio" name="dept-vis" checked={vis === v.key} onChange={() => setVis(v.key)} />
            {v.label}
          </label>
        ))}
      </fieldset>
      <p className="adm-note">
        {VIS_HELP[vis]} 학교 전체 공개 범위와 상관없이 이 학과에만 적용됩니다.
        학과 화면은 검색엔진에 싣지 않습니다. 관리자 검토 보류 중이면 학과 화면도 보이지 않습니다.
      </p>
      <button className="btn btn-signal" style={{ marginTop: 8 }} onClick={save}>저장</button>
    </div>
  );
}

/** 학과별 현황 — 학과마다 입력 상태·담당 선생님·공개 범위를 한눈에 보고 바로 바꾼다. */
function DeptOverview({ departments, L, onOpen, reload, setMsg }) {
  const [busy, setBusy] = useState("");
  if (!departments.length) {
    return (
      <div className="panel">
        <h3>학과별 현황</h3>
        <p className="adm-empty">학교 정보의 학과 목록이 비어 있습니다. [학교 정보] 탭에서 학과를 먼저 적어 주세요.</p>
      </div>
    );
  }
  const change = async (d, v) => {
    setBusy(d.name);
    try {
      await api.saveAdmissionDeptSettings(d.name, v);
      setMsg(okMsg(`${d.name} 공개 범위를 '${L.visibility.find((x) => x.key === v)?.label}'(으)로 바꿨습니다.`));
      await reload("");
    } catch (e) { setMsg(errMsg(e.message)); } finally { setBusy(""); }
  };
  return (
    <div className="panel">
      <h3>학과별 현황</h3>
      <p className="adm-note">
        학과마다 졸업생 숫자를 따로 넣고 공개 범위도 따로 정합니다. 학과는 처음에 비공개입니다 —
        숫자를 확인한 뒤 공개로 바꿔 주세요.
      </p>
      <div className="adm-table-wrap">
        <table className="table">
          <thead>
            <tr><th>학과</th><th>기본 통계</th><th>대학 행</th><th>담당 선생님</th><th>공개 범위</th><th /></tr>
          </thead>
          <tbody>
            {departments.map((d) => (
              <tr key={d.name}>
                <td>{d.name}{!d.listed && <span className="badge badge-muted" style={{ marginLeft: 6 }}>목록에 없음</span>}</td>
                <td>{d.stat_years ? `${d.stat_years}개년` : "—"}</td>
                <td>{d.record_rows ? `${d.record_rows}행` : "—"}</td>
                <td>{d.teachers.length ? d.teachers.join(", ") : <span className="adm-hint">없음</span>}</td>
                <td>
                  <select className="select" aria-label={`${d.name} 공개 범위`} value={d.visibility}
                    disabled={busy === d.name} onChange={(e) => change(d, e.target.value)}>
                    {L.visibility.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
                  </select>
                </td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => onOpen(d.name)}>입력하기</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** 학과 선생님 계정 — 학교 계정이 만들고 담당 학과를 정한다. 선생님은 그 학과 숫자만 넣는다.
 *  같은 계정으로 기록해 선생님 기능도 쓰므로, 권한을 빼면 기록해 선생님 권한도 함께 빠진다. */
function TeachersSection({ departments, reload, setMsg }) {
  const listed = departments.filter((d) => d.listed).map((d) => d.name);
  const [data, setData] = useState(null);
  const [f, setF] = useState({ name: "", email: "", department: listed[0] || "" });
  const [issued, setIssued] = useState(null);   // { name, email, password }
  const [busy, setBusy] = useState(false);

  const load = () => api.admissionTeachers().then(setData).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  const add = async (grant = false) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.addAdmissionTeacher({ ...f, grant_existing: grant });
      if (r.needs_confirm) {
        if (window.confirm(`이미 가입된 계정입니다(이름: ${r.existing_name}). 이 계정에 선생님 권한을 줄까요?\n비밀번호는 바뀌지 않고, 본인이 쓰던 비밀번호로 로그인합니다.`)) {
          setBusy(false);
          return add(true);
        }
        return;
      }
      if (r.temp_password) {
        setIssued({ name: r.teacher.name, email: r.teacher.email, password: r.temp_password });
      } else {
        setIssued(null);
        setMsg(okMsg(`${r.teacher.name} 선생님 계정에 ${r.teacher.department} 담당 권한을 주었습니다. 쓰던 비밀번호로 로그인합니다.`));
      }
      setF({ ...f, name: "", email: "" });
      load();
      reload("");
    } catch (e) { setMsg(errMsg(e.message)); } finally { setBusy(false); }
  };

  const changeDept = async (t, department) => {
    try {
      await api.updateAdmissionTeacher(t.id, { department });
      setMsg(okMsg(`${t.name} 선생님 담당 학과를 ${department}(으)로 바꿨습니다.`));
      load();
      reload("");
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  const resetPw = async (t) => {
    if (!window.confirm(`${t.name} 선생님 비밀번호를 새 임시 비밀번호로 바꿀까요? 지금 비밀번호로는 로그인할 수 없게 됩니다.`)) return;
    try {
      const r = await api.resetAdmissionTeacherPassword(t.id);
      setIssued({ name: t.name, email: t.email, password: r.temp_password });
      load();
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  const revoke = async (t) => {
    if (!window.confirm(`${t.name} 선생님의 선생님 권한을 뺄까요?\n계정은 일반 회원으로 남고, 기록해 선생님 권한도 함께 빠집니다. 입력해 둔 학과 숫자는 그대로 남습니다.`)) return;
    try {
      await api.revokeAdmissionTeacher(t.id);
      setMsg(okMsg(`${t.name} 선생님 권한을 뺐습니다.`));
      load();
      reload("");
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const copy = (text) => navigator.clipboard?.writeText(text).then(
    () => setMsg(okMsg("복사했습니다.")), () => {});

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {/* 2026-12-01 선생님 계정은 학교 관리의 독립 탭에서 한곳에서 관리한다(여기 목록도 같은 계정) */}
      <div className="notice notice-info">
        선생님 계정은 이제 <a href="/my-school?tab=teachers"><b>학교 관리 → 선생님 계정</b></a> 탭에서 한곳에서 관리할 수 있어요.
        여기 목록도 같은 계정이고, 임시 비밀번호 발급은 이 화면에서만 할 수 있어요.
      </div>
      <div className="panel">
        <h3>선생님 계정 만들기</h3>
        <p className="adm-note">
          선생님은 학교 관리 화면(통계·학교 정보·문의 관리·자료 발송·학교일정·공지 알림 설정)을
          학교 계정처럼 씁니다. 취업/진학 정보는 담당 학과 숫자만 넣고 고칠 수 있습니다.
          노출 플랜(결제), 선생님 계정 관리, 공개 범위, 학교 전체 진학 숫자는 학교 계정만 다룹니다.
        </p>
        {listed.length === 0 ? (
          <p className="adm-empty">학교 정보의 학과 목록이 비어 있어 담당 학과를 고를 수 없습니다. [학교 정보] 탭에서 학과를 먼저 적어 주세요.</p>
        ) : (
          <>
            <div className="adm-form-grid">
              <div className="field"><label className="label">이름</label>
                <input className="input" aria-label="선생님 이름" value={f.name} maxLength={60}
                  onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="김전기" /></div>
              <div className="field"><label className="label">이메일 (로그인 아이디)</label>
                <input className="input" type="email" aria-label="선생님 이메일" value={f.email} maxLength={120}
                  onChange={(e) => setF({ ...f, email: e.target.value })} placeholder="teacher@school.kr" /></div>
              <div className="field"><label className="label">담당 학과</label>
                <select className="select" aria-label="담당 학과" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
                  {listed.map((d) => <option key={d} value={d}>{d}</option>)}
                </select></div>
            </div>
            <button className="btn btn-signal" style={{ marginTop: 10 }}
              disabled={busy || !f.name.trim() || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim()) || !f.department}
              onClick={() => add(false)}>{busy ? "만드는 중…" : "선생님 계정 만들기"}</button>
          </>
        )}
        {issued && (
          <div className="notice notice-info" role="status" style={{ marginTop: 12 }}>
            <b>{issued.name} 선생님 임시 비밀번호</b> — 이 화면을 벗어나면 다시 볼 수 없습니다. 선생님께 직접 전해 주세요.
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 6, flexWrap: "wrap" }}>
              <code style={{ fontSize: 16 }}>{issued.password}</code>
              <button className="btn btn-ghost btn-sm" onClick={() => copy(`아이디: ${issued.email}\n임시 비밀번호: ${issued.password}\n${window.location.origin}/login 에서 로그인한 뒤 비밀번호를 바꿔 주세요.`)}>안내문 복사</button>
            </div>
            <p className="adm-note" style={{ margin: "6px 0 0" }}>첫 로그인 때 비밀번호를 바꾸라는 안내가 나옵니다.</p>
          </div>
        )}
      </div>

      <div className="panel">
        <h3>우리 학교 선생님 <small className="label">({data?.teachers.length ?? 0}명)</small></h3>
        {!data ? <p className="adm-note">불러오는 중…</p> : data.teachers.length === 0 ? (
          <p className="adm-empty">아직 선생님 계정이 없습니다.</p>
        ) : (
          <div className="adm-table-wrap">
            <table className="table">
              <thead><tr><th>이름</th><th>이메일</th><th>담당 학과</th><th>상태</th><th /></tr></thead>
              <tbody>
                {data.teachers.map((t) => (
                  <tr key={t.id}>
                    <td>{t.name}</td>
                    <td>{t.email}</td>
                    <td>
                      <select className="select" aria-label={`${t.name} 담당 학과`} value={t.department}
                        onChange={(e) => changeDept(t, e.target.value)}>
                        {!t.department && <option value="">미지정</option>}
                        {t.department && !data.departments.includes(t.department) && <option value={t.department}>{t.department}</option>}
                        {data.departments.map((d) => <option key={d} value={d}>{d}</option>)}
                      </select>
                    </td>
                    <td>{!t.is_active ? "정지" : t.must_change_password ? "첫 로그인 전" : "사용 중"}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button className="btn btn-ghost btn-sm" onClick={() => resetPw(t)}>비밀번호 다시 발급</button>{" "}
                      <button className="btn btn-ghost btn-sm" onClick={() => revoke(t)}>권한 빼기</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="adm-note">기록해에서 선생님 권한을 받은 분도 여기 보입니다. 담당 학과를 정하면 우리동네 직업계고에서 그 학과 숫자를 입력할 수 있습니다.</p>
      </div>
    </div>
  );
}

/** 주요 취업처 입력 — 주요대학 진학 데이터처럼 표(행)로 입력한다.
 *  - 한 행에 기업 하나. [+ 행 추가] [+ 5행], 행마다 ↑↓ 순서 바꾸기·× 삭제
 *  - 엑셀에서 여러 칸을 복사해 붙여 넣으면 줄마다 행으로 나뉘어 들어간다(첫 칸만 쓴다)
 *  - Enter 를 누르면 다음 행으로 내려간다(마지막 행이면 새 행을 만든다)
 *  적은 순서대로 취업/진학 정보 화면의 '주요 취업처'에 보인다. */
const MAX_EMPLOYERS = 30;

export function EmployersEditor({ initial, onSave, setMsg }) {
  const pad = (list) => (list.length >= 3 ? list : [...list, ...Array(3 - list.length).fill("")]);
  const [rows, setRows] = useState(() => pad([...(initial || [])]));
  const [busy, setBusy] = useState(false);
  const refs = useRef([]);
  const names = rows.map((x) => x.trim()).filter(Boolean);
  const unique = Array.from(new Set(names));
  const dup = names.length - unique.length;

  const focusRow = (i) => setTimeout(() => refs.current[i]?.focus(), 0);
  const setRow = (i, v) => setRows(rows.map((r, j) => (j === i ? v : r)));
  const move = (i, d) => {
    const j = i + d;
    if (j < 0 || j >= rows.length) return;
    const next = [...rows];
    [next[i], next[j]] = [next[j], next[i]];
    setRows(next);
    focusRow(j);
  };
  const remove = (i) => setRows(rows.length > 1 ? rows.filter((_, j) => j !== i) : [""]);

  // 엑셀·표에서 복사한 여러 줄: 줄마다 한 행. 칸이 여러 개면(탭) 첫 칸만 쓴다.
  const onPaste = (i, e) => {
    const text = e.clipboardData.getData("text");
    if (!/[\r\n\t]/.test(text)) return;
    e.preventDefault();
    const lines = text.split(/\r?\n/).map((l) => l.split("\t")[0].trim()).filter(Boolean);
    if (!lines.length) return;
    const next = [...rows];
    lines.forEach((name, k) => {
      if (i + k < next.length && (k === 0 || !next[i + k].trim())) next[i + k] = name;
      else next.splice(i + k, 0, name);
    });
    setRows(next);
    setMsg?.(okMsg(`${lines.length}개 행을 붙여 넣었습니다.`));
  };
  const onKeyDown = (i, e) => {
    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (i === rows.length - 1) setRows([...rows, ""]);
    focusRow(i + 1);
  };

  const save = async () => {
    setBusy(true);
    setMsg?.(null);
    try {
      await onSave(unique);
      setRows(pad([...unique]));
      setMsg?.(okMsg(unique.length ? `주요 취업처 ${unique.length}곳을 저장했습니다.` : "주요 취업처를 비웠습니다."));
    } catch (e) {
      setMsg?.(errMsg(e.message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "grid", gap: 8 }}>
      <p className="adm-note" style={{ margin: 0 }}>
        졸업생이 많이 취업한 기업을 한 행에 하나씩 적어 주세요(최대 {MAX_EMPLOYERS}곳).
        엑셀에서 여러 칸을 복사해 붙여 넣으면 행으로 나뉘어 들어갑니다. 적은 순서대로 공개 화면에 보입니다.
      </p>
      <div className="adm-table-wrap">
        <table className="table adm-input-table adm-emp-table">
          <thead>
            <tr><th style={{ width: 48 }}>순번</th><th>기업명</th><th style={{ width: 120 }} /></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td className="adm-emp-no">{i + 1}</td>
                <td>
                  <input className="input" aria-label={`${i + 1}번 기업명`} value={r} maxLength={60}
                    ref={(el) => { refs.current[i] = el; }}
                    placeholder={i === 0 ? "예) 삼성전자" : ""}
                    onChange={(e) => setRow(i, e.target.value)}
                    onPaste={(e) => onPaste(i, e)} onKeyDown={(e) => onKeyDown(i, e)} />
                </td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button type="button" className="btn btn-ghost btn-sm" aria-label="위로"
                    disabled={i === 0} onClick={() => move(i, -1)}><span className="msi" aria-hidden="true" style={{ fontSize: 18 }}>arrow_upward</span></button>
                  <button type="button" className="btn btn-ghost btn-sm" aria-label="아래로"
                    disabled={i === rows.length - 1} onClick={() => move(i, 1)}><span className="msi" aria-hidden="true" style={{ fontSize: 18 }}>arrow_downward</span></button>
                  <button type="button" className="btn btn-ghost btn-sm" aria-label="행 삭제"
                    onClick={() => remove(i)}><span className="msi" aria-hidden="true" style={{ fontSize: 18 }}>close</span></button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setRows([...rows, ""])}>+ 행 추가</button>
        <button type="button" className="btn btn-ghost btn-sm"
          onClick={() => setRows([...rows, "", "", "", "", ""])}>+ 5행</button>
        <button type="button" className="btn btn-signal btn-sm"
          disabled={busy || unique.length > MAX_EMPLOYERS} onClick={save}>
          {busy ? "저장 중…" : `${unique.length}곳 저장`}
        </button>
        <span className="adm-hint">
          {unique.length > MAX_EMPLOYERS ? `${MAX_EMPLOYERS}곳까지 적을 수 있습니다` : ""}
          {dup > 0 ? ` 같은 기업 ${dup}개는 한 번만 저장됩니다` : ""}
        </span>
      </div>
    </div>
  );
}

function SalesPanel({ access, onUpgrade }) {
  const items = ["대학 진학 통계", "주요 대학", "주요 학과", "대학 권역 분석", "4년제/전문대 분석",
    "연도별 진학 추세", "취업 분야·주요 취업처", "Excel 일괄 업로드", "취업/진학 정보 공개 페이지", "학교 진학 프로필"];
  return (
    <div className="panel adm-sales">
      <p className="adm-sales-lead">우리 학교의 취업/진학 정보를<br />학생과 학부모에게 제공하세요.</p>
      <span className="badge" style={{ background: "var(--plan-premium)", color: "#fff" }}>PREMIUM</span>
      <ul className="adm-sales-list">
        {items.map((t) => <li key={t}><span className="msi" aria-hidden="true" style={{ fontSize: 18, verticalAlign: "-4px", marginRight: 4, color: "var(--color-success)" }}>check</span>{t}</li>)}
      </ul>
      {access.plan_paused && (
        <p className="adm-note">현재 플랜이 일시정지 상태라 이용할 수 없습니다. 관리자에게 문의해 주세요.</p>
      )}
      <button className="btn btn-signal" onClick={onUpgrade}>프리미엄 시작하기</button>
      <p className="adm-note">학교가 직접 입력한 숫자로만 통계를 만듭니다. 외부 자료를 가져오거나 추정하지 않습니다.</p>
    </div>
  );
}

function Dashboard({ dash, year, setYear, yearOptions, yearRow, vocational, dept }) {
  const st = yearRow?.stat;
  const [newYear, setNewYear] = useState("");
  const n = (v) => (v === null || v === undefined ? "—" : `${Number(v).toLocaleString()}`);
  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "end" }}>
        <div>
          <h3 style={{ marginBottom: 4 }}>취업/진학 정보 관리 · {dept || "학교 전체"}</h3>
          <span className="label">
            데이터 최종 수정일 {dash.last_updated ? dash.last_updated.slice(0, 10).replaceAll("-", ".") : "—"}
          </span>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "end", flexWrap: "wrap" }}>
          <div className="field">
            <label className="label">졸업 연도</label>
            <select className="select" value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {yearOptions.map((y) => <option key={y} value={y}>{y}년</option>)}
            </select>
          </div>
          <div className="field">
            <label className="label">다른 연도 추가</label>
            <div style={{ display: "flex", gap: 4 }}>
              <input className="input" style={{ width: 90 }} inputMode="numeric" placeholder="예: 2021"
                value={newYear} onChange={(e) => setNewYear(e.target.value.replace(/\D/g, "").slice(0, 4))} />
              <button className="btn btn-ghost btn-sm" disabled={newYear.length !== 4}
                onClick={() => { setYear(Number(newYear)); setNewYear(""); }}>이동</button>
            </div>
          </div>
          <Link className="btn btn-ghost btn-sm" target="_blank"
            to={`/schools/${dash.school.id}/admission${dept ? `?department=${encodeURIComponent(dept)}` : ""}`}>
            공개 화면 보기
          </Link>
        </div>
      </div>

      <div className="adm-cards" style={{ marginTop: 14 }}>
        <Card label="졸업생" value={n(st?.total_graduates)} />
        <Card label="대학 진학" value={n(st?.admission_count)} />
        {(vocational || st?.employment_count > 0) && <Card label="취업" value={n(st?.employment_count)} />}
        <Card label="기타" value={n(st?.other_count)} />
        <Card label="4년제" value={n(st?.four_year_count)} />
        <Card label="전문대" value={n(st?.junior_college_count)} />
        <Card label="등록 대학" value={n(yearRow?.universities ?? 0)} unit="개" />
        <Card label="등록 학과" value={n(yearRow?.departments ?? 0)} unit="개" />
      </div>
      {yearRow?.warnings?.length > 0 && (
        <ul className="adm-warnings">
          {yearRow.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
      {st && !st.is_published && <p className="adm-note">이 연도는 비공개로 저장되어 공개 화면에 나오지 않습니다.</p>}
    </div>
  );
}

function Card({ label, value, unit = "명" }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <div className="stat-value">{value}{value !== "—" && <small> {unit}</small>}</div>
    </div>
  );
}

function StatForm({ year, stat, vocational, dept, scopeLabel, onSaved, setMsg }) {
  const [f, setF] = useState(() => (stat ? {
    ...EMPTY_STAT,
    ...Object.fromEntries(Object.keys(EMPTY_STAT).map((k) => [k, stat[k] ?? EMPTY_STAT[k]])),
  } : EMPTY_STAT));
  const [busy, setBusy] = useState(false);
  const num = (k) => (f[k] === "" || f[k] === null ? 0 : Number(f[k]));
  const adm = num("four_year_count") + num("junior_college_count") + num("other_higher_count");
  const sum = adm + num("employment_count") + num("other_count");
  const g = num("total_graduates");
  const rate = (x) => (g ? `${((x / g) * 100).toFixed(1)}%` : "—");
  // 한 진로가 졸업생보다 많은 것은 입력 실수라 서버가 받지 않는다. 미리 알려 준다.
  const over = adm > g ? "대학 진학자가 졸업생 수보다 많아" : num("employment_count") > g ? "취업자가 졸업생 수보다 많아" : "";

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const body = { ...f };
      for (const k of Object.keys(EMPTY_STAT)) {
        if (k === "is_published") continue;
        const opt = k === "same_field_count" || k === "diff_field_count";
        body[k] = f[k] === "" || f[k] === null ? (opt ? null : 0) : Number(f[k]);
      }
      const saved = await api.saveAdmissionStat(year, body, dept);
      const warns = saved?.warnings || [];
      setMsg(warns.length
        ? { type: "info", text: `${year}년 기본 통계를 저장했습니다. 확인해 주세요: ${warns.join(" ")}` }
        : okMsg(`${year}년 기본 통계를 저장했습니다.`));
      onSaved();
    } catch (e) {
      setMsg(errMsg(e.message));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`${year}년 기본 통계를 지울까요? 대학별 데이터는 남습니다.`)) return;
    try {
      await api.deleteAdmissionStat(year, dept);
      setMsg(okMsg("삭제했습니다."));
      setF(EMPTY_STAT);
      onSaved();
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const field = (k, label, hint) => (
    <div className="field" key={k}>
      <label className="label">{label}</label>
      <input className="input" inputMode="numeric" value={f[k] ?? ""}
        onChange={(e) => setF({ ...f, [k]: e.target.value.replace(/\D/g, "").slice(0, 6) })} />
      {hint && <span className="adm-hint">{hint}</span>}
    </div>
  );

  return (
    <div className="panel">
      <h3>{year}년 {scopeLabel} 졸업생 기본 통계</h3>
      <div className="adm-form-grid">
        {field("total_graduates", "졸업생 수")}
        {field("four_year_count", "4년제 대학 진학", rate(num("four_year_count")))}
        {field("junior_college_count", "전문대학 진학", rate(num("junior_college_count")))}
        {field("other_higher_count", "기타 교육기관 진학", rate(num("other_higher_count")))}
        {field("employment_count", "취업", rate(num("employment_count")))}
        {field("other_count", "기타 (군입대·미진학 등)", rate(num("other_count")))}
        {vocational && field("same_field_count", "동일계열 진학 (선택)")}
        {vocational && field("diff_field_count", "비동일계열 진학 (선택)")}
      </div>
      <p className={`adm-note ${over ? "adm-bad" : ""}`}>
        대학 진학 {adm.toLocaleString()}명 ({rate(adm)}) · 합계 {sum.toLocaleString()}명 / 졸업생 {g.toLocaleString()}명
        {over && ` — ${over} 저장할 수 없습니다.`}
        {!over && sum > g && " — 합계가 졸업생 수보다 많습니다. 한 학생을 두 진로(예: 진학 후 취업)에 센 것이 아닌지, 집계 기준이 같은지 확인해 주세요. 저장은 됩니다."}
        {sum < g && g > 0 && ` · 미입력 ${(g - sum).toLocaleString()}명은 '미입력'으로 표시됩니다.`}
      </p>
      <label style={{ display: "flex", gap: 8, alignItems: "center", margin: "8px 0" }}>
        <input type="checkbox" checked={!!f.is_published}
          onChange={(e) => setF({ ...f, is_published: e.target.checked })} />
        이 연도를 공개 화면에 표시
      </label>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-signal" disabled={busy || f.total_graduates === "" || !!over} onClick={save}>
          {busy ? "저장 중…" : "저장"}
        </button>
        {stat && <button className="btn btn-danger-outline" style={{ marginLeft: "auto" }} onClick={remove}>이 연도 통계 삭제</button>}
      </div>
    </div>
  );
}

function RowSelect({ value, options, onChange, label }) {
  return (
    <select className="select" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
    </select>
  );
}

function RecordsSection({ year, L, dept, scopeLabel, reload, setMsg }) {
  const [records, setRecords] = useState([]);
  const [rows, setRows] = useState([{ ...EMPTY_ROW }, { ...EMPTY_ROW }, { ...EMPTY_ROW }]);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const admTypes = useMemo(() => [{ key: "", label: "전형 (선택)" }, ...L.admission_types], [L]);

  const load = () => api.admissionRecords(year, dept).then(setRecords).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, [year]);

  const setRow = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const filled = rows.filter((r) => r.university_name.trim() || r.department_name.trim() || r.student_count);

  const submit = async () => {
    if (!filled.length) return setMsg(errMsg("입력한 행이 없습니다."));
    setBusy(true);
    setMsg(null);
    try {
      await api.addAdmissionRecords(filled.map((r) => ({ ...r, year, student_count: Number(r.student_count || 0) })), dept);
      const unlinked = filled.filter((r) => !r.university_id).length;
      setMsg(okMsg(`${filled.length}행을 등록했습니다.` + (unlinked
        ? ` 목록에서 고르지 않은 ${unlinked}행은 이름이 정확히 같은 대학이 있을 때만 대학 정보와 연결됩니다.` : "")));
      setRows([{ ...EMPTY_ROW }, { ...EMPTY_ROW }, { ...EMPTY_ROW }]);
      load();
      reload();
    } catch (e) {
      setMsg(errMsg(e.message));
    } finally {
      setBusy(false);
    }
  };

  const saveEdit = async () => {
    try {
      await api.updateAdmissionRecord(editing.id, { ...editing, student_count: Number(editing.student_count) }, dept);
      setEditing(null);
      setMsg(okMsg("수정했습니다."));
      load();
      reload();
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const remove = async (r) => {
    if (!window.confirm(`${r.university_name} ${r.department_name} ${r.student_count}명 행을 지울까요?`)) return;
    try {
      await api.deleteAdmissionRecord(r.id, dept);
      load();
      reload();
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const togglePublish = async (r) => {
    try {
      await api.updateAdmissionRecord(r.id, { is_published: !r.is_published }, dept);
      load();
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const total = records.reduce((n, r) => n + r.student_count, 0);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="panel">
        <h3>{year}년 {scopeLabel} 주요대학 진학 데이터 입력</h3>
        <p className="adm-note">
          진학한 모든 학생을 적을 필요는 없습니다. 학교가 소개하고 싶은 <b>주요 대학</b>만 대학·학과별 인원으로 적어 주세요.
          학생 이름·학번은 적지 않습니다.
        </p>
        <div className="adm-table-wrap">
          <table className="table adm-input-table">
            <thead>
              <tr><th>대학명</th><th>유형</th><th>지역</th><th>학과</th><th>학과 계열</th><th>전형</th><th>인원</th><th /></tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  <td><UniversityPicker row={r} L={L}
                    onChange={(patch) => setRows(rows.map((x, j) => (j === i ? { ...x, ...patch } : x)))} /></td>
                  <td><RowSelect label="대학 유형" value={r.university_type} options={L.university_types}
                    onChange={(v) => setRow(i, "university_type", v)} /></td>
                  <td><RowSelect label="지역" value={r.region} options={L.regions}
                    onChange={(v) => setRow(i, "region", v)} /></td>
                  <td><input className="input" aria-label="학과" value={r.department_name} maxLength={80}
                    onChange={(e) => setRow(i, "department_name", e.target.value)} placeholder="컴퓨터공학과" /></td>
                  <td><RowSelect label="학과 계열" value={r.department_category} options={L.department_categories}
                    onChange={(v) => setRow(i, "department_category", v)} /></td>
                  <td><RowSelect label="전형" value={r.admission_type} options={admTypes}
                    onChange={(v) => setRow(i, "admission_type", v)} /></td>
                  <td><input className="input" aria-label="인원" style={{ width: 70 }} inputMode="numeric"
                    value={r.student_count}
                    onChange={(e) => setRow(i, "student_count", e.target.value.replace(/\D/g, "").slice(0, 5))} /></td>
                  <td>
                    <button className="btn btn-ghost btn-sm" aria-label="행 삭제"
                      onClick={() => setRows(rows.length > 1 ? rows.filter((_, j) => j !== i) : [{ ...EMPTY_ROW }])}>×</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <button className="btn btn-ghost btn-sm" onClick={() => setRows([...rows, { ...EMPTY_ROW }])}>+ 행 추가</button>
          <button className="btn btn-ghost btn-sm"
            onClick={() => setRows([...rows, ...Array.from({ length: 5 }, () => ({ ...EMPTY_ROW }))])}>+ 5행</button>
          <button className="btn btn-signal btn-sm" disabled={busy} onClick={submit}>
            {busy ? "등록 중…" : `${filled.length}행 등록`}
          </button>
        </div>
      </div>

      <UniversityRequestPanel L={L} setMsg={setMsg} />

      <div className="panel">
        <h3>{year}년 {scopeLabel} 등록된 데이터 <small className="label">({records.length}행 · {total.toLocaleString()}명)</small></h3>
        {records.length === 0 ? (
          <p className="adm-empty">아직 등록된 데이터가 없습니다.</p>
        ) : (
          <div className="adm-table-wrap">
            <table className="table">
              <thead>
                <tr><th>대학</th><th>유형</th><th>지역</th><th>학과</th><th>계열</th><th>인원</th><th>공개</th><th /></tr>
              </thead>
              <tbody>
                {records.map((r) => editing?.id === r.id ? (
                  <tr key={r.id}>
                    <td><UniversityPicker row={editing} L={L}
                      onChange={(patch) => setEditing({ ...editing, ...patch })} /></td>
                    <td><RowSelect label="대학 유형" value={editing.university_type} options={L.university_types}
                      onChange={(v) => setEditing({ ...editing, university_type: v })} /></td>
                    <td><RowSelect label="지역" value={editing.region} options={L.regions}
                      onChange={(v) => setEditing({ ...editing, region: v })} /></td>
                    <td><input className="input" value={editing.department_name}
                      onChange={(e) => setEditing({ ...editing, department_name: e.target.value })} /></td>
                    <td><RowSelect label="학과 계열" value={editing.department_category} options={L.department_categories}
                      onChange={(v) => setEditing({ ...editing, department_category: v })} /></td>
                    <td><input className="input" style={{ width: 70 }} inputMode="numeric" value={editing.student_count}
                      onChange={(e) => setEditing({ ...editing, student_count: e.target.value.replace(/\D/g, "") })} /></td>
                    <td />
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button className="btn btn-signal btn-sm" onClick={saveEdit}>저장</button>{" "}
                      <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>취소</button>
                    </td>
                  </tr>
                ) : (
                  <tr key={r.id}>
                    <td>
                      {r.university_name}{" "}
                      {r.university_id
                        ? <span className="badge" title="대학 정보와 연결됨 — 학생 화면에 대학 카드로 보입니다">연결</span>
                        : <span className="badge badge-muted" title="대학 목록과 연결되지 않음 — 수정에서 대학을 고르거나 등록 요청하세요">미연결</span>}
                    </td>
                    <td>{r.university_type_label}</td>
                    <td>{r.region_label}</td>
                    <td>{r.department_name}</td>
                    <td>{r.department_category_label}</td>
                    <td>{r.student_count}명</td>
                    <td>
                      <button className="btn btn-ghost btn-sm" onClick={() => togglePublish(r)}>
                        {r.is_published ? "공개" : "비공개"}
                      </button>
                    </td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button className="btn btn-ghost btn-sm" onClick={() => setEditing({ ...r })}>수정</button>{" "}
                      <button className="btn btn-ghost btn-sm" onClick={() => remove(r)}>삭제</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

/** 대학명 칸 — 대학 목록에서 찾아 고르면 대학 정보(로고·순위)와 이어진다.
 *  직접 적으면 연결이 풀리고, 이름이 정확히 같은 대학이 있을 때만 서버가 잇는다. */
function UniversityPicker({ row, L, onChange }) {
  const [q, setQ] = useState(row.university_name || "");
  const [items, setItems] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const timer = useRef(null);
  useEffect(() => { setQ(row.university_name || ""); }, [row.university_name]);

  const search = (text) => {
    clearTimeout(timer.current);
    if (text.trim().length < 1) { setItems([]); return; }
    timer.current = setTimeout(() => {
      setLoading(true);
      api.searchUniversitiesForSchool({ q: text.trim() })
        .then((r) => { setItems(r); setOpen(true); })
        .catch(() => setItems([]))
        .finally(() => setLoading(false));
    }, 250);
  };
  const pick = (u) => {
    onChange({ university_id: u.id, university_name: u.name, university_type: u.university_type, region: u.region });
    setQ(u.name);
    setOpen(false);
  };
  return (
    <div className="univ-picker">
      <input className="input" aria-label="대학명" value={q} maxLength={80} placeholder="대학명 검색"
        role="combobox" aria-expanded={open} aria-autocomplete="list"
        onChange={(e) => {
          setQ(e.target.value);
          onChange({ university_id: null, university_name: e.target.value });
          search(e.target.value);
        }}
        onFocus={() => items.length && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }} />
      {row.university_id ? <span className="univ-picker-ok" title="대학 목록과 연결됨" role="img" aria-label="대학 목록과 연결됨"><span className="msi" aria-hidden="true" style={{ fontSize: 18 }}>check</span></span> : null}
      {open && (
        <ul className="univ-picker-list" role="listbox">
          {loading && <li className="univ-picker-empty">찾는 중…</li>}
          {!loading && items.length === 0 && (
            <li className="univ-picker-empty">목록에 없습니다. 이대로 적거나 아래에서 등록을 요청하세요.</li>
          )}
          {items.map((u) => (
            <li key={u.id} role="option" aria-selected={row.university_id === u.id}
              onMouseDown={(e) => { e.preventDefault(); pick(u); }}>
              <b>{u.name}</b>
              <span>{[u.university_type_label, u.region_label, u.address].filter(Boolean).join(" · ")}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** 목록에 없는 대학 등록 요청 — 운영진이 확인해 대학을 만들면, 같은 이름으로 적어 둔 행이 이어진다. */
function UniversityRequestPanel({ L, setMsg }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", university_type: "4_YEAR", region: "SEOUL", homepage: "", note: "" });
  const [mine, setMine] = useState([]);
  const load = () => api.myUniversityRequests().then(setMine).catch(() => {});
  useEffect(() => { if (open) load(); }, [open]);
  const send = async () => {
    try {
      await api.requestUniversity(f);
      setMsg(okMsg("대학 등록을 요청했습니다. 운영진이 확인하면 같은 이름으로 적은 행이 대학 정보와 이어집니다."));
      setF({ ...f, name: "", homepage: "", note: "" });
      load();
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  return (
    <div className="panel">
      <button className="btn btn-ghost btn-sm" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        {open ? "▾" : "▸"} 찾는 대학이 목록에 없나요? 등록 요청
      </button>
      {open && (
        <div style={{ marginTop: 10 }}>
          <div className="adm-form-grid">
            <div className="field"><label className="label">대학명</label>
              <input className="input" value={f.name} maxLength={80} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
            <div className="field"><label className="label">대학 유형</label>
              <RowSelect label="대학 유형" value={f.university_type} options={L.university_types}
                onChange={(v) => setF({ ...f, university_type: v })} /></div>
            <div className="field"><label className="label">지역</label>
              <RowSelect label="지역" value={f.region} options={L.regions} onChange={(v) => setF({ ...f, region: v })} /></div>
            <div className="field"><label className="label">홈페이지 (선택)</label>
              <input className="input" value={f.homepage} placeholder="https://" onChange={(e) => setF({ ...f, homepage: e.target.value })} /></div>
          </div>
          <div className="field"><label className="label">메모 (선택)</label>
            <input className="input" value={f.note} maxLength={300} onChange={(e) => setF({ ...f, note: e.target.value })} /></div>
          <button className="btn btn-signal btn-sm" style={{ marginTop: 8 }} disabled={f.name.trim().length < 2} onClick={send}>요청 보내기</button>
          {mine.length > 0 && (
            <ul className="adm-note" style={{ marginTop: 10, paddingLeft: 18 }}>
              {mine.slice(0, 5).map((r) => (
                <li key={r.id}>{r.name} — {r.status_label}{r.handled_note ? ` (${r.handled_note})` : ""}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function EmploymentForm({ year, L, current, stat, dept, scopeLabel, reload, setMsg }) {
  const [f, setF] = useState(() => Object.fromEntries(L.employment_fields.map((x) => [x.key, current[x.key] ?? ""])));
  const total = Object.values(f).reduce((n, v) => n + Number(v || 0), 0);
  const save = async () => {
    try {
      const items = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, Number(v || 0)]));
      await api.saveAdmissionEmployment(year, items, dept);
      setMsg(okMsg(`${year}년 취업 분야를 저장했습니다.`));
      reload();
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  return (
    <div className="panel">
      <h3>{year}년 {scopeLabel} 취업 분야</h3>
      <div className="adm-form-grid">
        {L.employment_fields.map((x) => (
          <div className="field" key={x.key}>
            <label className="label">{x.label}</label>
            <input className="input" inputMode="numeric" value={f[x.key]}
              onChange={(e) => setF({ ...f, [x.key]: e.target.value.replace(/\D/g, "").slice(0, 6) })} />
          </div>
        ))}
      </div>
      <p className={`adm-note ${stat && total > stat.employment_count ? "adm-bad" : ""}`}>
        합계 {total.toLocaleString()}명{stat ? ` / 기본 통계의 취업자 ${stat.employment_count.toLocaleString()}명` : " (기본 통계를 먼저 입력하면 합계를 비교합니다)"}
      </p>
      <button className="btn btn-signal" onClick={save}>저장</button>
    </div>
  );
}

function ImportSection({ dept, reload, setMsg }) {
  const [file, setFile] = useState(null);
  const [report, setReport] = useState(null);
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);

  const download = async (kind, fmt) => {
    try { await api.downloadAdmissionFile(kind, fmt, dept); } catch (e) { setMsg(errMsg(e.message)); }
  };

  const check = async (f = file, rep = replace) => {
    if (!f) return;
    setBusy(true);
    setMsg(null);
    try {
      setReport(await api.importAdmission(f, { replace: rep, department: dept }));
    } catch (e) {
      setReport(null);
      setMsg(errMsg(e.message));
    } finally {
      setBusy(false);
    }
  };

  const commit = async (skipErrors) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.importAdmission(file, { commit: true, skipErrors, replace, department: dept });
      setMsg(okMsg(`${r.inserted.toLocaleString()}행을 업로드했습니다.${r.replaced ? ` (기존 ${r.replaced}행 교체)` : ""}`));
      setReport(null);
      setFile(null);
      reload();
    } catch (e) {
      setMsg(errMsg(e.message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel">
      <h3>Excel / CSV 일괄 업로드{dept ? ` · ${dept}` : ""}</h3>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        <button className="btn btn-ghost btn-sm" onClick={() => download("template", "xlsx")}>Excel 템플릿 다운로드</button>
        <button className="btn btn-ghost btn-sm" onClick={() => download("template", "csv")}>CSV 템플릿</button>
        <button className="btn btn-ghost btn-sm" onClick={() => download("export", "xlsx")}>등록된 데이터 내보내기</button>
      </div>
      <p className="adm-note">
        열: 연도 · 대학명 · 대학유형(4년제/전문대/기타) · 지역(서울/경기·인천/충청권 … 또는 시·도 이름) ·
        학과 · 학과계열 · 진학자수 · 전형(선택). 2MB, 5,000행까지. 학생 개인정보는 넣지 마세요.
      </p>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <input type="file" accept=".xlsx,.csv"
          onChange={(e) => { const f = e.target.files?.[0] || null; setFile(f); setReport(null); if (f) check(f); }} />
        <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13.5 }}>
          <input type="checkbox" checked={replace}
            onChange={(e) => { setReplace(e.target.checked); if (file) check(file, e.target.checked); }} />
          파일에 있는 연도의 기존 데이터를 지우고 새로 올리기
        </label>
      </div>

      {busy && <p className="adm-note">확인 중…</p>}
      {report && (
        <div className="adm-report">
          <p><b>총 {report.total.toLocaleString()}개 데이터 발견</b></p>
          <p>정상 {report.valid.toLocaleString()}개 · <span className={report.error_count ? "adm-bad" : ""}>오류 {report.error_count.toLocaleString()}개</span></p>
          {Object.keys(report.years).length > 0 && (
            <p className="adm-note">연도별: {Object.entries(report.years).map(([y, n]) => `${y}년 ${n}명`).join(" · ")}</p>
          )}
          {report.general_errors.length > 0 && (
            <ul className="adm-warnings">{report.general_errors.map((g) => <li key={g}>{g}</li>)}</ul>
          )}
          {report.errors.length > 0 && (
            <details open={report.errors.length <= 10}>
              <summary>오류 확인</summary>
              <ul className="adm-errors">
                {report.errors.map((e) => <li key={e.row}><b>{e.row}행</b> {e.messages.join(", ")}</li>)}
              </ul>
            </details>
          )}
          <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
            <button className="btn btn-signal btn-sm"
              disabled={busy || report.error_count > 0 || report.general_errors.length > 0 || !report.valid}
              onClick={() => commit(false)}>업로드</button>
            {report.error_count > 0 && (
              <button className="btn btn-ghost btn-sm"
                disabled={busy || report.general_errors.length > 0 || !report.valid}
                onClick={() => commit(true)}>오류 행 제외하고 {report.valid}개 업로드</button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function SettingsForm({ dash, L, reload, setMsg }) {
  const [f, setF] = useState({
    visibility: dash.settings.visibility,
    school_type: dash.settings.school_type,
    small_count_threshold: dash.settings.small_count_threshold,
  });
  const save = async () => {
    try {
      await api.saveAdmissionSettings({ ...f, small_count_threshold: Number(f.small_count_threshold) });
      setMsg(okMsg("공개 설정을 저장했습니다."));
      reload();
    } catch (e) { setMsg(errMsg(e.message)); }
  };
  const autoType = L.school_types.find((t) => t.key === dash.settings.effective_school_type)?.label;
  return (
    <div className="panel">
      <h3>공개 설정</h3>
      <fieldset className="adm-radio">
        <legend className="label">공개 범위</legend>
        {L.visibility.map((v) => (
          <label key={v.key}>
            <input type="radio" name="vis" checked={f.visibility === v.key}
              onChange={() => setF({ ...f, visibility: v.key })} />
            {v.label}
          </label>
        ))}
      </fieldset>
      <p className="adm-note">
        '전체 공개'만 검색엔진에 노출됩니다. 비공개여도 학교 계정에서는 미리 볼 수 있습니다.
      </p>
      <div className="adm-form-grid" style={{ marginTop: 10 }}>
        <div className="field">
          <label className="label">학교 유형</label>
          <select className="select" value={f.school_type} onChange={(e) => setF({ ...f, school_type: e.target.value })}>
            <option value="">자동 ({dash.school.category} → {autoType})</option>
            {L.school_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </div>
        <div className="field">
          <label className="label">소수 인원 표시</label>
          <select className="select" value={f.small_count_threshold}
            onChange={(e) => setF({ ...f, small_count_threshold: Number(e.target.value) })}>
            <option value={0}>사용 안 함 (인원 그대로)</option>
            {[2, 3, 5].map((n) => <option key={n} value={n}>{n}명 미만은 "소수 인원"</option>)}
          </select>
        </div>
      </div>
      <button className="btn btn-signal" style={{ marginTop: 12 }} onClick={save}>저장</button>
      {dash.indexable && <p className="adm-note">현재 검색엔진 노출 대상입니다.</p>}
    </div>
  );
}
