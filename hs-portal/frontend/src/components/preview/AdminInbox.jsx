// 문의 답변: 내 담당 문의만(총괄은 전부). 민감 문의는 접어 두고 열 때마다 열람 기록이 남는다.
import { useEffect, useState } from "react";
import { fmtSize, pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { InlineConfirm, Loading, Msg } from "./AdminCommon";

const REQ = "자료 요청";
const REQ_FILE_MAX = 10 * 1024 * 1024;
const FILTERS = [["pending", "답변 대기"], ["answered", "답변 완료"], ["all", "전체"]];

function SentFiles({ files }) {
  if (!files?.length) return null;
  return (
    <div className="pva-files">
      <span className="label">보낸 자료 {files.length}개</span>
      {files.map((f) => (
        <div className="pv-file" key={f.id}>
          <div className="ic">{f.kind === "lib" ? "자료실" : f.kind === "link" ? "링크" : "파일"}</div>
          <div className="grow">
            <b>{f.title}</b>
            <span className="pva-small">
              {f.kind === "lib" && `자료실 자료${f.size ? ` · ${fmtSize(f.size)}` : ""}`}
              {f.kind === "link" && f.url}
              {f.kind === "file" && (f.expired ? "보관 기간(30일)이 지나 지워졌어요"
                : `${fmtSize(f.size)} · ${f.until ? `${f.until}까지 받을 수 있어요` : "30일 동안 받을 수 있어요"}`)}
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}

/** 자료 요청 문의에 보낼 자료: 자료실 고르기 · 파일 올리기 · 링크. */
function ReqSender({ draft, setDraft, library }) {
  const items = library?.items || [];
  const cats = library?.categories || ["입학 안내"];
  const toggleLib = (id) => {
    const on = draft.libIds.includes(id);
    setDraft({ libIds: on ? draft.libIds.filter((x) => x !== id) : [...draft.libIds, id] });
  };
  const pick = (e) => {
    const picked = Array.from(e.target.files || []);
    e.target.value = "";
    const big = picked.find((f) => f.size > REQ_FILE_MAX);
    if (big) errMsg(`「${big.name}」은(는) 10MB가 넘어 올릴 수 없어요.`);
    setDraft({ files: [...draft.files, ...picked.filter((f) => f.size <= REQ_FILE_MAX)] });
  };
  return (
    <div className="pva-req">
      <span className="label" style={{ color: "var(--ink)", fontWeight: 700 }}>자료 보내기 · 아래 셋 중 하나 이상 넣어 주세요</span>

      <div className="field">
        <span className="label">① 자료실에서 고르기</span>
        {items.length === 0 ? (
          <p className="pva-small">자료실에 올린 자료가 아직 없어요.</p>
        ) : (
          <div className="pva-libpick">
            {items.map((l) => (
              <label className="pva-check" key={l.id}>
                <input type="checkbox" checked={draft.libIds.includes(l.id)} onChange={() => toggleLib(l.id)} />
                <span>{l.title} <span className="pva-small" style={{ display: "inline" }}>· {l.category} · {l.type} {fmtSize(l.size)}</span></span>
              </label>
            ))}
          </div>
        )}
      </div>

      <div className="field">
        <span className="label">② 파일 올리기 (한 파일 10MB까지, 여러 개 가능)</span>
        <label className="btn btn-ghost btn-sm" style={{ cursor: "pointer", justifySelf: "start", alignSelf: "flex-start" }}>
          파일 고르기
          <input type="file" multiple onChange={pick} style={{ display: "none" }} />
        </label>
        {draft.files.length > 0 && (
          <div className="pva-files">
            {draft.files.map((f, i) => (
              <div className="pva-file-mini" key={`${f.name}-${i}`}>
                <span className="name">{f.name}</span>
                <span>{fmtSize(f.size)}</span>
                <button type="button" className="btn btn-ghost btn-sm" style={{ padding: "2px 8px", fontSize: 12 }}
                  onClick={() => setDraft({ files: draft.files.filter((_, j) => j !== i) })}>빼기</button>
              </div>
            ))}
          </div>
        )}
        <label className="pva-check">
          <input type="checkbox" checked={draft.addToLibrary} onChange={(e) => setDraft({ addToLibrary: e.target.checked })} />
          <span>올린 파일을 자료실에도 올려 모두 받게 하기</span>
        </label>
        {draft.addToLibrary && (
          <select className="select" value={draft.libraryCategory} aria-label="자료실 분류"
            onChange={(e) => setDraft({ libraryCategory: e.target.value })} style={{ maxWidth: 260 }}>
            {cats.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        )}
      </div>

      <div className="field">
        <span className="label">③ 링크 (드라이브·유튜브 등, 한 줄에 하나씩)</span>
        <textarea className="textarea" style={{ minHeight: 64 }} value={draft.links}
          placeholder="https://" onChange={(e) => setDraft({ links: e.target.value })} />
      </div>

      <p className="pva-small">
        학생 개인정보가 담긴 자료(성적표·명단 등)는 보내지 마세요. 올린 파일은 30일 뒤 저절로 지워져요.
        자료는 문의한 본인만 로그인해서 받고, 이메일에는 파일 대신 받으러 가는 링크만 가요.
      </p>
    </div>
  );
}

const emptyDraft = (q) => ({
  answer: q.answer || "", libIds: [], files: [], links: "", addToLibrary: false, libraryCategory: "입학 안내",
});

export default function AdminInbox({ summary, refresh }) {
  const isAdmin = summary.me.role === "admin";
  const [items, setItems] = useState(null);
  const [library, setLibrary] = useState(null);
  const [filter, setFilter] = useState("pending");
  const [opened, setOpened] = useState({});      // id -> 민감 문의 본문
  const [views, setViews] = useState({});        // id -> 열람 기록(총괄)
  const [drafts, setDrafts] = useState({});
  const [editing, setEditing] = useState({});    // id -> 답변 고치는 중
  const [confirmDel, setConfirmDel] = useState(null);
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = () => pv.inbox().then(setItems).catch((e) => setMsg(errMsg(e.message)));
  const loadLib = () => pv.library().then(setLibrary).catch(() => setLibrary({ items: [], categories: [] }));
  useEffect(() => { load(); loadLib(); }, []);

  if (!items) return <><Msg msg={msg} /><Loading /></>;

  const draftOf = (q) => drafts[q.id] || emptyDraft(q);
  const setDraft = (q) => (patch) => setDrafts((d) => ({ ...d, [q.id]: { ...(d[q.id] || emptyDraft(q)), ...patch } }));
  const replace = (row) => setItems((list) => list.map((x) => (x.id === row.id ? row : x)));

  const counts = {
    pending: items.filter((q) => q.status === "pending").length,
    answered: items.filter((q) => q.status === "answered").length,
    all: items.length,
  };
  const list = items.filter((q) => filter === "all" || q.status === filter);

  const openSensitive = async (q) => {
    setBusy(q.id);
    try {
      const r = await pv.openSensitive(q.id);
      setOpened((o) => ({ ...o, [q.id]: r.text }));
      if (views[q.id]) setViews((v) => ({ ...v, [q.id]: undefined }));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const toggleViews = async (q) => {
    if (views[q.id]) return setViews((v) => ({ ...v, [q.id]: undefined }));
    try {
      const r = await pv.inquiryViews(q.id);
      setViews((v) => ({ ...v, [q.id]: r }));
    } catch (e) { setMsg(errMsg(e.message)); }
  };

  const send = async (q) => {
    const d = draftOf(q);
    if (d.answer.trim().length < 2) return setMsg(errMsg("답변을 적어 주세요."));
    if (q.qtype === REQ && !q.files.length && !d.libIds.length && !d.files.length && !d.links.trim()) {
      return setMsg(errMsg("자료 요청에는 자료실 자료·파일·링크 중 하나 이상을 넣어야 보낼 수 있어요."));
    }
    setBusy(q.id); setMsg(null);
    try {
      const row = await pv.answer(q.id, {
        answer: d.answer.trim(), libIds: d.libIds, links: d.links, files: d.files,
        addToLibrary: d.addToLibrary && d.files.length > 0, libraryCategory: d.libraryCategory,
      });
      replace(row);
      setDrafts((x) => ({ ...x, [q.id]: undefined }));
      setEditing((x) => ({ ...x, [q.id]: false }));
      setMsg(okMsg(q.status === "answered"
        ? "고친 답변을 저장했어요. 문의한 분에게 이메일로 다시 알려요."
        : "답변을 등록했어요. 문의한 분에게 이메일로 알려요."));
      if (d.addToLibrary && d.files.length) loadLib();
      refresh();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const setFaq = async (q, isFaq, pinned) => {
    setBusy(q.id); setMsg(null);
    try {
      const row = await pv.setFaq(q.id, isFaq, pinned);
      replace(row);
      setMsg(okMsg(isFaq ? (pinned ? "자주 묻는 문의 맨 위에 고정했어요." : "자주 묻는 문의로 공개했어요. 이름 없이 질문과 답만 보여요.")
        : "자주 묻는 문의에서 내렸어요."));
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  const remove = async (q) => {
    setBusy(q.id); setMsg(null);
    try {
      await pv.deleteInquiry(q.id);
      setItems((list) => list.filter((x) => x.id !== q.id));
      setConfirmDel(null);
      setMsg(okMsg("문의를 지웠어요."));
      refresh();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(null); }
  };

  return (
    <>
      <div className="notice notice-info">
        {isAdmin ? "총괄 선생님은 모든 문의를 봐요." : `${summary.me.label} 선생님에게 온 문의만 보여요.`}{" "}
        학교 문의는 입학 담당, 학과 문의는 학과 담당 선생님에게 이메일이 가요. 3일 넘게 답이 없으면 담당 선생님에게 이메일을 다시 보내요.
        중학생은 자기 문의만 봐요. 여러 학생에게 도움이 될 답은 &lsquo;자주 묻는 문의로 공개&rsquo;를 누르면 이름 없이 질문과 답만 모두에게 보여요.
      </div>

      <div className="pv-chips" role="group" aria-label="문의 거르기">
        {FILTERS.map(([k, label]) => (
          <button key={k} type="button" className="pv-chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>
            {label} {counts[k]}
          </button>
        ))}
      </div>

      <Msg msg={msg} />

      {list.length === 0 && (
        <div className="panel">
          <p className="pva-muted">
            {filter === "pending" ? "답변을 기다리는 문의가 없어요." : filter === "answered" ? "답변한 문의가 아직 없어요." : "아직 들어온 문의가 없어요."}
          </p>
        </div>
      )}

      {list.map((q) => {
        const d = draftOf(q);
        const answered = q.status === "answered";
        const showForm = !answered || editing[q.id];
        const text = q.sensitive ? opened[q.id] : q.text;
        const isReq = q.qtype === REQ;
        return (
          <div className="panel" key={q.id}>
            <div className="pva-row" style={{ marginBottom: 10 }}>
              <span className="badge badge-cat">{q.place}</span>
              {q.qtype && <span className="badge">{q.qtype}</span>}
              {q.sensitive && <span className="badge badge-important">민감한 문의</span>}
              {answered ? <span className="badge badge-done">답변 완료</span> : <span className="badge badge-important">답변 필요</span>}
              {!answered && q.days >= 3 && <span className="badge badge-important">{q.days}일째 답 없음</span>}
              {q.is_faq && <span className="badge badge-cat">자주 묻는 문의{q.faq_pinned ? " · 맨 위 고정" : ""}</span>}
              <span className="pva-small" style={{ marginLeft: "auto" }}>
                {q.asker}{q.grade ? ` · ${q.grade}` : ""} · {q.date}
              </span>
            </div>

            {q.sensitive && text === undefined ? (
              <div className="pva-fold">
                <span>민감한 내용이 담긴 문의예요. 열어 보면 누가 언제 열었는지 기록돼요.</span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => openSensitive(q)} disabled={busy === q.id}>
                  열어 보기
                </button>
              </div>
            ) : (
              <>
                <p className="pva-qtext">{text}</p>
                {q.sensitive && <p className="pva-small" style={{ marginTop: 6 }}>열어 본 기록이 남았어요(누가·언제). 기록은 총괄 선생님만 봐요.</p>}
              </>
            )}
            {q.sensitive && isAdmin && (
              <div style={{ marginTop: 6 }}>
                <button type="button" className="pv-link" onClick={() => toggleViews(q)}>
                  {views[q.id] ? "열람 기록 닫기" : "열람 기록"}
                </button>
                {views[q.id] && (
                  <p className="pva-small" style={{ marginTop: 4 }}>
                    {views[q.id].length ? views[q.id].map((v) => `${v.who} ${v.at}`).join(" · ") : "아직 열어 본 사람이 없어요."}
                  </p>
                )}
              </div>
            )}

            <div style={{ borderTop: "1px solid var(--line)", marginTop: 12, paddingTop: 12, display: "grid", gap: 10 }}>
              {answered && !editing[q.id] && (
                <>
                  <span className="label">보낸 답변 · {q.answer_date}</span>
                  <div className="pva-answer">{q.answer}</div>
                  <SentFiles files={q.files} />
                </>
              )}
              {showForm && (
                <>
                  {answered && <SentFiles files={q.files} />}
                  <textarea className="textarea" value={d.answer}
                    placeholder={isReq ? "자료와 함께 보낼 말을 적어 주세요." : "답변을 적어 주세요. 등록하면 문의한 분에게 이메일로 알려요."}
                    onChange={(e) => setDraft(q)({ answer: e.target.value })} aria-label="답변" />
                  {isReq && <ReqSender draft={d} setDraft={setDraft(q)} library={library} />}
                  <div className="pva-row end">
                    {answered && (
                      <button type="button" className="btn btn-ghost btn-sm"
                        onClick={() => { setEditing((x) => ({ ...x, [q.id]: false })); setDrafts((x) => ({ ...x, [q.id]: undefined })); }}>
                        취소
                      </button>
                    )}
                    <button type="button" className="btn btn-signal btn-sm" onClick={() => send(q)} disabled={busy === q.id}>
                      {busy === q.id ? "보내는 중…" : answered ? "고친 답변 저장" : isReq ? "자료 보내기" : "답변 등록"}
                    </button>
                  </div>
                </>
              )}

              <div className="pva-row">
                {answered && !editing[q.id] && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing((x) => ({ ...x, [q.id]: true }))}>
                    {isReq ? "자료·답변 고치기" : "답변 고치기"}
                  </button>
                )}
                {q.faq_ok && !q.is_faq && (
                  <>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy === q.id} onClick={() => setFaq(q, true, false)}>
                      자주 묻는 문의로 공개
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy === q.id} onClick={() => setFaq(q, true, true)}>
                      맨 위에 고정해 공개
                    </button>
                  </>
                )}
                {q.is_faq && (
                  <>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy === q.id} onClick={() => setFaq(q, true, !q.faq_pinned)}>
                      {q.faq_pinned ? "맨 위 고정 풀기" : "맨 위에 고정"}
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy === q.id} onClick={() => setFaq(q, false)}>
                      자주 묻는 문의에서 내리기
                    </button>
                  </>
                )}
                <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: "auto" }} onClick={() => setConfirmDel(q.id)}>
                  장난 글 삭제
                </button>
              </div>
              {!q.faq_ok && !q.is_faq && (
                <p className="pva-small">
                  {!answered ? "답변을 마치면 자주 묻는 문의로 공개할 수 있어요."
                    : q.sensitive ? "민감한 문의는 자주 묻는 문의로 공개할 수 없어요."
                      : isReq ? "자료 요청은 자주 묻는 문의로 공개할 수 없어요." : "이 문의는 공개할 수 없어요."}
                </p>
              )}
              {confirmDel === q.id && (
                <InlineConfirm busy={busy === q.id} onCancel={() => setConfirmDel(null)} onOk={() => remove(q)}
                  text={<><b>이 문의를 지울까요?</b> 보낸 파일과 열람 기록도 함께 지워지고 되돌릴 수 없어요.</>} />
              )}
            </div>
          </div>
        );
      })}
    </>
  );
}
