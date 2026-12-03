// 입학전 공부하기: 학과별 탭 — (학교추천 준비학습), 영어단어, 기초수학, 전공용어, 자격증, 전공관련직업
import { useMemo, useRef, useState } from "react";
import { api, LINKS } from "../api";
import { useAuth } from "../App";
import { hasMath, MATH_TOTAL, mathSet, sameAnswer } from "../math";
import { Bar, Chip, Empty, Icon, Loading, PageHead, Seg, Tabs, useLoad, useToast } from "../ui";
import { HELP } from "../guide/content";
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

// 학교추천 준비학습: 학교가 신입생 안내 책자에 실은 준비 학습(2026-12-03, 지금은 경북공고만).
// 서버가 그 학교 학생에게만 school_prep 을 보내고, 다른 학교는 이 탭이 없다.
const PREP_TABS = [["reading", "독서"], ["korean", "국어"], ["english", "영어"], ["math", "수학"]];
const MARK = "①②③④";

function PrepReading({ r }) {
  const cats = [...new Set(r.books.map((b) => b[1]))];
  const [cat, setCat] = useState("");
  const list = cat ? r.books.filter((b) => b[1] === cat) : r.books;
  return (
    <div className="list" style={{ gap: 18 }}>
      <div className="explain" style={{ marginTop: 0 }}><b>과제</b> {r.task}</div>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>독서의 중요성</h3>
        {r.why.map((p, i) => <p key={i} style={{ margin: "0 0 8px", lineHeight: 1.7 }}>{p}</p>)}
      </section>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>독서의 방법(SQ3R)</h3>
        <ol style={{ margin: 0, paddingLeft: 22, lineHeight: 1.7 }}>
          {r.sq3r.map(([t, d]) => <li key={t}><b>{t}</b> — {d}</li>)}
        </ol>
      </section>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>독서 내용 정리법</h3>
        <p style={{ margin: "0 0 6px", lineHeight: 1.7 }}>{r.notes_intro}</p>
        <ul style={{ margin: 0, paddingLeft: 22, lineHeight: 1.7 }}>{r.notes.map((x) => <li key={x}>{x}</li>)}</ul>
      </section>
      <section>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
          <h3 style={{ margin: 0 }}>권장 도서 목록 {r.books.length}</h3>
          <span className="small muted">{list.length}권</span>
        </div>
        <div className="pager" role="group" aria-label="도서 분야">
          <button type="button" aria-pressed={!cat} onClick={() => setCat("")}>전체</button>
          {cats.map((x) => <button key={x} type="button" aria-pressed={cat === x} onClick={() => setCat(x)}>{x}</button>)}
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th className="num">번호</th><th>분야</th><th>책 이름</th><th>글쓴이</th><th>펴낸 곳</th></tr></thead>
            <tbody>{list.map((b) => (
              <tr key={b[0]}><td className="num">{b[0]}</td><td style={{ whiteSpace: "nowrap" }}>{b[1]}</td><td><b>{b[2]}</b></td><td>{b[3]}</td><td>{b[4]}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>나의 책읽기 계획</h3>
        <p style={{ margin: 0, lineHeight: 1.7 }}>{r.plan}</p>
      </section>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>독후감 쓰기</h3>
        <p style={{ margin: "0 0 6px", lineHeight: 1.7 }}><b>작성 요령</b> {r.report_tip}</p>
        <ul style={{ margin: 0, paddingLeft: 22, lineHeight: 1.7 }}>{r.report_items.map((x) => <li key={x}>{x}</li>)}</ul>
      </section>
    </div>
  );
}

function PrepKorean({ k }) {
  return (
    <div className="list" style={{ gap: 14 }}>
      <div className="explain" style={{ marginTop: 0 }}><b>신입생 과제물(국어)</b><br />{k.form}</div>
      <section>
        <h3 style={{ margin: "0 0 8px" }}>제목: {k.title}</h3>
        <ol style={{ margin: 0, paddingLeft: 22, lineHeight: 1.8 }}>{k.rules.map((x) => <li key={x}>{x}</li>)}</ol>
      </section>
      <p className="small muted" style={{ margin: 0 }}>종이에 써서 입학 후 국어 선생님께 내요. 미리 개요를 잡아 두면 쓰기 쉬워요.</p>
    </div>
  );
}

function PrepEnglish({ e }) {
  const [part, setPart] = useState(0);
  const [hide, setHide] = useState(false);
  const p = e.parts[part];
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 6, gap: 10 }}>
        <Seg label="영어 문장 범위" value={part} onChange={setPart} items={e.parts.map((x, i) => [i, x.name])} />
        <label className="row small" htmlFor="prepHide"><input type="checkbox" id="prepHide" checked={hide} onChange={(ev) => setHide(ev.target.checked)} style={{ width: "auto" }} /> 뜻 가리고 외우기</label>
      </div>
      <p className="small muted" style={{ margin: "6px 0 10px" }}>{e.title} · {e.note}</p>
      {p.groups.map((g) => (
        <section key={part + g.name} style={{ marginBottom: 14 }}>
          <h3 style={{ margin: "0 0 6px" }}>{g.name}</h3>
          <WordTable items={g.items.map((x) => [x[1], x[2]])} from={g.items[0][0]} words hide={hide} />
        </section>
      ))}
    </>
  );
}

