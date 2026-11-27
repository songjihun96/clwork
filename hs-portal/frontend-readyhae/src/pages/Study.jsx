// 입학전 공부하기: 학과별 탭 — 영어단어, 기초수학, 전공용어, 자격증, 전공관련직업
import { useMemo, useRef, useState } from "react";
import { api, LINKS } from "../api";
import { useAuth } from "../App";
import { hasMath, MATH_TOTAL, mathSet, sameAnswer } from "../math";
import { Bar, Chip, Empty, Icon, Loading, PageHead, Seg, Tabs, useLoad, useToast } from "../ui";
import { NeedLicense } from "./Connect";

const PER = 100;
// 탭별 기능 키(최종관리자 '이용권·기능 설정'에서 무료/이용권 회원마다 켜고 끈다)
const TAB_FEATURE = { words: "study_words", math: "study_math", terms: "study_terms", certs: "study_certs", jobs: "study_certs" };
const lockMark = (c, tab, label) => ((c.locked || []).includes(TAB_FEATURE[tab]) ? <><Icon name="lock" size={14} className="tab-lock" />{TAB_NAME[tab]}<span className="sr-only"> (잠김)</span></> : label);
const TAB_NAME = { words: "영어단어", math: "기초수학", terms: "전공용어", certs: "자격증", jobs: "전공관련직업" };

