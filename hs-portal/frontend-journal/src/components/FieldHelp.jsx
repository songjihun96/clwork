import { useState } from "react";
import { api } from "../api";
import { openHelp } from "./HelpAssistant";

/** 일지 칸 하나의 작성 안내 + 작성 중 AI 도움(2026-10-24, 학생 리뷰 반영).
 *
 *  · 칸 이름 옆에 '필수'/'선택' 을 붙인다. 근거는 서버 저장 규칙(제목만 필수 — help_kb.REQUIRED_JOURNAL_FIELDS).
 *  · [작성 도움]을 눌러야 안내가 펼쳐진다 — 화면을 복잡하게 만들지 않는다.
 *  · AI 는 학생이 단추를 눌렀을 때만, 그 칸의 글 하나만 보낸다(자동으로 보내지 않는다).
 *  · 다듬은 예시는 입력란을 바로 바꾸지 않는다. 원문과 나란히 보여 주고 [이 예시로 바꾸기]를 눌러야 바뀌며,
 *    바꾼 뒤에도 [되돌리기]로 원문을 살릴 수 있다. 저장은 기존 [저장] 단추 그대로다. */
export function RequiredTag({ required }) {
  return required
    ? <span className="fg-tag fg-req">필수</span>
    : <span className="fg-tag fg-opt" title="비워도 저장됩니다">선택</span>;
}

export default function FieldHelp({ guide, kind, value, onSet, aiReady, allowAi = true }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [undo, setUndo] = useState(null);
  if (!guide) return null;
  const text = (value || "").trim();

  const run = async (mode) => {
    setBusy(mode); setError(""); setResult(null);
    try {
      setResult(await api.helpAssist({ kind, field_key: guide.key, mode, text }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };
  const apply = () => {
    setUndo(value);
    onSet(result.suggestion);
    setResult(null);
  };
  const id = `fg-${kind}-${guide.key}`;

  return (
    <div className="fg">
      <button type="button" className="fg-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        {open ? "작성 도움 접기 ▴" : "작성 도움 ▾"}
      </button>
      {open && (
        <div id={id} className="fg-panel">
          <p className="fg-line"><b>무엇을 쓰나요?</b> {guide.meaning} {guide.write}</p>
          <p className="fg-line"><b>{guide.required ? "꼭 써야 해요" : "비워도 되나요?"}</b> {guide.when_empty}</p>
          <div className="fg-examples">
            <div><span className="fg-ex-label">짧은 예시</span><p>{guide.short}</p></div>
            <div><span className="fg-ex-label">구체적인 예시</span><p>{guide.detailed}</p></div>
          </div>
          <p className="fg-line"><b>적당한 분량</b> {guide.level}{guide.caution ? <> · <b>주의</b> {guide.caution}</> : null}</p>
          <p className="fg-small">예시는 쓰는 방법을 보여 주는 것일 뿐이에요. 그대로 옮기지 말고 내 경험으로 써 주세요.</p>
          {allowAi && (
            <div className="fg-actions">
              <button type="button" className="btn btn-sm" disabled={!aiReady || !text || !!busy} onClick={() => run("check")}>
                {busy === "check" ? "살펴보는 중…" : "내가 쓴 내용 점검하기"}
              </button>
              <button type="button" className="btn btn-sm" disabled={!aiReady || !text || !!busy} onClick={() => run("rewrite")}>
                {busy === "rewrite" ? "다듬는 중…" : "더 구체적으로 다듬기(예시 보기)"}
              </button>
              <button type="button" className="btn btn-sm btn-ghost"
                onClick={() => openHelp({ context: { kind, field_key: guide.key, label: guide.label } })}>
                AI 도우미에게 묻기
              </button>
              {!aiReady && <span className="fg-small">AI 점검은 지금 쓸 수 없어요. 위 안내는 그대로 볼 수 있어요.</span>}
              {aiReady && !text && <span className="fg-small">내용을 조금 적으면 점검받을 수 있어요.</span>}
            </div>
          )}
        </div>
      )}
      {error && <div className="notice notice-error" style={{ fontSize: 13, marginTop: 8 }}>{error}</div>}
      {undo !== null && !result && (
        <div className="notice notice-ok fg-undo" style={{ fontSize: 13, marginTop: 8 }}>
          예시로 바꿨어요. 저장해야 반영돼요.
          <button type="button" className="btn btn-sm" onClick={() => { onSet(undo); setUndo(null); }}>되돌리기</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setUndo(null)}>확인</button>
        </div>
      )}
      {result && (
        <div className="fg-result" role="region" aria-label="AI 작성 도움 결과">
          {result.mode === "check" ? (
            <>
              {result.summary && <p className="fg-line"><b>핵심</b> {result.summary}</p>}
              <List title="잘 쓴 점" items={result.good} />
              <List title="더 분명하게 하려면" items={result.improve} />
              <List title="빠져 보이는 내용" items={result.missing} />
              <List title="스스로 답해 보세요" items={result.questions} />
            </>
          ) : (
            <>
              {result.core && <p className="fg-line"><b>원래 글의 핵심</b> {result.core}</p>}
              <List title="고친 점" items={result.improve} />
              <div className="fg-compare">
                <div><span className="fg-ex-label">내가 쓴 글(원문)</span><p>{result.original}</p></div>
                <div><span className="fg-ex-label">다듬은 예시</span><p>{result.suggestion}</p></div>
              </div>
              {(result.warnings || []).map((w) => <div key={w} className="notice" style={{ fontSize: 13 }}>{w}</div>)}
              <List title="더 구체적으로 쓰려면 확인해 보세요" items={result.questions} />
            </>
          )}
          <p className="fg-small">AI 도움은 참고용이에요. 내가 하지 않은 일이 들어가 있다면 쓰지 마세요.</p>
          <div className="fg-actions">
            {result.mode === "rewrite" && (
              <button type="button" className="btn btn-sm btn-primary" onClick={apply}>이 예시로 바꾸기</button>
            )}
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setResult(null)}>
              {result.mode === "rewrite" ? "취소(원문 유지)" : "닫기"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function List({ title, items }) {
  if (!items || !items.length) return null;
  return (
    <div className="fg-list">
      <b>{title}</b>
      <ul>{items.map((x) => <li key={x}>{x}</li>)}</ul>
    </div>
  );
}
