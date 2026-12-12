// 학과 정보: 학과 설명·자격증·하는 일·학과 찾기 테스트 계열. 총괄은 학과 추가·순서·이름·삭제.
// 학과 목록은 우동직 학교 정보의 '개설 학과'와 같은 곳에 저장된다(한 군데).
import { useEffect, useState } from "react";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { InlineConfirm, Loading, Msg, toLines } from "./AdminCommon";

// 학교가 비워 둔 칸은 학과 이름으로 정리한 기본 정보(서버 defaults)로 미리 채운다. 중학생 화면도 같은 값을 보여 준다.
const prefilled = (d) => {
  const dd = d.defaults;
  if (!dd) return [];
  return ["code", "one_line", "certs", "jobs"].filter((k) => (Array.isArray(d[k]) ? d[k].length === 0 : !d[k])
    && (Array.isArray(dd[k]) ? dd[k].length > 0 : !!dd[k]));
};
const formOf = (d) => {
  const auto = prefilled(d);
  const v = (k) => (auto.includes(k) ? d.defaults[k] : d[k]);
  return {
    name: d.name, code: v("code"), one_line: v("one_line"),
    certs: v("certs").join("\n"), jobs: v("jobs").join("\n"), fields: [...d.fields],
  };
};

function DeptEditor({ dept, options, canManage, onSaved }) {
  const [form, setForm] = useState(() => formOf(dept));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const toggleField = (key) => setForm({
    ...form, fields: form.fields.includes(key) ? form.fields.filter((x) => x !== key) : [...form.fields, key],
  });

  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const body = {
        code: form.code.trim(), one_line: form.one_line.trim(),
        certs: toLines(form.certs), jobs: toLines(form.jobs), fields: form.fields,
      };
      if (canManage && form.name.trim() && form.name.trim() !== dept.name) body.name = form.name.trim();
      const row = await pv.saveDept(dept.name, body);
      setMsg(okMsg(body.name ? `학과 이름을 「${row.name}」(으)로 바꾸고 저장했어요. 문의·선배 이야기·영상·진로에도 같이 바뀌었어요.`
        : "저장했어요. 중학생 화면에 바로 보여요."));
      onSaved(row, !!body.name);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  return (
    <div className="panel">
      <h3>{dept.name}</h3>
      {prefilled(dept).length > 0 && (
        <p className="pva-small" style={{ margin: "0 0 10px" }}>
          비어 있던 칸은 학과 이름으로 정리한 <b>기본 정보</b>로 채워 두었어요(중학생 화면에도 이렇게 보여요).
          우리 학교에 맞게 고치거나 그대로 저장하면 우리 학교 정보가 돼요. 칸을 비우고 저장하면 다시 기본 정보가 보여요.
        </p>
      )}
      <div className="pv-form">
        <div className="two">
          <div className="field">
            <label className="label" htmlFor="pvd-name">학과 이름</label>
            <input id="pvd-name" className="input" value={form.name} onChange={set("name")} disabled={!canManage} maxLength={60} />
            {!canManage && <span className="pva-small">학과 이름은 총괄 선생님만 바꿀 수 있어요.</span>}
          </div>
          <div className="field">
            <label className="label" htmlFor="pvd-code">영문 약칭 (선택)</label>
            <input id="pvd-code" className="input" value={form.code} onChange={set("code")} maxLength={12} placeholder="예: ELEC" />
            <span className="pva-small">영문·숫자 12자까지, 저장하면 대문자로 바뀌어요.</span>
          </div>
        </div>
        <div className="field">
          <label className="label" htmlFor="pvd-one">한 줄 설명</label>
          <textarea id="pvd-one" className="textarea" style={{ minHeight: 64 }} value={form.one_line} onChange={set("one_line")}
            maxLength={200} placeholder="예: 전기 설비를 설계하고 시공하는 기술을 배워요." />
        </div>
        <div className="two">
          <div className="field">
            <label className="label" htmlFor="pvd-certs">따는 자격증 (한 줄에 하나씩)</label>
            <textarea id="pvd-certs" className="textarea" value={form.certs} onChange={set("certs")}
              placeholder={"전기기능사\n전기산업기사"} />
          </div>
          <div className="field">
            <label className="label" htmlFor="pvd-jobs">이런 일을 해요 (한 줄에 하나씩)</label>
            <textarea id="pvd-jobs" className="textarea" value={form.jobs} onChange={set("jobs")}
              placeholder={"건물 전기 설비 시공\n발전소·변전소 운전"} />
          </div>
        </div>
        <div className="field">
          <span className="label">학과 찾기 테스트 계열</span>
          <div className="pva-checks">
            {options.map((o) => (
              <label className="pva-check" key={o.key}>
                <input type="checkbox" checked={form.fields.includes(o.key)} onChange={() => toggleField(o.key)} />
                <span>{o.label}</span>
              </label>
            ))}
          </div>
          <span className="pva-small">
            중학생 「학과 찾기 테스트」에서 이 학과를 어느 계열로 볼지 골라요.
            {!dept.fields_custom && " 지금은 학과 이름을 보고 저절로 고른 계열이에요."} 모두 비우고 저장하면 다시 저절로 골라요.
          </span>
        </div>
        <Msg msg={msg} />
        <div className="pva-row end">
          <button type="button" className="btn btn-signal" onClick={save} disabled={busy}>{busy ? "저장 중…" : "저장하기"}</button>
        </div>
      </div>
    </div>
  );
}

