// 선배 이야기 관리: ① 학교 공용 아이디(비밀번호·쓰기 기간·열고 닫기·안내문) ② 글 확인·공개·수정 요청·숨김.
import { useEffect, useState } from "react";
import { dot, pv, whoLabel } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { copyText, InlineConfirm, Loading, Msg } from "./AdminCommon";

const GROUPS = [
  ["pending", "확인 대기"],
  ["revise", "수정 요청"],
  ["pub", "공개 중"],
  ["hidden", "숨김"],
];
const STATUS_BADGE = {
  pending: ["확인 대기", "badge-important"],
  revise: ["수정 요청 보냄", "badge"],
  pub: ["공개 중", "badge-done"],
  hidden: ["숨김", "badge"],
};

function AccountBox({ account, setAccount, pageUrl }) {
  const [shown, setShown] = useState(null);     // 방금 만든 비밀번호(한 번만 보여 준다)
  const [start, setStart] = useState(account?.start || "");
  const [end, setEnd] = useState(account?.end || "");
  const [confirmPw, setConfirmPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const makePw = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await pv.seniorPassword();
      setShown({ login_id: r.login_id, password: r.password });
      setAccount(r.account);
      setConfirmPw(false);
      setMsg(okMsg(account ? "비밀번호를 새로 만들었어요. 예전 비밀번호로는 이제 로그인할 수 없어요." : "공용 아이디를 만들었어요."));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const saveAccount = async (isOpen) => {
    setBusy(true); setMsg(null);
    try {
      const a = await pv.seniorAccount({ is_open: isOpen, start: start || null, end: end || null });
      setAccount(a);
      setMsg(okMsg(isOpen === account.is_open ? "쓰기 기간을 저장했어요." : isOpen ? "글쓰기를 열었어요." : "글쓰기를 닫았어요."));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const guideText = () => [
    `[${account.school_name} 선배 이야기 쓰기 안내]`,
    "중학교 때 이야기와 지금 이야기를 후배 중학생들에게 들려 주세요.",
    "",
    `1. ${pageUrl} 에 들어가요.`,
    "2. 「재학생·졸업생」 탭을 누르고 아래 공용 아이디로 로그인해요.",
    `   아이디: ${account.login_id}`,
    `   비밀번호: ${shown?.password || "(선생님이 따로 알려 드려요)"}`,
    `3. 쓰기 기간: ${account.start ? dot(account.start) : "-"} ~ ${account.end ? dot(account.end) : "-"}`,
    "",
    "글을 쓸 때 정한 글 비밀번호(숫자 4~6자리)로 내 글을 고치거나 지울 수 있어요.",
    "선생님이 내용을 확인한 뒤에 중학생 화면에 올라가요. 내 이름은 중학생에게 보이지 않아요.",
  ].join("\n");

  return (
    <div className="panel">
      <div className="pv-head">
        <h3>공용 아이디</h3>
        {account && (account.open ? <span className="badge badge-done">지금 쓸 수 있음</span>
          : account.ended ? <span className="badge badge-important">쓰기 기간 끝남</span>
            : <span className="badge">닫힘</span>)}
      </div>

      {!account ? (
        <div className="pva-stack">
          <p className="pva-muted">
            재학생·졸업생이 선배 이야기를 쓸 때 쓰는 학교 공용 아이디예요. 하나 만들어 학생들에게 나눠 주세요.
            이 아이디로는 우리 학교 선배 이야기 쓰기만 할 수 있어요.
          </p>
          <div><button type="button" className="btn btn-signal" onClick={makePw} disabled={busy}>공용 아이디 만들기</button></div>
        </div>
      ) : (
        <div className="pva-stack">
          <dl className="pva-kv" style={{ margin: 0 }}>
            <dt>아이디</dt><dd className="pva-mono">{account.login_id}</dd>
            <dt>쓰기 기간</dt>
            <dd>{account.start || account.end ? `${dot(account.start) || "-"} ~ ${dot(account.end) || "-"}` : "아직 정하지 않았어요"}</dd>
          </dl>

          <div className="pva-dates">
            <div className="field">
              <label className="label" htmlFor="pvs-start">쓰기 시작일</label>
              <input id="pvs-start" type="date" className="input" value={start} onChange={(e) => setStart(e.target.value)} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-end">쓰기 마감일</label>
              <input id="pvs-end" type="date" className="input" value={end} onChange={(e) => setEnd(e.target.value)} />
            </div>
            <button type="button" className="btn btn-ghost" onClick={() => saveAccount(account.is_open)} disabled={busy}>기간 저장</button>
          </div>

          <div className="pva-row">
            <button type="button" className={`btn btn-sm ${account.is_open ? "btn-ghost" : "btn-signal"}`}
              onClick={() => saveAccount(!account.is_open)} disabled={busy}>
              {account.is_open ? "글쓰기 닫기" : "글쓰기 열기"}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmPw(true)} disabled={busy}>
              비밀번호 새로 만들기
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyText(guideText(), "학생 안내문을 복사했어요.")}>
              학생 안내문 복사
            </button>
          </div>

          {confirmPw && (
            <InlineConfirm okLabel="새로 만들기" busy={busy} onCancel={() => setConfirmPw(false)} onOk={makePw}
              text={<><b>비밀번호를 새로 만들까요?</b> 예전 비밀번호로 로그인한 화면은 바로 끊겨요. 이미 쓴 글은 그대로예요.</>} />
          )}

          <p className="pva-small">
            {account.is_open && !account.open && !account.ended
              ? "글쓰기를 열어 두었지만 아직 쓰기 기간이 아니에요. 시작일이 되면 쓸 수 있어요."
              : account.is_open ? "" : "지금은 닫혀 있어요. 기간을 정하고 '글쓰기 열기'를 눌러 주세요."}
            {" "}기간 밖에는 새 글을 쓸 수 없고, 이미 쓴 글을 고치거나 지우는 건 언제든 돼요.
          </p>
          {account.ended && (
            <div className="notice notice-info">
              쓰기 기간이 끝났어요. 공용 아이디가 밖으로 새지 않게 <b>비밀번호를 새로 만들어</b> 주세요.
            </div>
          )}
        </div>
      )}

      {shown && (
        <div className="pva-secret" style={{ marginTop: 12 }}>
          <b style={{ fontSize: 14 }}>비밀번호는 지금 한 번만 보여요. 복사해 두세요.</b>
          <dl className="pva-kv" style={{ margin: 0 }}>
            <dt>아이디</dt><dd className="pva-mono">{shown.login_id}</dd>
            <dt>비밀번호</dt><dd className="pva-mono" style={{ fontWeight: 700 }}>{shown.password}</dd>
          </dl>
          <div className="pva-row">
            <button type="button" className="btn btn-signal btn-sm"
              onClick={() => copyText(`아이디: ${shown.login_id}\n비밀번호: ${shown.password}`, "아이디와 비밀번호를 복사했어요.")}>
              아이디·비밀번호 복사
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShown(null)}>다 적었어요</button>
          </div>
        </div>
      )}

      <Msg msg={msg} style={{ marginTop: 12 }} />
      <p className="pva-small" style={{ marginTop: 10 }}>
        같은 아이디로 10분 안에 3편 넘게 올라오면 잠시 막아요(유출 대비). 재학생에게는 담임 선생님을 통해, 졸업생에게는 동문 단체방·문자로
        안내문을 보내 주세요. 비밀번호를 새로 만들어도 이미 쓴 글은 그대로이고, 학생은 글 비밀번호로 자기 글을 관리해요.
      </p>
    </div>
  );
}