function WordTable({ items, from, words, hide }) {
  const [shown, setShown] = useState({});
  return (
    <div className={"table-wrap" + (words && hide ? " hide-mean" : "")}>
      <table>
        <thead><tr><th className="num">번호</th><th>{words ? "영어" : "용어"}</th><th>{words ? "뜻" : "쉬운 설명"}</th></tr></thead>
        <tbody>
          {items.map((w, i) => (
            <tr key={i}>
              <td className="num">{from + i}</td>
              <td className="en" style={words ? undefined : { whiteSpace: "nowrap" }}>{w[0]}</td>
              <td>{words
                ? <span className={"mean" + (shown[i] ? " show" : "")} onClick={() => setShown({ ...shown, [i]: !shown[i] })}>{w[1]}</span>
                : w[1]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// 단계 구분 없이 이어 붙여 100개씩 넘겨 본다(2026-11-13 사용자 요청)
function WordLevels({ levels, kind }) {
  const words = kind === "words";
  const label = words ? "영어단어" : "전공용어";
  const all = useMemo(() => (levels || []).flat(), [levels]);
  const pages = Math.ceil(all.length / PER);
  const [pg, setPg] = useState(0);
  const [hide, setHide] = useState(false);
  const top = useRef(null);
  const go = (n) => { setPg(n); top.current?.scrollIntoView({ block: "start", behavior: "smooth" }); };
  if (!all.length) return <Empty>{label}는 준비 중이에요.</Empty>;
  const from = pg * PER;
  return (
    <div ref={top} style={{ scrollMarginTop: 80 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
        <span className="small muted">{label} 모두 {all.length}개 · {PER}개씩 {pages}쪽</span>
        {words ? <label className="row small" htmlFor="hideMean"><input type="checkbox" id="hideMean" checked={hide} onChange={(e) => setHide(e.target.checked)} style={{ width: "auto" }} /> 뜻 가리고 외우기</label> : null}
      </div>
      {pages > 1 ? (
        <div className="pager" role="group" aria-label={`${label} 범위`}>
          {Array.from({ length: pages }, (_, i) => (
            <button key={i} type="button" aria-pressed={i === pg} onClick={() => setPg(i)}>{i * PER + 1}~{Math.min((i + 1) * PER, all.length)}</button>
          ))}
        </div>
      ) : null}
      <WordTable key={pg} items={all.slice(from, from + PER)} from={from + 1} words={words} hide={hide} />
      {pages > 1 ? (
        <div className="row" style={{ marginTop: 14, justifyContent: "space-between" }}>
          <button className="btn" type="button" disabled={pg === 0} onClick={() => go(pg - 1)}>← 앞 {PER}개</button>
          <span className="small muted">{pg + 1} / {pages}쪽</span>
          <button className="btn" type="button" disabled={pg >= pages - 1} onClick={() => go(pg + 1)}>다음 {PER}개 →</button>
        </div>
      ) : null}
    </div>
  );
}

function MathQ({ q, label, k, done, msg, onSubmit, onReveal, explain, onExplain }) {
  const [v, setV] = useState("");
  const exBox = q[3] ? <div className="explain"><b>풀이</b><br />{q[3]}</div> : null;
  if (done) {
    return (
      <form className="mathq" onSubmit={(e) => e.preventDefault()}>
        <span className="q-n">{label}</span>
        <div>
          <div>{q[0]}</div>
          <div className="ans"><span className="result ok">정답 {q[1]}{q[2] ? " " + q[2] : ""} <Icon name="check" size={15} /></span>
            {q[3] ? <button className="btn sm ghost" type="button" onClick={onExplain}>{explain ? "풀이 닫기" : "풀이 보기"}</button> : null}</div>
          {explain ? exBox : null}
        </div>
      </form>
    );
  }
  return (
    <form className="mathq" onSubmit={(e) => { e.preventDefault(); onSubmit(v); }}>
      <span className="q-n">{label}</span>
      <div>
        <div>{q[0]}</div>
        <div className="ans">
          <input type="text" inputMode="decimal" aria-label={`${label} 답`} autoComplete="off" value={v} onChange={(e) => setV(e.target.value)} data-k={k} />
          <span className="small muted">{q[2]}</span>
          <button className="btn sm" type="submit">채점</button>
          {msg ? <span className={"result " + (msg.ok ? "ok" : "no")}>{msg.text}</span> : null}
          {msg && !msg.ok && !msg.reveal ? <button className="btn sm ghost" type="button" onClick={onReveal}>정답·풀이 보기</button> : null}
        </div>
        {msg && msg.reveal ? <div className="explain"><b>정답</b> {q[1]}{q[2] ? " " + q[2] : ""}{q[3] ? <><br /><b>풀이</b><br />{q[3]}</> : null}</div> : null}
      </div>
    </form>
  );
}

function MathTab({ ckey, progress, onProgress }) {
  const toast = useToast();
  const [mode, setMode] = useState("solve");
  const [page, setPage] = useState(0);
  const [msgs, setMsgs] = useState({});
  const [explain, setExplain] = useState({});
  const set = progress.set;
  const qs = useMemo(() => mathSet(ckey, set), [ckey, set]);
  const wrong = progress.wrong;
  const solved = new Set(progress.solved);
  const pendingHere = new Set(wrong.filter((k) => k.startsWith(set + "-")).map((k) => Number(k.split("-")[1])));
  const solvedN = [...solved].filter((i) => !pendingHere.has(i)).length;

  async function send(body) {
    try { onProgress(await api.post(`/study/${ckey}/math`, body)); } catch (e) { toast(e.message); }
  }
  async function grade(k, q, v, review) {
    if (!String(v).trim()) { setMsgs({ ...msgs, [k]: { ok: false, text: "답을 입력해 주세요", reveal: false } }); return; }
    const ok = sameAnswer(v, q[1]);
    const [s, i] = k.split("-").map(Number);
    setMsgs({ ...msgs, [k]: ok ? { ok: true, text: review ? "정답이에요. 복습 목록에서 뺐어요." : "정답이에요" } : { ok: false, text: "틀렸어요. 복습하기에 담아 둘게요." } });
    if (review) await send({ action: "review", key: k, correct: ok });
    else {
      await send({ action: "answer", set: s, index: i, correct: ok });
      if (ok && wrong.includes(k)) await send({ action: "review", key: k, correct: true });
    }
    setTimeout(() => {
      const next = document.querySelector('.mathq input[type="text"]');
      if (next) next.focus({ preventScroll: true });
    }, 50);
  }

  if (!hasMath(ckey)) return <Empty>이 계열의 기초수학 문제는 준비 중이에요.</Empty>;
  const pages = Math.ceil(qs.length / 10);
  const pg = Math.min(page, pages - 1);
  const isDone = (i) => solved.has(i) && !pendingHere.has(i);

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
        <Seg label="풀기 방식" value={mode} onChange={setMode} items={[["solve", "문제 풀기"], ["review", `복습하기 (${wrong.length})`]]} />
        <span className="small muted">세트 {set} · {MATH_TOTAL}문제 중 <b>{solvedN}</b>문제 맞힘</span>
      </div>
      <Bar p={Math.round(solvedN / MATH_TOTAL * 100)} />
      {mode === "review" ? (
        wrong.length ? (
          <>
            <p className="preview-note" style={{ margin: "14px 0 4px" }}>틀렸던 문제를 다시 풀어 보세요. 맞히면 복습 목록에서 빠집니다.</p>
            <div className="list">
              {[...wrong].sort().map((k) => {
                const [s, i] = k.split("-").map(Number);
                const q = mathSet(ckey, s)[i];
                return <MathQ key={k} q={q} k={k} label={`세트${s}·${i + 1}번`} done={false} msg={msgs[k]}
                  onSubmit={(v) => grade(k, q, v, true)} onReveal={() => setMsgs({ ...msgs, [k]: { ...msgs[k], reveal: true } })} />;
              })}
            </div>
          </>
        ) : <Empty>복습할 문제가 없어요. 문제를 풀다가 틀리면 여기에 모여요.</Empty>
      ) : solvedN >= MATH_TOTAL ? (
        <div className="done-box" style={{ marginTop: 14 }}>
          <h3>세트 {set} {MATH_TOTAL}문제를 모두 맞혔어요!</h3>
          <p className="small" style={{ margin: 0 }}>새로운 {MATH_TOTAL}문제로 실력을 더 다져 보세요.{wrong.length ? ` 틀렸던 문제 ${wrong.length}개는 복습하기에 남아 있어요.` : ""}</p>
          <button className="btn primary" type="button" onClick={() => { setPage(0); setMsgs({}); send({ action: "next-set" }); }}>다음 {MATH_TOTAL}문제 풀기 (세트 {set + 1})</button>
        </div>
      ) : (
        <>
          <div className="pager" role="group" aria-label="문제 범위">
            {Array.from({ length: pages }, (_, pi) => {
              let full = true;
              for (let qi = pi * 10; qi < (pi + 1) * 10; qi++) if (!isDone(qi)) { full = false; break; }
              return <button key={pi} type="button" aria-pressed={pi === pg} onClick={() => setPage(pi)}>{pi * 10 + 1}~{(pi + 1) * 10}{full ? <> <Icon name="check" size={13} label="다 풂" /></> : null}</button>;
            })}
          </div>
          <div className="list">
            {qs.slice(pg * 10, pg * 10 + 10).map((q, j) => {
              const i = pg * 10 + j, k = `${set}-${i}`;
              return <MathQ key={k} q={q} k={k} label={`${i + 1}번`} done={isDone(i)} msg={msgs[k]} explain={explain[k]}
                onExplain={() => setExplain({ ...explain, [k]: !explain[k] })}
                onSubmit={(v) => grade(k, q, v, false)} onReveal={() => setMsgs({ ...msgs, [k]: { ...msgs[k], reveal: true } })} />;
            })}
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            {pg > 0 ? <button className="btn sm" type="button" onClick={() => setPage(pg - 1)}>◀ 이전 10문제</button> : null}
            {pg < pages - 1 ? <button className="btn sm" type="button" onClick={() => setPage(pg + 1)}>다음 10문제 ▶</button> : null}
          </div>
        </>
      )}
    </>
  );
}

function Certs({ c }) {
  return (
    <>
      <p className="preview-note" style={{ margin: "0 0 14px" }}>고등학교에서 기능사를 따고, 취업한 뒤 경력을 쌓아 산업기사와 기사로 올라가는 순서입니다.</p>
      <div className="ladder">
        {c.cert_levels.map((lv, i) => (
          <article className={"rung" + (i === 0 ? " now" : "")} key={lv.key}>
            <div className="rung-head"><div><div className="step-no">{i + 1}단계</div><div className="lv">{lv.name}</div></div><Chip tone={i === 0 ? "yellow" : ""}>{lv.when}</Chip></div>
            <div className="small"><b>응시 자격</b> {lv.req}</div>
            <div className="filelist">{(c.certs[lv.key] || []).map((x) => <span className="file" key={x}>{x}</span>)}</div>
          </article>
        ))}
      </div>
      <p className="small muted" style={{ margin: "14px 0 0" }}>응시 자격은 요약입니다. 시험 일정과 정확한 기준은 <a href={LINKS.qnet} target="_blank" rel="noopener noreferrer">Q-Net(한국산업인력공단)</a>에서 확인하세요.</p>
    </>
  );
}

function Jobs({ c }) {
  const cats = c.job_cats.filter((x) => c.jobs[x.key]);
  if (!cats.length) return <Empty>이 학과의 전공관련직업 정보는 준비 중이에요.</Empty>;
  return (
    <>
      <p className="preview-note" style={{ margin: "0 0 14px" }}>직업계고(특성화고·마이스터고)를 졸업하고 바로 갈 수 있는 길을 {cats.length}개 분야로 정리했어요. 회사마다, 해마다 채용 조건이 달라요.</p>
      <div className="jobs">
        {cats.map((cat) => {
          const j = c.jobs[cat.key];
          return (
            <article className="rung job" key={cat.key}>
              <div className="rung-head"><div className="lv">{cat.name}</div></div>
              <div className="filelist">{j.jobs.map((x) => <span className="file" key={x}>{x}</span>)}</div>
              <div className="small"><b>이런 곳</b> {j.where}</div>
              <div className="small"><b>준비할 것</b> {j.prep}</div>
            </article>
          );
        })}
      </div>
      <p className="small muted" style={{ margin: "14px 0 0" }}>최신 고졸 채용 공고는 <a href={LINKS.hifive} target="_blank" rel="noopener noreferrer">하이파이브(고졸 채용 정보)</a>와 각 회사 채용 페이지, 학교 취업지원실에서 확인하세요.</p>
    </>
  );
}

export default function Study() {
  const { user } = useAuth();
  const [major, setMajor] = useState(null);
  const [ckeyPick, setCkeyPick] = useState(null);
  const [tab, setTab] = useState("words");
  const st = useLoad(() => api.get("/study", { major_id: major, content_key: ckeyPick }), [major, ckeyPick]);
  return (
    <>
      <PageHead title="입학전 공부하기" lead="합격한 학과를 눌러 입학 전에 알아 두면 좋은 영어단어, 기초수학, 전공용어를 공부하고 관련 자격증과 직업을 확인하세요." />
      <Loading state={st}>{(d) => {
        const c = d.content;
        const name = d.majors.find((m) => m.id === d.major_id)?.name || (c ? `${c.name} 계열` : "");
        const count = (lv) => lv.reduce((a, x) => a + x.length, 0);
        return (
          <>
            {d.sets.length ? (
              <>
                <p className="small muted" style={{ margin: 0 }}>학교 코드를 등록하기 전이라 계열을 직접 골라 공부해요. 등록하면 내 학과에 맞는 콘텐츠가 바로 열려요.</p>
                <div className="majors">
                  {d.sets.map((x) => (
                    <button key={x.key} className="major" type="button" aria-pressed={x.key === d.content_key} onClick={() => setCkeyPick(x.key)}>
                      <b>{x.name} 계열</b><span className="small muted">영어단어·기초수학·전공용어·자격증·직업</span>
                    </button>
                  ))}
                </div>
              </>
            ) : null}
            <div className="majors">
              {d.majors.map((m) => (
                <button key={m.id} className="major" type="button" aria-pressed={m.id === d.major_id} onClick={() => setMajor(m.id)}>
                  <b>{m.name}</b>
                  <span className="small muted">{m.content_key ? "학습 콘텐츠 있음" : "준비 중"}</span>
                  {m.id === user.major?.id ? <Chip tone="yellow">내 학과</Chip> : null}
                </button>
              ))}
            </div>
            {!c ? (
              <section className="panel"><h2>{name}</h2><Empty>이 학과의 영어단어, 기초수학, 전공용어, 자격증 콘텐츠는 준비 중이에요. 준비되면 여기에서 바로 공부할 수 있어요.</Empty></section>
            ) : (
              <section className="panel">
                <div className="panel-head"><h2>{name}</h2><span className="small muted">
                  {c.key ? `${c.name} 계열 콘텐츠` : "자격증·직업"}{c.school_edited ? " · 자격증·직업은 우리 학교 선생님이 정리했어요" : ""}</span></div>
                {/* 계열을 아직 안 정한 학과는 학교가 적은 자격증·직업만 있다(2026-11-22) */}
                <Tabs value={c.key || tab === "jobs" ? tab : "certs"} onChange={setTab} items={[
                  ...(c.key ? [["words", lockMark(c, "words", `영어단어 ${count(c.words)}`)], ["math", lockMark(c, "math", `기초수학 ${MATH_TOTAL}`)],
                    ["terms", lockMark(c, "terms", `전공용어 ${count(c.terms)}`)]] : []),
                  ["certs", lockMark(c, "certs", `자격증 ${Object.values(c.certs).reduce((a, x) => a + x.length, 0)}`)], ["jobs", lockMark(c, "jobs", "전공관련직업")],
                ]} />
                {!c.key && tab !== "jobs" ? ((c.locked || []).includes("study_certs") ? <NeedLicense what="자격증" /> : <Certs c={c} />)
                  : (c.locked || []).includes(TAB_FEATURE[tab]) ? <NeedLicense what={TAB_NAME[tab]} />
                  : tab === "words" ? <WordLevels key={c.key + "w"} levels={c.words} kind="words" />
                  : tab === "terms" ? <WordLevels key={c.key + "t"} levels={c.terms} kind="terms" />
                    : tab === "math" ? <MathTab key={c.key} ckey={c.key} progress={d.progress} onProgress={(p) => st.setData({ ...d, progress: p })} />
                      : tab === "certs" ? <Certs c={c} /> : <Jobs c={c} />}
              </section>
            )}
          </>
        );
      }}</Loading>
    </>
  );
}