function PrepMath({ m }) {
  const [pick, setPick] = useState({});
  const [open, setOpen] = useState({});
  const done = Object.keys(pick).length;
  const right = m.items.filter((q, i) => pick[i] === q.a).length;
  const box = (lines) => (lines ? <div className="explain" style={{ marginTop: 8 }}>{lines.join("\n")}</div> : null);
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
        <span className="small muted">{m.title} · 푼 문제 {done}개 · 맞힌 문제 {right}개</span>
        {done ? <button className="btn sm ghost" type="button" onClick={() => { setPick({}); setOpen({}); }}>처음부터 다시 풀기</button> : null}
      </div>
      <p className="small muted" style={{ margin: "0 0 12px" }}>{m.note}</p>
      <div className="list">
        {m.items.map((q, i) => {
          const sel = pick[i];
          const answered = sel !== undefined;
          return (
            <div className="mathq" key={i}>
              <span className="q-n">{i + 1}번</span>
              <div>
                <div style={{ whiteSpace: "pre-line", lineHeight: 1.7 }}>{q.q}</div>
                {box(q.box)}
                {q.t ? (
                  <div className="table-wrap" style={{ marginTop: 8 }}>
                    {q.t.caption ? <div className="small muted" style={{ marginBottom: 4 }}>{q.t.caption}</div> : null}
                    <table>
                      <thead><tr>{q.t.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                      <tbody>{q.t.rows.map((r) => <tr key={r[0]}>{r.map((x, j) => <td key={j}>{x}</td>)}</tr>)}</tbody>
                    </table>
                  </div>
                ) : null}
                {box(q.box2)}
                <div className="ans" role="group" aria-label={`${i + 1}번 보기`}>
                  {q.c.map((x, j) => (
                    <button key={j} type="button" className="btn sm" aria-pressed={sel === j} aria-disabled={answered}
                      style={!answered ? undefined : j === q.a ? { borderColor: "var(--good)", color: "var(--good)", fontWeight: 700 }
                        : j === sel ? { borderColor: "var(--bad)", color: "var(--bad)" } : { opacity: 0.45 }}
                      onClick={answered ? undefined : () => setPick({ ...pick, [i]: j })}>{MARK[j]} {x}</button>
                  ))}
                </div>
                {answered ? (
                  <div className="ans">
                    <span className={"result " + (sel === q.a ? "ok" : "no")}>{sel === q.a ? "정답이에요" : `틀렸어요. 정답은 ${MARK[q.a]} ${q.c[q.a]}`}</span>
                    <button className="btn sm ghost" type="button" onClick={() => setOpen({ ...open, [i]: !open[i] })}>{open[i] ? "풀이 닫기" : "풀이 보기"}</button>
                  </div>
                ) : null}
                {answered && open[i] ? <div className="explain"><b>풀이</b><br />{q.e}</div> : null}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}

function SchoolPrep({ p }) {
  const [sub, setSub] = useState("reading");
  return (
    <>
      <p className="preview-note" style={{ margin: "0 0 12px" }}>{p.school}에서 신입생에게 추천한 입학 전 준비 학습이에요. ({p.source})</p>
      <Seg label="준비 학습 과목" value={sub} onChange={setSub} items={PREP_TABS} />
      <div style={{ marginTop: 14 }}>
        {sub === "reading" ? <PrepReading r={p.reading} />
          : sub === "korean" ? <PrepKorean k={p.korean} />
            : sub === "english" ? <PrepEnglish e={p.english} /> : <PrepMath m={p.math} />}
      </div>
    </>
  );
}

export default function Study() {
  const { user } = useAuth();
  const [major, setMajor] = useState(null);
  const [ckeyPick, setCkeyPick] = useState(null);
  const [tabPick, setTab] = useState(null);
  const st = useLoad(() => api.get("/study", { major_id: major, content_key: ckeyPick }), [major, ckeyPick]);
  return (
    <>
      <PageHead title="입학전 공부하기" lead="합격한 학과를 눌러 입학 전에 알아 두면 좋은 영어단어, 기초수학, 전공용어를 공부하고 관련 자격증과 직업을 확인하세요." help={HELP.study} />
      <Loading state={st}>{(d) => {
        const c = d.content;
        const prep = d.school_prep;
        // 학교추천 준비학습이 있으면 맨 왼쪽에 두고 처음에 연다(2026-12-03 강승구 "왼쪽으로")
        const tab = tabPick || (prep ? "prep" : "words");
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
              <>
                <section className="panel"><h2>{name}</h2><Empty>이 학과의 영어단어, 기초수학, 전공용어, 자격증 콘텐츠는 준비 중이에요. 준비되면 여기에서 바로 공부할 수 있어요.</Empty></section>
                {prep ? <section className="panel"><div className="panel-head"><h2>{prep.title}</h2></div><SchoolPrep p={prep} /></section> : null}
              </>
            ) : (
              <section className="panel">
                <div className="panel-head"><h2>{name}</h2><span className="small muted">
                  {c.key ? `${c.name} 계열 콘텐츠` : "자격증·직업"}{c.school_edited ? " · 자격증·직업은 우리 학교 선생님이 정리했어요" : ""}</span></div>
                {/* 계열을 아직 안 정한 학과는 학교가 적은 자격증·직업만 있다(2026-11-22) */}
                <Tabs value={c.key || tab === "jobs" || tab === "prep" ? tab : "certs"} onChange={setTab} items={[
                  ...(prep ? [["prep", prep.title]] : []),
                  ...(c.key ? [["words", lockMark(c, "words", `영어단어 ${count(c.words)}`)]] : []),
                  ...(c.key ? [["math", lockMark(c, "math", `기초수학 ${MATH_TOTAL}`)],
                    ["terms", lockMark(c, "terms", `전공용어 ${count(c.terms)}`)]] : []),
                  ["certs", lockMark(c, "certs", `자격증 ${Object.values(c.certs).reduce((a, x) => a + x.length, 0)}`)], ["jobs", lockMark(c, "jobs", "전공관련직업")],
                ]} />
                {tab === "prep" && prep ? <SchoolPrep p={prep} />
                  : !c.key && tab !== "jobs" ? ((c.locked || []).includes("study_certs") ? <NeedLicense what="자격증" /> : <Certs c={c} />)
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