function StoryCard({ s, onDone }) {
  const [edit, setEdit] = useState(null);       // {before, after, title, body}
  const [fact, setFact] = useState(!!s.fact_checked && s.status !== "pending");
  const [note, setNote] = useState("");
  const [askNote, setAskNote] = useState(false);
  const [newPw, setNewPw] = useState(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const act = async (action, extra = {}, done = "") => {
    setBusy(true); setMsg(null);
    try {
      await pv.storyAction(s.id, { action, note: s.teacher_note || "", ...(edit || {}), ...extra });
      setEdit(null);
      okMsg(done);
      onDone();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const publish = () => {
    if (!fact) return setMsg(errMsg("공개하려면 내용이 사실인지 확인하고 「사실 확인함」에 체크해 주세요."));
    act("publish", { fact_checked: true, note: "" }, "공개했어요. 중학생 화면에 바로 보여요.");
  };
  const revise = () => {
    if (!note.trim()) return setMsg(errMsg("무엇을 고치면 좋을지 학생에게 남길 말을 적어 주세요."));
    act("revise", { note: note.trim() }, "수정 요청을 보냈어요. 학생이 「내 글」에서 볼 수 있어요.");
  };
  const resetPw = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await pv.storyResetPw(s.id);
      setNewPw(r.password);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true); setMsg(null);
    try {
      await pv.storyDelete(s.id);
      okMsg("글을 지웠어요.");
      onDone();
    } catch (e) { setMsg(errMsg(e.message)); setBusy(false); }
  };

  const [label, cls] = STATUS_BADGE[s.status] || [s.status, "badge"];
  const setE = (k) => (e) => setEdit({ ...edit, [k]: e.target.value });
  const canPublish = s.status !== "pub";

  return (
    <div className="pv-story">
      <div className="who">
        <span className={`badge ${cls}`}>{label}</span>
        <span className="badge">작성자 {s.author_name} · 선생님만 보여요</span>
        {s.fact_checked && <span className="badge badge-done">사실 확인함</span>}
        {s.news_ok && <span className="badge badge-cat">신문 인용 동의</span>}
        {s.report_count > 0 && <span className="badge badge-important">신고 {s.report_count}</span>}
        <span>{whoLabel(s)} · {s.created}</span>
      </div>

      {edit ? (
        <div className="pv-form">
          <span className="pva-small">선생님이 바로 고칠 수 있어요. 학생에게 다시 보내지 않아도 돼요.</span>
          <div className="two">
            <div className="field">
              <label className="label" htmlFor={`pvt-b${s.id}`}>중학교 때</label>
              <input id={`pvt-b${s.id}`} className="input" value={edit.before} onChange={setE("before")} maxLength={200} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`pvt-a${s.id}`}>지금</label>
              <input id={`pvt-a${s.id}`} className="input" value={edit.after} onChange={setE("after")} maxLength={200} />
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor={`pvt-t${s.id}`}>한마디</label>
            <input id={`pvt-t${s.id}`} className="input" value={edit.title} onChange={setE("title")} maxLength={200} />
          </div>
          <div className="field">
            <label className="label" htmlFor={`pvt-x${s.id}`}>이야기</label>
            <textarea id={`pvt-x${s.id}`} className="textarea" style={{ minHeight: 160 }} value={edit.body} onChange={setE("body")} maxLength={5000} />
          </div>
          <div className="pva-row end">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEdit(null)} disabled={busy}>고치기 취소</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => act("save", {}, "고친 내용을 저장했어요.")} disabled={busy}>
              고친 내용만 저장
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="pv-ba">
            <div className="b"><span className="pva-small">중학교 때</span><b>{s.before}</b></div>
            <span className="arrow">→</span>
            <div className="a"><span className="pva-small">지금</span><b>{s.after}</b></div>
          </div>
          <blockquote>&ldquo;{s.title}&rdquo;</blockquote>
          <div className="body">{s.body}</div>
        </>
      )}

      {s.status === "revise" && s.teacher_note && (
        <div className="notice notice-info">보낸 수정 요청: {s.teacher_note}</div>
      )}
      {s.status === "pub" && s.report_count > 0 && (
        <div className="notice notice-error">
          중학생이 신고한 글이에요. 내용을 확인하고 문제가 있으면 숨겨 주세요. 괜찮으면 &lsquo;확인함 · 계속 공개&rsquo;를 누르면 신고 표시가 사라져요.
        </div>
      )}

      {canPublish && (
        <label className="pva-check">
          <input type="checkbox" checked={fact} onChange={(e) => setFact(e.target.checked)} />
          <span>성적·자격증·합격 같은 내용이 사실인지 확인했어요 <b>(사실 확인함 · 공개하려면 꼭 체크)</b></span>
        </label>
      )}

      {askNote && (
        <div className="field">
          <label className="label" htmlFor={`pvt-n${s.id}`}>수정 요청 이유 (학생이 「내 글」에서 봐요)</label>
          <input id={`pvt-n${s.id}`} className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000}
            placeholder="예: 다니는 회사 이름은 빼 주세요" />
        </div>
      )}

      <Msg msg={msg} />

      <div className="pva-row">
        {canPublish && (
          <button type="button" className="btn btn-signal btn-sm" onClick={publish} disabled={busy}>
            {s.status === "hidden" ? "다시 공개" : edit ? "고쳐서 공개" : "공개"}
          </button>
        )}
        {s.status === "pub" && s.report_count > 0 && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => act("publish", { fact_checked: true }, "신고 표시를 지우고 계속 공개해요.")}>확인함 · 계속 공개</button>
        )}
        {(s.status === "pending" || s.status === "revise") && (
          askNote ? (
            <>
              <button type="button" className="btn btn-ghost btn-sm" onClick={revise} disabled={busy}>수정 요청 보내기</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAskNote(false)} disabled={busy}>취소</button>
            </>
          ) : (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAskNote(true)} disabled={busy}>수정 요청</button>
          )
        )}
        {!edit && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => setEdit({ before: s.before, after: s.after, title: s.title, body: s.body })}>글 고치기</button>
        )}
        {s.status !== "hidden" && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => act("hide", {}, "숨겼어요. 중학생 화면에서 보이지 않아요.")}>숨기기</button>
        )}
        <button type="button" className="btn btn-ghost btn-sm" onClick={resetPw} disabled={busy}>글 비밀번호 초기화</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmDel(true)} disabled={busy}>삭제</button>
      </div>

      {newPw && (
        <div className="pva-secret">
          <span>새 글 비밀번호 <b className="pva-mono" style={{ fontSize: 16 }}>{newPw}</b></span>
          <span className="pva-small">{s.author_name} 학생에게 직접 알려 주세요(담임 선생님이나 문자로). 이 번호는 다시 볼 수 없어요.</span>
        </div>
      )}
      {confirmDel && (
        <InlineConfirm busy={busy} onCancel={() => setConfirmDel(false)} onOk={remove}
          text={<><b>이 글을 지울까요?</b> 작성자 이름도 함께 지워지고 되돌릴 수 없어요.</>} />
      )}
    </div>
  );
}

