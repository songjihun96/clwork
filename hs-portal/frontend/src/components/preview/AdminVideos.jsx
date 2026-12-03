// 영상 관리: 학교 3칸 + 학과마다 3칸. 영상 파일 대신 유튜브 링크(일부 공개도 됨).
import { useEffect, useState } from "react";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { Loading, Msg, youtubeId } from "./AdminCommon";

const keyOf = (dept, slot) => `${dept}|${slot}`;

function Slot({ dept, slot, saved, canEdit, onSaved }) {
  const [form, setForm] = useState(() => ({
    title: saved?.title || "", url: saved?.url || "", consent: !!saved?.consent,
  }));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const vid = youtubeId(form.url) || saved?.video_id || "";
  const id = `pvv-${dept || "school"}-${slot}`.replace(/\s+/g, "");
  const changed = form.title !== (saved?.title || "") || form.url !== (saved?.url || "") || form.consent !== !!saved?.consent;

  const save = async () => {
    if (form.title.trim().length < 2) return setMsg(errMsg("영상 제목을 2자 이상 적어 주세요."));
    if (!youtubeId(form.url)) return setMsg(errMsg("유튜브 영상 주소를 넣어 주세요(youtu.be/… 또는 youtube.com/watch?v=…)."));
    if (!form.consent) return setMsg(errMsg("영상에 나오는 학생의 촬영 동의를 확인하고 체크해 주세요."));
    setBusy(true); setMsg(null);
    try {
      const r = await pv.saveVideo({ department: dept, slot, title: form.title.trim(), url: form.url.trim(), consent: true });
      okMsg(`${slot}번 칸을 저장했어요.`);
      onSaved(r);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  const clear = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await pv.deleteVideo(dept, slot);
      setForm({ title: "", url: "", consent: false });
      okMsg(`${slot}번 칸을 비웠어요.`);
      onSaved(r);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  return (
    <div className="pva-vslot">
      {vid ? (
        <a className="pva-thumb" href={`https://youtu.be/${vid}`} target="_blank" rel="noopener noreferrer"
          style={{ backgroundImage: `url(https://img.youtube.com/vi/${vid}/mqdefault.jpg)` }} aria-label={`${slot}번 영상 유튜브에서 보기`} />
      ) : (
        <div className="pva-thumb">{slot}번 칸 · 비어 있음</div>
      )}
      <div className="pv-form" style={{ gap: 8 }}>
        <div className="two">
          <div className="field">
            <label className="label" htmlFor={`${id}-t`}>{slot}번 제목</label>
            <input id={`${id}-t`} className="input" value={form.title} maxLength={120} disabled={!canEdit}
              placeholder={`예: 3분 만에 보는 ${dept || "우리 학교"}`} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div className="field">
            <label className="label" htmlFor={`${id}-u`}>유튜브 링크</label>
            <input id={`${id}-u`} type="url" className="input" value={form.url} maxLength={300} disabled={!canEdit}
              placeholder="https://youtu.be/..." onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </div>
        </div>
        <label className="pva-check">
          <input type="checkbox" checked={form.consent} disabled={!canEdit} onChange={(e) => setForm({ ...form, consent: e.target.checked })} />
          <span>영상에 나오는 학생의 촬영 동의를 받았어요 (저장하려면 꼭 체크)</span>
        </label>
        <Msg msg={msg} />
        {canEdit && (
          <div className="pva-row">
            <button type="button" className="btn btn-signal btn-sm" onClick={save} disabled={busy || (!changed && !!saved)}>
              {busy ? "저장 중…" : "저장"}
            </button>
            {saved && <button type="button" className="btn btn-ghost btn-sm" onClick={clear} disabled={busy}>비우기</button>}
          </div>
        )}
      </div>
    </div>
  );
}

export default function AdminVideos({ refresh }) {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState(null);

  useEffect(() => { pv.videos().then(setData).catch((e) => setMsg(errMsg(e.message))); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const onSaved = (r) => { setData(r); refresh(); };

  return (
    <>
      <div className="notice notice-info">
        영상 파일 대신 유튜브 링크로 받아요(일부 공개 영상도 돼요). 학생 얼굴이 나오는 영상은 촬영 동의를 받은 것만 올려 주세요.
        영상이 없는 학과는 중학생 화면에 영상 칸이 보이지 않아요. 학교 영상 칸을 모두 비워 두면 우동직 학교 정보의 학교 소개 영상(앞 3개)이 대신 보여요.
      </div>

      {data.slots.map((g) => {
        const filled = g.items.length;
        return (
          <div className="panel" key={g.department || "school"}>
            <div className="pv-head">
              <h3>{g.department ? `${g.department} 영상` : "학교 영상"}</h3>
              <span className="badge">{filled} / 3</span>
            </div>
            {!g.can_edit && (
              <p className="pva-small" style={{ marginBottom: 10 }}>
                {g.department ? "담당 학과만 고칠 수 있어요." : "학교 영상은 총괄·입학 담당 선생님이 고쳐요."}
              </p>
            )}
            <div className="pva-stack" style={{ gap: 14 }}>
              {[1, 2, 3].map((n) => {
                const saved = g.items.find((x) => x.slot === n);
                // 저장·비우기 뒤에는 그 칸만 서버 값으로 다시 채운다(다른 칸에 쓰던 글은 그대로).
                return (
                  <Slot key={`${keyOf(g.department, n)}|${saved?.url || ""}|${saved?.title || ""}`} dept={g.department} slot={n}
                    canEdit={g.can_edit} saved={saved} onSaved={onSaved} />
                );
              })}
            </div>
          </div>
        );
      })}
    </>
  );
}
