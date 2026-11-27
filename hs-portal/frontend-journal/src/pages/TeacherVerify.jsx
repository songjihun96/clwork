import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";

/** 재학생 인증(선생님).
 *  학생을 찾아 우리 학교 재학생으로 인증하면, 그 학생은 인증한 선생님의
 *  학급 학생이 되어 일지를 선생님께 제출할 수 있다.
 *
 *  예전에는 우리동네 직업계고(UDJ)의 선생님 화면에서 했다. UDJ 에서 선생님
 *  화면을 없애면서(2026-10) 여기로 옮겼다. 인증 기록의 원본은 여전히 UDJ 라
 *  이 화면의 요청은 기록해 서버가 그대로 UDJ 에 전달한다. */
export default function TeacherVerify() {
  const { user } = useAuth();
  const [className, setClassName] = useState(user?.class_name || "");
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [searching, setSearching] = useState(false);
  const [requests, setRequests] = useState([]);
  const [students, setStudents] = useState(null);
  const [scope, setScope] = useState("mine");
  const [busyId, setBusyId] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = () => {
    api.verifyStudents(scope).then(setStudents)
      .catch((e) => { setStudents([]); setMsg({ type: "error", text: e.message }); });
    api.verifyRequests().then(setRequests).catch(() => setRequests([]));
  };
  useEffect(load, [scope]);

  const search = async () => {
    if (q.trim().length < 2) {
      setMsg({ type: "error", text: "2글자 이상 입력해주세요." });
      return;
    }
    setSearching(true);
    setMsg(null);
    try { setResults(await api.verifySearch(q.trim())); }
    catch (e) { setMsg({ type: "error", text: e.message }); }
    finally { setSearching(false); }
  };

  // 버튼 하나를 누르는 동안 다른 버튼이 같이 눌리지 않게 막는다.
  const run = async (id, fn, okText) => {
    setBusyId(id);
    setMsg(null);
    try {
      await fn();
      setMsg({ type: "ok", text: okText });
      load();
      if (results) setResults(await api.verifySearch(q.trim()).catch(() => results));
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusyId(null);
    }
  };

  const cls = className.trim();
  const where = cls ? `${cls}(으)로` : "내 학급으로";

  const register = (u) => {
    if (u.registered && u.teacher_name && !u.is_mine) {
      if (!window.confirm(`${u.name} 학생은 지금 ${u.teacher_name} 선생님 반(${u.class_name || "학급 미정"})입니다.\n내 반으로 옮길까요?`)) return;
    }
    run(`s${u.id}`, () => api.verifyRegister(u.id, cls),
      `${u.name} 학생을 재학생으로 인증했습니다. ${where} 들어갑니다.`);
  };

  const approve = (r) => run(`a${r.verification_id}`, () => api.verifyApprove(r.verification_id, cls),
    `${r.name} 학생의 인증 신청을 승인했습니다.`);

  const reject = (r) => {
    if (!window.confirm(`${r.name} 학생의 인증 신청을 거절할까요?`)) return;
    run(`r${r.verification_id}`, () => api.verifyReject(r.verification_id),
      `${r.name} 학생의 인증 신청을 거절했습니다.`);
  };

  const unregister = (s) => {
    if (!window.confirm(
      `${s.name} 학생의 재학생 인증을 해제할까요?\n해제하면 학생이 일지를 선생님께 제출할 수 없고, 내 학급 명단에서 빠집니다.`)) return;
    run(`u${s.user_id}`, () => api.verifyUnregister(s.user_id),
      `${s.name} 학생의 재학생 인증을 해제했습니다.`);
  };

  return (
    <div className="wrap page">
      <span className="label">선생님</span>
      <h1>재학생 인증</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        우리 학교 학생을 찾아 재학생으로 인증하세요. 인증한 학생은 <b>내 학급 학생</b>이 되고,
        일지를 선생님께 제출할 수 있습니다. 학생 기록은 학생이 <b>제출한 일지만</b> 보입니다.
      </p>

      <div className="panel" style={{ marginTop: 14 }}>
        <div className="field" style={{ maxWidth: 260 }}>
          <label className="label">인증할 때 넣을 학급 (예: 2학년 3반)</label>
          <input className="input" value={className} onChange={(e) => setClassName(e.target.value)}
            placeholder="2학년 3반" />
        </div>
        <p className="meta" style={{ marginTop: 6 }}>
          처음에는 선생님 계정에 적힌 담당 학급이 들어 있습니다.
        </p>
      </div>

      {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 14 }}>{msg.text}</div>}

      {requests.length > 0 && (
        <div className="panel" style={{ marginTop: 14 }}>
          <b>인증 신청 대기 ({requests.length})</b>
          <div style={{ display: "grid", gap: 10, marginTop: 10 }}>
            {requests.map((r) => (
              <div key={r.verification_id} className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{r.name}</div>
                  <div className="meta">
                    {r.email}{r.phone && <> · <span style={{ whiteSpace: "nowrap" }}>{r.phone}</span></>}
                    {r.note ? ` · ${r.note}` : ""}
                  </div>
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <button className="btn btn-sm" disabled={!!busyId} onClick={() => approve(r)}>
                    {busyId === `a${r.verification_id}` ? "처리 중…" : "승인"}
                  </button>
                  <button className="btn btn-sm btn-ghost" disabled={!!busyId} onClick={() => reject(r)}>
                    거절
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="panel" style={{ marginTop: 14 }}>
        <b>학생 찾아 인증하기</b>
        <p className="meta" style={{ marginTop: 4, lineHeight: 1.6 }}>
          학생이 먼저 기록해(또는 우리동네 직업계고)에 회원가입해야 찾을 수 있습니다.
          같은 이름이 여럿이면 이메일과 휴대폰번호 끝자리로 확인하세요.
        </p>
        <div className="row" style={{ gap: 8, marginTop: 10 }}>
          <input className="input" style={{ flex: 1, minWidth: 200 }} value={q}
            placeholder="이름 / 이메일 / 휴대폰번호"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className="btn btn-sm" onClick={search} disabled={searching}>
            {searching ? "찾는 중…" : "찾기"}
          </button>
        </div>

        {results && (
          <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
            {results.length === 0 ? (
              <p className="meta">찾는 학생이 없습니다. 학생이 회원가입했는지 확인해주세요.</p>
            ) : results.map((u) => {
              return (
                <div key={u.id} className="row" style={{ justifyContent: "space-between" }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>
                      {u.name}
                      {!u.in_diary && (
                        <span className="meta" style={{ fontWeight: 400, marginLeft: 6 }}>기록해 미사용</span>
                      )}
                    </div>
                    <div className="meta">{u.email}{u.phone && <> · <span style={{ whiteSpace: "nowrap" }}>{u.phone}</span></>}</div>
                  </div>
                  {u.registered ? (
                    <div className="row" style={{ gap: 6 }}>
                      <span className="badge badge-done">
                        인증됨{u.teacher_name ? ` · ${u.teacher_name} 선생님` : ""}
                        {u.class_name ? ` · ${u.class_name}` : ""}
                      </span>
                      {!u.is_mine && (
                        <button className="btn btn-sm btn-ghost" disabled={!!busyId}
                          onClick={() => register(u)}>내 반으로</button>
                      )}
                    </div>
                  ) : (
                    <button className="btn btn-sm" disabled={!!busyId} onClick={() => register(u)}>
                      {busyId === `s${u.id}` ? "처리 중…" : "재학생 인증"}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="panel" style={{ marginTop: 14 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <b>인증된 학생 {students ? `(${students.length})` : ""}</b>
          <div className="row" style={{ gap: 6 }}>
            {[["mine", "내가 인증한 학생"], ["all", "우리 학교 전체"]].map(([k, label]) => (
              <button key={k} className={`btn btn-sm ${scope === k ? "" : "btn-ghost"}`}
                onClick={() => setScope(k)}>{label}</button>
            ))}
          </div>
        </div>
        {!students ? (
          <p className="meta" style={{ marginTop: 10 }}>불러오는 중…</p>
        ) : students.length === 0 ? (
          <p className="meta" style={{ marginTop: 10 }}>
            {scope === "mine" ? "아직 인증한 학생이 없습니다. 위에서 학생을 찾아 인증하세요." : "인증된 학생이 없습니다."}
          </p>
        ) : (
          <div style={{ display: "grid", gap: 10, marginTop: 10 }}>
            {students.map((s) => (
              <div key={s.verification_id} className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>
                    {s.name} <span className="meta" style={{ fontWeight: 400 }}>{s.class_name}</span>
                    {!s.in_diary && (
                      <span className="meta" style={{ fontWeight: 400, marginLeft: 6 }}>기록해 미사용</span>
                    )}
                  </div>
                  <div className="meta">
                    {s.email}
                    {scope === "all" && s.teacher_name ? ` · ${s.teacher_name} 선생님` : ""}
                  </div>
                </div>
                {s.is_mine && (
                  <button className="btn btn-sm btn-ghost" disabled={!!busyId} onClick={() => unregister(s)}>
                    {busyId === `u${s.user_id}` ? "처리 중…" : "인증 해제"}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
        <p className="meta" style={{ marginTop: 12, lineHeight: 1.7 }}>
          ‘기록해 미사용’은 아직 기록해에 로그인한 적이 없는 학생입니다. 인증은 그대로 유지되고,
          학생이 처음 로그인하면 바로 반영됩니다.
        </p>
      </div>
    </div>
  );
}
