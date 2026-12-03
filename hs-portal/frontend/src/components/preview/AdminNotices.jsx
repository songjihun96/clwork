// 학교 공지사항 관리(2026-12-03 사용자 지시 "학교가 공지를 올릴 수 있게").
// 올린 글은 중학생 화면 「학교 공지사항」 탭에 바로 보인다. 글만(파일은 자료실에).
import { useEffect, useState } from "react";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { InlineConfirm, Loading, Msg } from "./AdminCommon";

const EMPTY = { title: "", body: "", pinned: false };

function NoticeForm({ value, onChange, limits, idp }) {
  return (
    <div className="pv-form">
      <div className="field">
        <label className="label" htmlFor={`${idp}-title`}>제목</label>
        <input id={`${idp}-title`} className="input" value={value.title} maxLength={limits.title_max}
          placeholder="예: 2028학년도 신입생 입학 설명회 일정 안내"
          onChange={(e) => onChange({ ...value, title: e.target.value })} />
      </div>
      <div className="field">
        <label className="label" htmlFor={`${idp}-body`}>내용</label>
        <textarea id={`${idp}-body`} className="textarea" rows={8} value={value.body} maxLength={limits.body_max}
          placeholder="중학생과 학부모가 볼 안내를 적어 주세요."
          onChange={(e) => onChange({ ...value, body: e.target.value })} />
        <span className="pva-small" style={{ textAlign: "right" }}>{value.body.length} / {limits.body_max}자</span>
      </div>
      <label className="pva-check">
        <input type="checkbox" checked={value.pinned} onChange={(e) => onChange({ ...value, pinned: e.target.checked })} />
        맨 위에 고정
      </label>
    </div>
  );
}

function NoticeItem({ item, limits, onChanged }) {
  const [edit, setEdit] = useState(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const save = async () => {
    if (edit.title.trim().length < 2) return setMsg(errMsg("공지 제목을 적어 주세요."));
    if (!edit.body.trim()) return setMsg(errMsg("공지 내용을 적어 주세요."));
    setBusy(true); setMsg(null);
    try {
      await pv.editNotice(item.id, edit);
      okMsg("저장했어요.");
      setEdit(null);
      onChanged();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true); setMsg(null);
    try {
      await pv.deleteNotice(item.id);
      okMsg("공지를 지웠어요.");
      onChanged();
    } catch (e) { setMsg(errMsg(e.message)); setBusy(false); }
  };

  return (
    <div className="pva-stack" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
      {edit ? (
        <>
          <NoticeForm value={edit} onChange={setEdit} limits={limits} idp={`pvn-${item.id}`} />
          <Msg msg={msg} />
          <div className="pva-row end">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setEdit(null); setMsg(null); }} disabled={busy}>취소</button>
            <button type="button" className="btn btn-signal btn-sm" onClick={save} disabled={busy}>{busy ? "저장 중…" : "저장"}</button>
          </div>
        </>
      ) : (
        <>
          <div className="pva-row" style={{ alignItems: "flex-start" }}>
            <div style={{ flex: 1, minWidth: 220, display: "grid", gap: 4 }}>
              <div className="pva-row" style={{ gap: 6 }}>
                {item.pinned && <span className="badge badge-cat">고정</span>}
                <span className="pva-small">{item.date} · 조회 {item.views}{item.edited ? " · 고친 글" : ""}</span>
              </div>
              <b>{item.title}</b>
              <p className="pva-muted" style={{ margin: 0, whiteSpace: "pre-wrap", display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{item.body}</p>
            </div>
            <div className="pva-row" style={{ gap: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm"
                onClick={() => setEdit({ title: item.title, body: item.body, pinned: item.pinned })}>고치기</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmDel(true)}>삭제</button>
            </div>
          </div>
          <Msg msg={msg} />
          {confirmDel && (
            <InlineConfirm busy={busy} onCancel={() => setConfirmDel(false)} onOk={remove}
              text={<><b>「{item.title}」을(를) 지울까요?</b> 중학생 화면에서 바로 빠지고 되돌릴 수 없어요.</>} />
          )}
        </>
      )}
    </div>
  );
}

export default function AdminNotices({ summary }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => pv.notices().then(setData).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const add = async () => {
    if (form.title.trim().length < 2) return setMsg(errMsg("공지 제목을 적어 주세요."));
    if (!form.body.trim()) return setMsg(errMsg("공지 내용을 적어 주세요."));
    setBusy(true); setMsg(null);
    try {
      await pv.addNotice(form);
      setMsg(okMsg("올렸어요. 중학생 화면 「학교 공지사항」에 바로 보여요."));
      setForm(EMPTY);
      load();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const schoolId = summary?.school?.id;
  return (
    <>
      <div className="panel">
        <h3>공지 올리기</h3>
        <p className="pva-muted" style={{ margin: "4px 0 12px" }}>
          학교 미리보기의 「학교 공지사항」 탭에 누구나 볼 수 있게 올라가요. 파일은 자료실에 올리고, 학생 개인정보는 적지 마세요.
        </p>
        <NoticeForm value={form} onChange={setForm} limits={data} idp="pvn-new" />
        <Msg msg={msg} />
        <div className="pva-row end">
          {schoolId && <a className="btn btn-ghost" href={`/schools/${schoolId}?tab=notice`} target="_blank" rel="noopener">중학생 화면에서 보기</a>}
          <button type="button" className="btn btn-signal" onClick={add} disabled={busy}>{busy ? "올리는 중…" : "올리기"}</button>
        </div>
      </div>

      <div className="panel">
        <h3>올린 공지 ({data.items.length})</h3>
        {data.items.length === 0 ? (
          <p className="pva-muted">아직 올린 공지가 없어요.</p>
        ) : (
          <div className="pva-stack">
            {data.items.map((x) => <NoticeItem key={x.id} item={x} limits={data} onChanged={load} />)}
          </div>
        )}
      </div>
    </>
  );
}
