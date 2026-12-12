// 선생님 계정(총괄만): 초대 메일로 계정 만들기, 이미 가입한 계정에 권한 주기, 담당 바꾸기, 비밀번호 재설정 메일, 사용 중지/다시 사용.
// 2026-12-01 학교 관리의 독립 탭 '선생님 계정'(TeacherAccountsTab)으로 옮겼다(학교 미리보기 하위 탭에서 찾기 어렵다는 요청).
import { useEffect, useState } from "react";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { Loading, Msg } from "./AdminCommon";

const STATUS = {
  invited: ["초대 메일 보냄", "badge"],
  active: ["사용 중", "badge-done"],
  off: ["사용 중지", "badge-important"],
};
const roleValue = (a) => (a.role === "admission" ? "admission" : `dept:${a.department}`);
const parseRole = (v) => (v === "admission" ? { role: "admission", department: "" } : { role: "dept", department: v.slice(5) });

function DevLink({ link }) {
  if (!link) return null;
  return (
    <p className="pva-small" style={{ overflowWrap: "anywhere" }}>
      개발 서버 확인용 링크: <a href={link} target="_blank" rel="noopener noreferrer">{link}</a>
    </p>
  );
}

function RoleSelect({ value, depts, onChange, disabled, id, label }) {
  // 학과가 지워졌거나 아직 안 정한 계정도 지금 값이 그대로 보이게.
  const extra = value.startsWith("dept:") && !depts.includes(value.slice(5)) ? value.slice(5) : null;
  return (
    <select id={id} className="select" value={value} onChange={onChange} disabled={disabled} aria-label={label}>
      {extra !== null && <option value={value} disabled>{extra ? `${extra} 담당` : "학과 담당(학과 미정)"}</option>}
      <option value="admission">입학 담당</option>
      {depts.map((d) => <option key={d} value={`dept:${d}`}>{d} 담당</option>)}
    </select>
  );
}

