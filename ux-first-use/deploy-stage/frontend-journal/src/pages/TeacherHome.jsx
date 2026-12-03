import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { PageHelp } from "../guide/Guide";
import { HELP } from "../guide/content";

const PERIODS = [["week", "이번 주"], ["last_week", "지난주"], ["semester", "이번 학기"]];

/** 선생님 계정이 로그인하면 처음 보는 화면 — 내 학급 대시보드.
 *  숫자는 모두 '학생이 제출한 일지'로만 센다. 선생님은 학생이 제출하지 않은 일지를
 *  볼 수 없으므로 '안 쓴 학생'이 아니라 '제출하지 않은 학생'이다.
 *  대시보드 숫자는 /api/teacher/dashboard 한 번으로 받고, 인증 신청·이용권·담당 과목은
 *  다른 화면이 쓰는 API 를 그대로 쓴다. 하나가 실패해도 나머지는 보인다. */
export default function TeacherHome() {
  const { user } = useAuth();
  const [period, setPeriod] = useState("week");
  const [dash, setDash] = useState(null);
  const [error, setError] = useState("");
  const [requests, setRequests] = useState(null);
  const [seat, setSeat] = useState(null);
  const [subjects, setSubjects] = useState([]);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    // 인증 신청은 계정 서버(우리동네 직업계고)를 거친다. 잠깐 안 되더라도 홈은 뜬다.
    api.verifyRequests().then(setRequests).catch(() => setRequests(null));
    api.schoolSeats().then(setSeat).catch(() => setSeat(null));
    api.mySubjects().then(setSubjects).catch(() => {});
  }, []);

  useEffect(() => {
    setError("");
    api.teacherDashboard(period).then(setDash).catch((e) => setError(e.message));
  }, [period]);

  if (error && !dash) return <div className="wrap page"><div className="notice notice-error">{error}</div></div>;
  if (!dash) return <div className="wrap page"><p className="meta">불러오는 중…</p></div>;

  const d = dash;
  const label = d.period_label;
  const diff = d.prev_rate == null ? null : d.submit_rate - d.prev_rate;
  const range = `${fmtMD(d.range.start)}~${fmtMD(d.range.end)}`;

  const copyMissing = async () => {
    const text = d.missing.map((m) => m.name).join(", ");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      window.prompt("아래 명단을 복사해 주세요.", text);
    }
  };

  return (
    <div className="wrap page td-page">
      {/* 머리 — 학급 · 기간 */}
      <div className="td-head">
        <div>
          <span className="label">선생님 · {user?.name || ""} 선생님</span>
          <h1 style={{ margin: "6px 0 2px" }}>
            {d.class_name || "담당 학급 미정"}{d.department ? ` · ${d.department}` : ""}
            <PageHelp help={HELP.teacherHome} />
          </h1>
          <p className="meta" style={{ margin: 0 }}>{user?.school_name || "소속 학교 미연결"}</p>
        </div>
        <div className="td-head-actions">
          <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="기간">
            {PERIODS.map(([k, t]) => (
              <option key={k} value={k}>{t}{k === period ? ` (${range})` : ""}</option>
            ))}
          </select>
          <button className="btn" onClick={copyMissing} disabled={d.missing.length === 0}
            title="미제출 학생 이름을 복사해 학급 단톡방 등에 붙여 넣을 수 있습니다.">
            {copied ? "복사했습니다" : "미제출 명단 복사"}
          </button>
        </div>
      </div>

      {/* 바로 처리할 일 */}
      {requests && requests.length > 0 && (
        <Link to="/verify" className="td-alert">
          <b>재학생 인증 신청 {requests.length}건</b>
          <span>승인하면 학생이 내 학급에 들어오고 일지를 제출할 수 있습니다. 확인하기 →</span>
        </Link>
      )}
      {d.homeroom_count === 0 && (
        <Link to="/verify" className="td-alert">
          <b>아직 내 학급 학생이 없습니다.</b>
          <span>학생을 찾아 재학생으로 인증하면 내 학급 학생이 되고, 이 화면에 현황이 나옵니다. 재학생 인증 →</span>
        </Link>
      )}

      {/* 요약 숫자 */}
      <div className="td-stats">
        <Stat label={`${label} 제출`} value={d.submitted_count} unit={` / ${d.homeroom_count}명`}
          sub={<>
            {d.submit_rate}%
            {diff != null && (
              <span style={{ color: diff > 0 ? "var(--color-success)" : diff < 0 ? "var(--color-danger)" : "inherit" }}>
                {" "}· {period === "last_week" ? "그 전 주" : "지난주"}보다 {diff > 0 ? "+" : ""}{diff}%p
              </span>
            )}
          </>} />
        <Stat label="미제출 학생" value={d.missing.length} unit="명" tone={d.missing.length ? "danger" : ""}
          sub={period === "semester" ? "이번 학기에 한 번도 내지 않음"
            : `2주 연속 미제출 ${d.missing_both}명`} />
        <Stat label="한마디 대기 일지" value={d.waiting_total} unit="건" tone={d.waiting_total ? "accent" : ""}
          sub="제출됐지만 아직 한마디가 없는 일지" />
        <Stat label="학생당 누적 일지" value={d.per_student} unit="개"
          sub={`이번 학기(${fmtMD(d.semester_start)}~) 제출 기준`} />
      </div>

      <div className="td-grid">
        {/* 미제출 학생 */}
        <MissingPanel label={label} missing={d.missing} />

        {/* 항목별 기록 분포 */}
        <CategoryPanel categories={d.categories} />
      </div>

      {/* 자소서 준비도 */}
      <ReadinessPanel categories={d.categories} rows={d.readiness} />

      {/* 한마디 대기 */}
      <div className="panel td-panel">
        <div className="td-panel-head">
          <h3>한마디 대기 일지</h3>
          {d.waiting_total > d.waiting.length && (
            <Link to="/students" className="meta">전체 {d.waiting_total}건 보기 →</Link>
          )}
        </div>
        {d.waiting.length === 0 ? (
          <p className="meta" style={{ margin: 0 }}>한마디를 기다리는 일지가 없습니다.</p>
        ) : d.waiting.map((j) => (
          <div key={j.id} className="td-wait">
            <div style={{ minWidth: 0 }}>
              <div className="td-wait-title">
                <span className={`badge td-kind-${j.kind}`}>{j.kind_label}</span>{" "}
                <b>{j.student_name}</b> · {j.title || (j.subject ? `${j.subject} 수업` : fmtMD(j.entry_date))}
              </div>
              {j.preview && <div className="td-wait-preview">{j.preview}</div>}
            </div>
            <Link className="btn btn-sm" to={`/students/${j.student_id}`}>한마디 남기기</Link>
          </div>
        ))}
      </div>

      {/* 담당 과목 · 이용권 */}
      <div className="td-grid">
        <div className="panel td-panel">
          <h3>담당 과목</h3>
          <p className="meta" style={{ margin: 0, lineHeight: 1.7 }}>
            {subjects.length > 0
              ? <>{subjects.map((s) => s.subject_name).join(", ")} — 담임이 아니어도 이 과목으로 제출된 수업일지를 볼 수 있습니다.</>
              : "담당 과목은 학교 계정이 정합니다."}
          </p>
        </div>
        <div className="panel td-panel">
          <h3>자기소개서 이용권</h3>
          <p className="meta" style={{ margin: 0, lineHeight: 1.7 }}>
            {seat && seat.active
              ? `학교 좌석 ${seat.seats}석 중 ${seat.left}석이 남아 있습니다(${String(seat.expires_at).slice(0, 10)}까지). `
              : "학교 이용권이 아직 없습니다. 학생은 개인 이용권으로도 자기소개서를 쓸 수 있습니다. "}
            <Link to="/school/seats">등록 코드 만들기</Link>
          </p>
        </div>
      </div>

      <p className="meta" style={{ marginTop: 14, lineHeight: 1.7 }}>
        이 화면의 숫자는 학생이 <b>제출한</b> 일지만 셉니다. 학생이 써 두고 제출하지 않은 일지는 선생님께 보이지 않습니다.
      </p>
    </div>
  );
}