export default function AdminDepts({ refresh, go }) {
  const [data, setData] = useState(null);
  const [pick, setPick] = useState("");
  const [newName, setNewName] = useState("");
  const [confirmDel, setConfirmDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => pv.depts().then(setData).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const { depts, field_options: options, can_manage: canManage } = data;
  const mine = depts.filter((d) => d.can_edit);
  const current = mine.find((d) => d.name === pick) || mine[0];

  const afterListChange = async (res, text) => {
    setMsg(okMsg(text));
    await load();
    refresh();
    return res;
  };

  const move = async (i, dir) => {
    const names = depts.map((d) => d.name);
    const j = i + dir;
    [names[i], names[j]] = [names[j], names[i]];
    setBusy(true); setMsg(null);
    try {
      await pv.deptOrder(names);
      await afterListChange(null, "순서를 바꿨어요. 중학생 화면과 우동직 학교 정보에 이 순서로 보여요.");
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const add = async () => {
    const name = newName.trim();
    if (name.length < 2) return setMsg(errMsg("학과 이름을 2자 이상 적어 주세요."));
    setBusy(true); setMsg(null);
    try {
      const r = await pv.addDept(name);
      setNewName("");
      setPick(name);
      await afterListChange(r, r.message || "학과를 추가했어요.");
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const remove = async (name) => {
    setBusy(true); setMsg(null);
    try {
      await pv.deleteDept(name);
      setConfirmDel(null);
      await afterListChange(null, `「${name}」을(를) 지웠어요.`);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const onSaved = (row, renamed) => {
    if (renamed) {
      setPick(row.name);
      load();
      refresh();
    } else {
      setData((x) => ({ ...x, depts: x.depts.map((d) => (d.name === row.name ? row : d)) }));
    }
  };

  return (
    <>
      <div className="notice notice-info">
        학교가 직접 쓰는 학과 소개예요. 저장하면 중학생 화면에 바로 보여요.
        졸업 후 진로(취업·진학·군대·부사관·기타)는{" "}
        <button type="button" className="pv-link" onClick={() => go("career")}>「졸업생 진로」 탭</button>에서 따로 넣어요.
      </div>

      <Msg msg={msg} />

      {canManage && (
        <div className="panel">
          <h3>학과 목록 관리</h3>
          <p className="pva-muted" style={{ marginBottom: 8 }}>
            우동직 학교 정보의 &lsquo;개설 학과&rsquo;와 같은 목록이에요. 여기서 추가·순서·이름·삭제를 바꾸면 우동직에도 같이 바뀌어요.
            순서는 중학생 화면에 보이는 순서예요.
          </p>
          {depts.length === 0 ? (
            <p className="pva-muted">아직 등록된 학과가 없어요. 아래에서 추가해 주세요.</p>
          ) : (
            <div className="pva-deptlist">
              {depts.map((d, i) => (
                <div key={d.name}>
                  <span className="name"><b>{i + 1}.</b> {d.name} {d.code && <span className="pv-code">{d.code}</span>}</span>
                  <span className="pva-row" style={{ gap: 6 }}>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy || i === 0}
                      onClick={() => move(i, -1)} aria-label={`${d.name} 위로`}>▲</button>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy || i === depts.length - 1}
                      onClick={() => move(i, 1)} aria-label={`${d.name} 아래로`}>▼</button>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !!d.locked_reason}
                      onClick={() => setConfirmDel(d.name)}>삭제</button>
                  </span>
                  {d.locked_reason && (
                    <span className="pva-small" style={{ flexBasis: "100%" }}>
                      {d.locked_reason}이(가) 연결된 학과라 지울 수 없어요.
                    </span>
                  )}
                  {confirmDel === d.name && (
                    <div style={{ flexBasis: "100%" }}>
                      <InlineConfirm busy={busy} onCancel={() => setConfirmDel(null)} onOk={() => remove(d.name)}
                        text={<><b>「{d.name}」을(를) 지울까요?</b> 학과 소개와 학과 영상 칸도 함께 지워져요.</>} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <div className="pva-row" style={{ marginTop: 12, alignItems: "flex-end" }}>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label className="label" htmlFor="pvd-new">새 학과 이름</label>
              <input id="pvd-new" className="input" value={newName} maxLength={60} placeholder="예: 조리과학과"
                onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") add(); }} />
            </div>
            <button type="button" className="btn btn-signal" onClick={add} disabled={busy}>학과 추가</button>
          </div>
          <p className="pva-small" style={{ marginTop: 8 }}>
            문의·선배 이야기·설명회가 연결된 학과는 지울 수 없어요. 새 학과는 아래에서 학과 찾기 테스트 계열을 골라 주세요.
          </p>
        </div>
      )}

      {mine.length === 0 ? (
        <div className="panel">
          <p className="pva-muted">
            학과 정보는 학과 담당 선생님과 총괄 선생님이 고쳐요. 입학 담당 선생님은 중학생 화면에서 볼 수만 있어요.
          </p>
        </div>
      ) : (
        <>
          {mine.length > 1 && (
            <div className="pv-chips" role="group" aria-label="고칠 학과 고르기">
              {mine.map((d) => (
                <button key={d.name} type="button" className="pv-chip" aria-pressed={current.name === d.name}
                  onClick={() => setPick(d.name)}>{d.name}</button>
              ))}
            </div>
          )}
          {!canManage && <p className="pva-small">내 담당 학과만 고칠 수 있어요.</p>}
          <DeptEditor key={current.name} dept={current} options={options} canManage={canManage} onSaved={onSaved} />
        </>
      )}
    </>
  );
}