export default function AdminAccounts({ summary, refresh }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState({ name: "", email: "", role: "admission" });
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [devLink, setDevLink] = useState("");
  const [rowMsg, setRowMsg] = useState(null);
  const [grant, setGrant] = useState({ email: "", role: "admission" });
  const [grantMsg, setGrantMsg] = useState(null);

  const load = () => pv.accounts().then(setData).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const invite = async () => {
    if (form.name.trim().length < 2) return setMsg(errMsg("선생님 이름을 적어 주세요."));
    if (!form.email.trim()) return setMsg(errMsg("학교 이메일을 적어 주세요."));
    const r = parseRole(form.role);
    if (r.role === "dept" && !r.department) return setMsg(errMsg("담당 학과를 골라 주세요."));
    setBusy("invite"); setMsg(null); setDevLink("");
    try {
      const res = await pv.invite({ name: form.name.trim(), email: form.email.trim(), ...r });
      setMsg(res.mail_ready === false
        ? { type: "info", text: `${res.message} (메일 서버가 아직 설정되지 않아 메일이 나가지 않았을 수 있어요.)` }
        : okMsg(res.message));
      setDevLink(res.dev_link || "");
      setForm({ name: "", email: "", role: form.role });
      load(); refresh && refresh();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const grantExisting = async () => {
    if (!grant.email.trim()) return setGrantMsg(errMsg("선생님이 가입한 이메일을 적어 주세요."));
    const r = parseRole(grant.role);
    if (r.role === "dept" && !r.department) return setGrantMsg(errMsg("담당 학과를 골라 주세요."));
    setBusy("grant"); setGrantMsg(null);
    try {
      const res = await pv.grantAccount({ email: grant.email.trim(), ...r });
      setGrantMsg(okMsg(res.message));
      setGrant({ email: "", role: grant.role });
      load(); refresh && refresh();
    } catch (e) { setGrantMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const changeRole = async (a, v) => {
    setBusy(a.id); setRowMsg(null);
    try {
      await pv.editAccount(a.id, parseRole(v));
      setRowMsg(okMsg(`${a.name} 선생님 담당을 바꿨어요.`));
      load(); refresh && refresh();
    } catch (e) { setRowMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const reset = async (a) => {
    setBusy(a.id); setRowMsg(null);
    try {
      const res = await pv.resetAccount(a.id);
      setRowMsg(res.dev_link
        ? { type: "info", text: <>{res.message}<DevLink link={res.dev_link} /></> }
        : okMsg(res.message));
    } catch (e) { setRowMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const toggle = async (a) => {
    setBusy(a.id); setRowMsg(null);
    try {
      const on = a.status === "off";
      await pv.activeAccount(a.id, on);
      setRowMsg(okMsg(on ? `${a.name} 선생님 계정을 다시 쓸 수 있어요.` : `${a.name} 선생님 계정을 사용 중지했어요. 이제 로그인할 수 없어요.`));
      load(); refresh && refresh();
    } catch (e) { setRowMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  return (
    <>
      <div className="panel">
        <h3>새 선생님 계정 만들기</h3>
        {summary?.accounts && (
          <p className="pva-muted" style={{ margin: "-4px 0 10px" }}>
            {summary.plan.label} 플랜 · 계정 {summary.accounts.used}개 사용
            {summary.accounts.limit == null ? " (제한 없음)" : ` / ${summary.accounts.limit}개까지(총괄 포함)`}
          </p>
        )}
        {summary?.accounts?.limit != null && summary.accounts.used >= summary.accounts.limit && (
          <div className="notice notice-info" style={{ marginBottom: 10 }}>
            {summary.accounts.limit <= 1
              ? "무료 플랜은 총괄(학교 계정) 1명만 쓸 수 있어요. 선생님 계정은 베이직 플랜부터 만들 수 있어요."
              : "플랜의 계정 수를 모두 썼어요. 더 만들려면 쓰지 않는 계정을 사용 중지하거나 플랜을 올려 주세요."}
          </div>
        )}
        <div className="pv-form">
          <div className="three">
            <div className="field">
              <label className="label" htmlFor="pva-name">이름</label>
              <input id="pva-name" className="input" value={form.name} maxLength={60} placeholder="예: 홍길동"
                onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pva-mail">학교 이메일</label>
              <input id="pva-mail" type="email" className="input" value={form.email} maxLength={120} placeholder="예: teacher@school.hs.kr"
                onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pva-role">담당</label>
              <RoleSelect id="pva-role" value={form.role} depts={data.depts} onChange={(e) => setForm({ ...form, role: e.target.value })} />
            </div>
          </div>
          <Msg msg={msg} />
          <DevLink link={devLink} />
          <div className="pva-row between">
            <span className="pva-small">
              초대 메일의 링크에서 선생님이 비밀번호를 직접 정해요(총괄 선생님도 비밀번호를 몰라요).
            </span>
            <button type="button" className="btn btn-signal" onClick={invite} disabled={busy === "invite"}>
              {busy === "invite" ? "보내는 중…" : "계정 만들고 초대 메일 보내기"}
            </button>
          </div>
        </div>
      </div>

      <div className="panel">
        <h3>이미 가입한 선생님에게 권한 주기</h3>
        <p className="pva-muted" style={{ margin: "-4px 0 10px" }}>
          우리동네 직업계고·기록해·준비해에서 이미 쓰는 이메일이면 여기서 권한만 더해요. 비밀번호는 선생님이 쓰던 그대로예요.
        </p>
        <div className="pv-form">
          <div className="three">
            <div className="field" style={{ gridColumn: "span 2" }}>
              <label className="label" htmlFor="pva-gmail">선생님이 가입한 이메일</label>
              <input id="pva-gmail" type="email" className="input" value={grant.email} maxLength={120} placeholder="예: teacher@school.hs.kr"
                onChange={(e) => setGrant({ ...grant, email: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pva-grole">담당</label>
              <RoleSelect id="pva-grole" value={grant.role} depts={data.depts} onChange={(e) => setGrant({ ...grant, role: e.target.value })} />
            </div>
          </div>
          <Msg msg={grantMsg} />
          <div className="pva-row between">
            <span className="pva-small">재학생 인증을 받은 학생 계정이나 다른 학교 계정에는 줄 수 없어요.</span>
            <button type="button" className="btn btn-signal" onClick={grantExisting} disabled={busy === "grant"}>
              {busy === "grant" ? "주는 중…" : "선생님 권한 주기"}
            </button>
          </div>
        </div>
      </div>

      <div className="panel">
        <h3>선생님 계정 ({data.items.length + 1})</h3>
        <Msg msg={rowMsg} style={{ marginBottom: 12 }} />
        <div className="pva-scroll">
          <table className="table" style={{ minWidth: 720 }}>
            <thead><tr><th>이름</th><th>담당</th><th>이메일</th><th>상태</th><th>관리</th></tr></thead>
            <tbody>
              <tr>
                <td>{data.me.name}</td>
                <td><b>{data.me.label}</b></td>
                <td className="pva-mono">{data.me.email}</td>
                <td><span className="badge badge-done">사용 중</span></td>
                <td><span className="pva-small">본인</span></td>
              </tr>
              {data.items.map((a) => {
                const [label, cls] = STATUS[a.status] || [a.status, "badge"];
                return (
                  <tr key={a.id} style={a.status === "off" ? { color: "var(--steel-light)" } : undefined}>
                    <td style={{ whiteSpace: "nowrap" }}>{a.name}</td>
                    <td style={{ minWidth: 150 }}>
                      <RoleSelect value={roleValue(a)} depts={data.depts} disabled={busy === a.id} label={`${a.name} 담당`}
                        onChange={(e) => changeRole(a, e.target.value)} />
                      {a.role === "dept" && !data.depts.includes(a.department) && (
                        <span className="pva-small">학과를 다시 골라 주세요</span>
                      )}
                    </td>
                    <td className="pva-mono">{a.email}</td>
                    <td><span className={`badge ${cls}`}>{label}</span></td>
                    <td>
                      <span className="pva-row" style={{ gap: 6, flexWrap: "nowrap" }}>
                        <button type="button" className="btn btn-ghost btn-sm" style={{ whiteSpace: "nowrap" }}
                          disabled={busy === a.id || a.status === "off"} onClick={() => reset(a)}>
                          {a.status === "invited" ? "초대 메일 다시 보내기" : "비밀번호 재설정 메일"}
                        </button>
                        <button type="button" className="btn btn-ghost btn-sm" style={{ whiteSpace: "nowrap" }}
                          disabled={busy === a.id} onClick={() => toggle(a)}>
                          {a.status === "off" ? "다시 사용" : "사용 중지"}
                        </button>
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {data.items.length === 0 && <p className="pva-muted" style={{ marginTop: 10 }}>아직 만든 선생님 계정이 없어요.</p>}
      </div>

      <div className="notice notice-info">
        총괄 선생님 = 이 학교 계정이에요. 학과 담당 선생님은 자기 학과 문의·학과 정보·학과 진로·학과 영상만 보고 고쳐요.
        입학 담당은 학교 문의를 맡아요. 선배 이야기·설명회·자료실·보도자료는 모든 선생님이 함께 써요.
        비밀번호는 선생님이 초대 메일 링크에서 직접 정해요(총괄도 몰라요). 학교를 옮긴 선생님은 &lsquo;사용 중지&rsquo;를 눌러 주세요.
      </div>
    </>
  );
}