function MissingPanel({ label, missing }) {
  const [all, setAll] = useState(false);
  const shown = all ? missing : missing.slice(0, 5);
  return (
    <div className="panel td-panel">
      <h3>{label} 미제출 학생</h3>
      {missing.length === 0 ? (
        <p className="meta" style={{ margin: 0 }}>모든 학생이 일지를 제출했습니다.</p>
      ) : (
        <div>
          {shown.map((m) => (
            <Link key={m.id} to={`/students/${m.id}`} className="td-row">
              <span>{m.name}</span>
              <span style={{ color: m.days_since == null || m.days_since >= 10 ? "var(--color-danger)" : "var(--steel)" }}>
                {m.days_since == null ? "아직 제출 없음" : m.days_since === 0 ? "오늘 제출" : `마지막 제출 ${m.days_since}일 전`}
              </span>
            </Link>
          ))}
          {missing.length > 5 && (
            <button className="td-more" onClick={() => setAll((v) => !v)}>
              {all ? "접기" : `외 ${missing.length - 5}명 모두 보기`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function CategoryPanel({ categories }) {
  const max = Math.max(1, ...categories.map((c) => c.count));
  const total = categories.reduce((a, c) => a + c.count, 0);
  const sorted = [...categories].sort((a, b) => b.count - a.count);
  const low = total > 0 ? sorted[sorted.length - 1] : null;
  // 기록이 하나도 없는 항목이 여럿이면 하나만 집지 않고 함께 알려 준다.
  const empty = sorted.filter((c) => c.count === 0);
  return (
    <div className="panel td-panel">
      <h3>자기소개서 항목별 기록 <span className="meta" style={{ fontWeight: 400 }}>학생이 일지에 고른 항목 · 제출 기준</span></h3>
      {total === 0 ? (
        <p className="meta" style={{ margin: 0 }}>아직 항목을 고른 제출 일지가 없습니다.</p>
      ) : (
        <>
          <div className="td-bars">
            {sorted.map((c) => (
              <div key={c.key} className="td-bar-row" title={c.full}>
                <span className="td-bar-label">{c.label}</span>
                <div className="td-bar-track">
                  {c.count > 0 && (
                    <div className="td-bar" style={{ width: `${(c.count / max) * 100}%`,
                      background: empty.length === 0 && c === low ? "var(--color-attention)" : "var(--color-primary)" }} />
                  )}
                </div>
                <span className="td-bar-num">{c.count}</span>
              </div>
            ))}
          </div>
          <p className="meta" style={{ margin: "10px 0 0", lineHeight: 1.6 }}>
            {empty.length > 1
              ? <>{empty.slice(0, 3).map((c) => `‘${c.label}’`).join(", ")}{empty.length > 3 ? ` 등 ${empty.length}개` : ""} 항목은 아직 기록이 없어요. </>
              : <>‘{low.label}’ 기록이 가장 적어요. </>}
            관련 활동을 한 뒤 일지로 남겨 보도록 권해 보세요.
          </p>
        </>
      )}
    </div>
  );
}

function ReadinessPanel({ categories, rows }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 8);
  return (
    <div className="panel td-panel">
      <div className="td-panel-head">
        <h3>자기소개서 준비도 <span className="meta" style={{ fontWeight: 400 }}>항목별로 모인 일지 재료 · 재료가 적은 학생부터</span></h3>
        <span className="td-legend">
          <i className="td-cell td-c0">0</i>없음 <i className="td-cell td-c1">1</i>1개 <i className="td-cell td-c2">2+</i>2개 이상
        </span>
      </div>
      {rows.length === 0 ? (
        <p className="meta" style={{ margin: 0 }}>내 학급 학생이 생기면 여기에 나옵니다.</p>
      ) : (
        <>
          <div className="td-table-wrap">
            <table className="td-table">
              <thead>
                <tr>
                  <th className="td-name">학생</th>
                  {categories.map((c) => <th key={c.key} title={c.full}>{c.label}</th>)}
                  <th>채운 항목</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id}>
                    <td className="td-name"><Link to={`/students/${r.id}`}>{r.name}</Link></td>
                    {r.counts.map((n, i) => (
                      <td key={i}><span className={`td-cell ${n === 0 ? "td-c0" : n === 1 ? "td-c1" : "td-c2"}`}>{n}</span></td>
                    ))}
                    <td className="td-covered">{r.covered}/{categories.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length > 8 && (
            <button className="td-more" onClick={() => setAll((v) => !v)}>
              {all ? "접기" : `${rows.length - 8}명 더 보기`}
            </button>
          )}
        </>
      )}
    </div>
  );
}

function Stat({ label, value, unit, sub, tone }) {
  return (
    <div className="td-stat">
      <div className="meta">{label}</div>
      <div className="td-stat-value" style={{ color: tone === "danger" ? "var(--color-danger)" : tone === "accent" ? "var(--color-primary)" : "inherit" }}>
        {typeof value === "number" ? value.toLocaleString() : value}
        <span className="td-stat-unit">{unit}</span>
      </div>
      <div className="td-stat-sub">{sub}</div>
    </div>
  );
}

function fmtMD(v) {
  const s = String(v || "").slice(0, 10);
  const [, m, d] = s.split("-");
  return m ? `${Number(m)}/${Number(d)}` : "";
}