export default function AdminStories({ summary, refresh }) {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = () => pv.stories().then(setData).catch((e) => setMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!data) return <><Msg msg={msg} /><Loading /></>;

  const onDone = () => { load(); refresh(); };
  const setAccount = (account) => setData((d) => ({ ...d, account }));

  return (
    <>
      <div className="notice notice-info">
        재학생·졸업생이 공용 아이디로 쓴 글을 확인하고 공개해요. 공개하려면 <b>사실 확인함</b>에 꼭 체크해야 해요.
        작성자 이름은 선생님에게만 보이고 중학생 화면에는 절대 나오지 않아요.
      </div>

      <AccountBox account={data.account} setAccount={setAccount} pageUrl={summary.page_url} />
      <Msg msg={msg} />

      {data.items.length === 0 && (
        <div className="panel"><p className="pva-muted">아직 올라온 선배 이야기가 없어요. 공용 아이디를 만들어 학생들에게 안내해 주세요.</p></div>
      )}

      {GROUPS.map(([status, title]) => {
        const list = data.items.filter((s) => s.status === status);
        if (status !== "pending" && list.length === 0) return null;
        if (status === "pending" && list.length === 0 && data.items.length === 0) return null;
        return (
          <section key={status} className="pva-stack">
            <h3 className="pva-group-title">{title} <small>{list.length}편</small></h3>
            {list.length === 0 ? (
              <div className="panel"><p className="pva-muted">확인할 글이 없어요.</p></div>
            ) : (
              list.map((s) => <StoryCard key={`${s.id}-${s.status}`} s={s} onDone={onDone} />)
            )}
          </section>
        );
      })}
    </>
  );
}
