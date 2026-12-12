// 자료실 관리: 올린 자료는 중학생 「자료실」에 바로 보이고, 새 자료 알림을 신청한 사람에게 이메일이 간다.
import { useEffect, useState } from "react";
import { fmtSize, pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { InlineConfirm, Loading, Msg } from "./AdminCommon";

const LIB_MAX = 20 * 1024 * 1024;
const ACCEPT = ".pdf,.hwp,.hwpx,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,.zip,.txt";

function FileInput({ id, file, setFile, label }) {
  const pick = (e) => {
    const f = e.target.files?.[0] || null;
    e.target.value = "";
    if (f && f.size > LIB_MAX) { errMsg("파일은 20MB 이하만 올릴 수 있어요."); return; }
    setFile(f);
  };
  return (
    <div className="pva-row">
      <label className="btn btn-ghost btn-sm" htmlFor={id} style={{ cursor: "pointer" }}>
        {label}
        <input id={id} type="file" accept={ACCEPT} onChange={pick} style={{ display: "none" }} />
      </label>
      {file ? (
        <span className="pva-file-mini"><span className="name">{file.name}</span><span>{fmtSize(file.size)}</span>
          <button type="button" className="btn btn-ghost btn-sm" style={{ padding: "2px 8px", fontSize: 12 }} onClick={() => setFile(null)}>빼기</button>
        </span>
      ) : <span className="pva-small">PDF·한글·워드·엑셀·이미지·zip, 20MB까지</span>}
    </div>
  );
}

function LibItem({ item, categories, onChanged }) {
  const [edit, setEdit] = useState(null);
  const [file, setFile] = useState(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const save = async () => {
    if (edit.title.trim().length < 2) return setMsg(errMsg("자료 이름을 적어 주세요."));
    setBusy(true); setMsg(null);
    try {
      await pv.editLibrary(item.id, { ...edit, file });
      okMsg(file ? "파일을 바꾸고 저장했어요." : "저장했어요.");
      setEdit(null); setFile(null);
      onChanged();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true); setMsg(null);
    try {
      await pv.deleteLibrary(item.id);
      okMsg("자료를 지웠어요.");
      onChanged();
    } catch (e) { setMsg(errMsg(e.message)); setBusy(false); }
  };

  return (
    <div className="pva-stack">
      <div className="pv-file">
        <div className="ic">{item.type}</div>
        <div className="grow">
          {edit ? (
            <div className="pv-form">
              <div className="two">
                <input className="input" value={edit.title} maxLength={120} aria-label="자료 이름"
                  onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
                <select className="select" value={edit.category} aria-label="분류"
                  onChange={(e) => setEdit({ ...edit, category: e.target.value })}>
                  {categories.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <input className="input" value={edit.description} maxLength={300} aria-label="한 줄 설명" placeholder="한 줄 설명"
                onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
              <FileInput id={`pvl-f${item.id}`} file={file} setFile={setFile} label="파일 바꾸기 (선택)" />
              <Msg msg={msg} />
              <div className="pva-row end">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setEdit(null); setFile(null); setMsg(null); }} disabled={busy}>취소</button>
                <button type="button" className="btn btn-signal btn-sm" onClick={save} disabled={busy}>{busy ? "저장 중…" : "저장"}</button>
              </div>
            </div>
          ) : (
            <>
              <div className="pva-row" style={{ gap: 6, marginBottom: 2 }}>
                <span className="badge badge-cat">{item.category}</span>
                <span className="pva-small">{item.date} · {fmtSize(item.size)} · 내려받기 {item.downloads}회</span>
              </div>
              <b>{item.title}</b>
              {item.description && <span className="pva-small">{item.description}</span>}
              <span className="pva-small">{item.file_name}</span>
            </>
          )}
        </div>
        {!edit && (
          <div className="pva-row" style={{ gap: 6 }}>
            <button type="button" className="btn btn-ghost btn-sm"
              onClick={() => setEdit({ title: item.title, category: item.category, description: item.description })}>고치기</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmDel(true)}>삭제</button>
          </div>
        )}
      </div>
      {!edit && <Msg msg={msg} />}
      {confirmDel && (
        <InlineConfirm busy={busy} onCancel={() => setConfirmDel(false)} onOk={remove}
          text={<><b>「{item.title}」을(를) 지울까요?</b> 중학생 자료실에서 바로 빠지고 되돌릴 수 없어요.</>} />
      )}
    </div>
  );
}

export default function AdminLibrary() {
  const [data, setData] = useState(null);
  const [form, setForm] = useState({ title: "", category: "", description: "" });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => pv.library().then((d) => {
    setData(d);
    setForm((f) => (f.category ? f : { ...f, category: d.categories[0] || "" }));
  }).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const add = async () => {
    if (form.title.trim().length < 2) return setMsg(errMsg("자료 이름을 적어 주세요."));
    if (!file) return setMsg(errMsg("올릴 파일을 골라 주세요."));
    setBusy(true); setMsg(null);
    try {
      await pv.addLibrary({ ...form, title: form.title.trim(), file });
      setMsg(okMsg(data.subscribers > 0
        ? `올렸어요. 새 자료 알림을 신청한 ${data.subscribers}명에게 이메일이 가요.` : "올렸어요. 중학생 자료실에 바로 보여요."));
      setForm({ title: "", category: form.category, description: "" });
      setFile(null);
      load();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  return (
    <>
      <div className="panel">
        <h3>자료 올리기</h3>
        <div className="pv-form">
          <div className="two">
            <div className="field">
              <label className="label" htmlFor="pvl-title">자료 이름</label>
              <input id="pvl-title" className="input" value={form.title} maxLength={120} placeholder="예: 2028학년도 원서 접수 안내"
                onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvl-cat">분류</label>
              <select id="pvl-cat" className="select" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                {data.categories.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor="pvl-desc">한 줄 설명 (선택)</label>
            <input id="pvl-desc" className="input" value={form.description} maxLength={300} placeholder="무엇이 들어 있는지"
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="field">
            <span className="label">파일</span>
            <FileInput id="pvl-file" file={file} setFile={setFile} label="파일 고르기" />
          </div>
          <p className="pva-small">
            {data.subscribers > 0
              ? `새 자료 알림을 신청한 ${data.subscribers}명에게 이메일이 가요.`
              : "아직 새 자료 알림을 신청한 사람이 없어요. 신청한 사람이 생기면 새 자료를 올릴 때 이메일이 가요."}
            {" "}학생 개인정보가 담긴 파일은 올리지 마세요.
          </p>
          <Msg msg={msg} />
          <div className="pva-row end">
            <button type="button" className="btn btn-signal" onClick={add} disabled={busy}>{busy ? "올리는 중…" : "올리기"}</button>
          </div>
        </div>
      </div>

      <div className="panel pva-lib">
        <h3>올린 자료 ({data.items.length})</h3>
        {data.items.length === 0 ? (
          <p className="pva-muted">아직 올린 자료가 없어요.</p>
        ) : (
          <div className="pva-stack">
            {data.items.map((x) => <LibItem key={x.id} item={x} categories={data.categories} onChanged={load} />)}
          </div>
        )}
      </div>
    </>
  );
}
