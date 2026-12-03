// 학교 코드로 가입·학교 연결할 때 학생이 고르는 학과·학년(2026-11-24 학교 코드 하나로 통합).
// 반은 받지 않는다(사용자 결정 2026-11-24). 막는 것은 서버(routes_auth._grade·_check_school).
const DEFAULT_GRADES = [
  { value: 0, label: "예비 신입생 (합격생)" }, { value: 1, label: "1학년" }, { value: 2, label: "2학년" }, { value: 3, label: "3학년" },
];

/** f: { major_id, grade } 문자열 값. 고르지 않으면 "" */
export function schoolPickError(info, f) {
  if (!info) return "";
  if (!f.major_id) return "학과를 골라 주세요.";
  if (f.grade === "") return "학년을 골라 주세요.";
  return "";
}

export function schoolPickBody(f) {
  return {
    major_id: f.major_id ? Number(f.major_id) : null,
    grade: f.grade === "" ? null : Number(f.grade),
  };
}

export default function SchoolPick({ info, f, onChange, idPrefix = "sp" }) {
  const set = (k) => (e) => onChange({ ...f, [k]: e.target.value });
  const grades = info?.grades?.length ? info.grades : DEFAULT_GRADES;
  const ready = !!info;
  return (
    <div className="grid2">
      <label className="field" htmlFor={`${idPrefix}Major`}>학과 <span className="muted small">(필수)</span>
        <select id={`${idPrefix}Major`} disabled={!ready} value={f.major_id} onChange={set("major_id")}>
          <option value="">{ready ? "학과를 고르세요" : "학교 코드를 먼저 넣어 주세요"}</option>
          {(info?.majors || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
      </label>
      <label className="field" htmlFor={`${idPrefix}Grade`}>학년 <span className="muted small">(필수)</span>
        <select id={`${idPrefix}Grade`} disabled={!ready} value={f.grade} onChange={set("grade")}>
          <option value="">학년을 고르세요</option>
          {grades.map((g) => <option key={g.value} value={String(g.value)}>{g.label}</option>)}
        </select>
      </label>
    </div>
  );
}
