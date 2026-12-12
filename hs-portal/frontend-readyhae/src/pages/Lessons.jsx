// 우리학교활용능력1급 영상 시청: 1~4차시. 실제로 재생한 구간만 모아 시청률로 기록한다(건너뛴 구간 제외).
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, getToken } from "../api";
import { useAuth } from "../App";
import { Attachments, Bar, DocButton, Loading, PageHead, Chip, Empty, Icon, useLoad, useToast } from "../ui";
import { lessonStatus } from "./Student";
import { can, NeedLicense } from "./Connect";
import { EmptyGuide, NextStep } from "../guide/Guide";
import { HELP, nextLessonN } from "../guide/content";

const DONE = 90;

export function youtubeId(url) {
  const m = String(url || "").match(/(?:youtu\.be\/|youtube\.com\/(?:watch\?(?:.*&)?v=|embed\/|shorts\/|live\/))([\w-]{11})/);
  return m ? m[1] : "";
}

let ytReady = null;
function loadYouTube() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (!ytReady) {
    ytReady = new Promise((resolve) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { prev && prev(); resolve(window.YT); };
      const s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      document.head.appendChild(s);
    });
  }
  return ytReady;
}

// 재생 구간을 모아 두었다가 몇 초마다 서버로 보낸다.
// 돌려주는 add/flush 는 늘 같은 함수라(ref) 플레이어를 다시 만들지 않는다.
function useWatchReporter(n, onRate) {
  const segs = useRef([]);
  const dur = useRef(0);
  const rateCb = useRef(onRate);
  rateCb.current = onRate;
  const api_ = useRef(null);
  if (!api_.current) {
    const flush = async () => {
      if (!segs.current.length || !dur.current) return;
      const body = { duration: dur.current, segments: segs.current };
      segs.current = [];
      try {
        const r = await api.post(`/lessons/${n}/progress`, body);
        rateCb.current(r.rate);
      } catch { segs.current = body.segments.concat(segs.current); }
    };
    const add = (a, b, duration) => {
      dur.current = duration;
      const last = segs.current[segs.current.length - 1];
      if (last && Math.abs(last[1] - a) < 0.6) last[1] = b;
      else segs.current.push([a, b]);
    };
    api_.current = { add, flush };
  }
  useEffect(() => {
    const f = api_.current.flush;
    const t = setInterval(f, 10000);
    return () => { clearInterval(t); f(); };
  }, []);
  return api_.current;
}

function YouTubePlayer({ n, url, onRate }) {
  const box = useRef(null);
  const { add, flush } = useWatchReporter(n, onRate);
  useEffect(() => {
    let player, timer, prev = null, alive = true;
    const vid = youtubeId(url);
    loadYouTube().then((YT) => {
      if (!alive || !box.current) return;
      const el = document.createElement("div");
      box.current.innerHTML = "";
      box.current.appendChild(el);
      player = new YT.Player(el, {
        videoId: vid,
        playerVars: { rel: 0, modestbranding: 1, playsinline: 1 },
        events: {
          onStateChange: (e) => {
            if (e.data === YT.PlayerState.PLAYING) {
              prev = player.getCurrentTime();
              clearInterval(timer);
              timer = setInterval(() => {
                const cur = player.getCurrentTime(), d = player.getDuration();
                const step = cur - prev;
                // 1초마다 재는데 2.5초 넘게 뛰었으면 건너뛴 것이라 넣지 않는다(배속 2배까지는 인정)
                if (step > 0 && step <= 2.5) add(prev, cur, d);
                prev = cur;
              }, 1000);
            } else {
              clearInterval(timer);
              if (e.data === YT.PlayerState.PAUSED || e.data === YT.PlayerState.ENDED) flush();
            }
          },
        },
      });
    });
    return () => { alive = false; clearInterval(timer); try { player && player.destroy(); } catch { /* 이미 사라짐 */ } };
  }, [url, add, flush]);
  return <div className="yt-frame" ref={box} />;
}

function FilePlayer({ n, onRate }) {
  const ref = useRef(null);
  const { add, flush } = useWatchReporter(n, onRate);
  const seen = useRef(0);
  return (
    <video className="video-el" ref={ref} controls preload="metadata" playsInline
      src={`/api/lessons/${n}/video?t=${encodeURIComponent(getToken())}`}
      onTimeUpdate={() => {
        const v = ref.current;
        if (!v || !v.duration || !isFinite(v.duration)) return;
        // 브라우저가 실제로 재생한 구간(played)을 그대로 보낸다
        const out = [];
        for (let k = 0; k < v.played.length; k++) out.push([v.played.start(k), v.played.end(k)]);
        const total = out.reduce((a, s) => a + s[1] - s[0], 0);
        if (total - seen.current >= 3) { seen.current = total; out.forEach((s) => add(s[0], s[1], v.duration)); }
      }}
      onPause={flush} onEnded={flush} />
  );
}

export default function Lessons() {
  const [params, setParams] = useSearchParams();
  const { user } = useAuth();
  const toast = useToast();
  const st = useLoad(() => api.get("/lessons"), []);
  // 주소에 차시가 없으면(홈의 '이어서 보기') 아직 제출하지 않은 첫 차시를 연다
  const n = Number(params.get("n") || nextLessonN(st.data));
  // 처음 고른 차시를 주소에 고정한다(제출 뒤 다음 차시로 저절로 넘어가지 않게)
  const loaded = !!st.data;
  useEffect(() => {
    if (loaded && !params.get("n")) setParams({ n: String(nextLessonN(st.data)) }, { replace: true });
  }, [loaded]); // eslint-disable-line react-hooks/exhaustive-deps
  const [form, setForm] = useState({ summary: "", reflection: "" });

  const lesson = st.data?.find((l) => l.n === n) || st.data?.[0];
  useEffect(() => {
    if (lesson) setForm({ summary: lesson.summary, reflection: lesson.reflection });
  }, [lesson?.n, lesson?.submitted_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const onRate = useCallback((rate) => {
    st.setData((list) => list.map((l) => {
      if (l.n !== n || rate <= l.rate) return l;
      if (l.rate < DONE && rate >= DONE) toast(`${n}차시 시청 완료! 이제 내용 요약과 느낀 점을 적을 수 있어요.`);
      return { ...l, rate };
    }));
  }, [n]); // eslint-disable-line react-hooks/exhaustive-deps

  async function submit(e) {
    e.preventDefault();
    if (!form.summary.trim() || !form.reflection.trim()) return toast("내용 요약과 느끼고 깨달은 점 및 실천을 모두 적어 주세요.");
    try {
      const r = await api.put(`/lessons/${lesson.n}/work`, form);
      st.setData((list) => list.map((l) => (l.n === lesson.n ? { ...l, ...form, submitted_at: r.submitted_at } : l)));
      toast(`${lesson.n}차시 내용을 제출했어요. 학교 선생님이 읽을 수 있어요.`);
    } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="우리학교활용능력1급 영상 시청" help={HELP.lessons}
        lead="입학 전에 알아 두면 좋은 학교생활·진로 이야기를 1~4차시 영상으로 봐요. 영상을 90% 이상 보면 차시별 내용 요약과 느끼고 깨달은 점 및 실천을 적을 수 있어요.">
        {can(user, "docx") ? <DocButton path="/lessons/my-docx" label="내 기록 Word로 내려받기" /> : null}
      </PageHead>
      <Loading state={st}>{(list) => !list.length ? (
        <EmptyGuide title="아직 올라온 차시가 없어요" desc="영상이 올라오면 여기에서 바로 볼 수 있어요. 그동안 입학전 공부하기를 먼저 해 보세요."
          action={{ to: "/study", label: "입학전 공부하기" }} />
      ) : (
        <div className="lesson-layout">
          <div className="lesson-tabs" role="tablist" aria-label="차시">
            {list.map((x) => (
              <button key={x.n} className="lesson-tab" role="tab" type="button" aria-selected={x.n === lesson.n}
                onClick={() => setParams({ n: String(x.n) })}>
                <span className="row" style={{ justifyContent: "space-between" }}><b>{x.n}차시</b>{lessonStatus(x.rate, x.submitted_at)}</span>
                <span className="t">{x.title}</span>
                <Bar p={x.rate} />
              </button>
            ))}
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
            <LessonRule lesson={lesson} />
            {!can(user, "lessons_watch") ? <NeedLicense what="영상 시청" />
              : lesson.source === "file" && lesson.video ? <FilePlayer key={lesson.n} n={lesson.n} onRate={onRate} />
              : youtubeId(lesson.url) ? <YouTubePlayer key={lesson.n} n={lesson.n} url={lesson.url} onRate={onRate} />
                : <div className="no-video">{lesson.n}차시 영상은 준비 중이에요. 영상이 올라오면 여기에서 바로 볼 수 있어요.</div>}
            <p className="small muted" style={{ margin: "-6px 0 0" }}>
              <b>시청 {lesson.rate}%</b>{lesson.rate < DONE ? ` · ${DONE}% 이상 보면 시청 완료예요` : " · 시청 완료"}. 실제로 재생한 구간만 시청률로 기록돼요. 건너뛴 부분은 들어가지 않아요.
            </p>
            {lesson.rate >= DONE && !lesson.submitted_at && can(user, "lessons_write") ? (
              <NextStep tone="info" title="시청 완료! 이제 내용 요약과 느낀 점을 적어 주세요"
                desc="아래 칸에 적고 [제출하기]를 누르면 이 차시가 끝나요."
                actions={[{ label: "쓰러 가기", primary: true, onClick: () => document.getElementById("taskText")?.focus() }]} />
            ) : null}
            {lesson.submitted_at ? <AfterSubmit list={list} lesson={lesson} go={(k) => { setParams({ n: String(k) }); window.scrollTo(0, 0); }} /> : null}
            {lesson.description ? <section className="panel"><p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{lesson.description}</p></section> : null}
            <section className="panel">
              <h2 style={{ marginBottom: 10 }}>이번 차시에서 배우는 것</h2>
              <ul className="topics">{lesson.topics.map((t) => <li key={t}>{t}</li>)}</ul>
            </section>
            <section className="panel">
              <div className="panel-head"><h2>{lesson.n}차시 자료</h2><Chip>{lesson.files.length}개</Chip></div>
              {lesson.files.length ? <Attachments files={lesson.files} /> : <Empty>이 차시에 올라온 자료가 없어요.</Empty>}
            </section>
            <section className="panel">
              <div className="panel-head"><h2>{lesson.n}차시 내용 요약과 느낀 점</h2>{lessonStatus(lesson.rate, lesson.submitted_at)}</div>
              {!can(user, "lessons_write") ? (
                <div className="lock"><Icon name="lock" size={18} /><span>내용 요약·느낀 점 작성은 이용권 회원 기능이에요. 학교 선생님께 문의해 주세요.</span></div>
              ) : lesson.rate < DONE ? (
                <div className="lock"><Icon name="lock" size={18} /><span>영상을 {DONE}% 이상 보면 내용 요약과 느낀 점을 적을 수 있어요. 지금 {lesson.rate}% 시청했어요.</span></div>
              ) : (
                <form className="form" onSubmit={submit}>
                  {lesson.task ? <div className="lesson-task"><b>쓰기 전에 생각해 볼 것</b> {lesson.task}</div> : null}
                  <label className="field" htmlFor="taskText"><span>내용 요약 <span className="small muted">영상에서 배운 내용을 내 말로 정리해 보세요</span></span>
                    <textarea id="taskText" required value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })}
                      placeholder="예: 직업계고를 졸업하면 바로 취업, 특별전형 진학, 취업 후 재직자특별전형 같은 길이 있다." disabled={!!user.school && !user.school.open} />
                  </label>
                  <label className="field" htmlFor="essayText"><span>느끼고 깨달은 점 및 실천 <span className="small muted">느낀 점과 앞으로 실천할 것을 함께 적어 보세요</span></span>
                    <textarea id="essayText" required value={form.reflection} onChange={(e) => setForm({ ...form, reflection: e.target.value })}
                      placeholder="예: 대학에 가는 길이 여러 가지라는 걸 알았다. 입학하면 출결부터 잘 관리하겠다." disabled={!!user.school && !user.school.open} />
                  </label>
                  <div className="row">
                    <button className="btn primary" type="submit" disabled={!!user.school && !user.school.open}>{lesson.submitted_at ? "다시 제출하기" : "제출하기"}</button>
                    <span className="small muted">{lesson.submitted_at ? `${fmtDate(lesson.submitted_at)} 제출함 · 선생님이 읽을 수 있어요` : "제출하면 학교 선생님이 읽어 봅니다."}</span>
                  </div>
                </form>
              )}
            </section>
          </div>
        </div>
      )}</Loading>
    </>
  );
}

// 이 차시의 세 단계(보기 → 쓰기 → 제출)와 지금 어디인지(첫 이용자 UX 2026-12)
function LessonRule({ lesson }) {
  const watched = lesson.rate >= DONE, sent = !!lesson.submitted_at;
  const cls = (ok, on) => (ok ? "ok" : on ? "on" : "");
  return (
    <ol className="lesson-rule" aria-label={`${lesson.n}차시 진행 단계`}>
      <li className={cls(watched, !watched)}>{watched ? "✓" : "1"} 영상 {DONE}% 이상 보기{lesson.minutes ? ` (약 ${lesson.minutes}분)` : ""}</li>
      <li className="g-arrow" aria-hidden="true">→</li>
      <li className={cls(sent, watched && !sent)}>{sent ? "✓" : "2"} 요약·느낀 점 쓰기</li>
      <li className="g-arrow" aria-hidden="true">→</li>
      <li className={cls(sent, false)}>{sent ? "✓" : "3"} 제출</li>
    </ol>
  );
}

// 제출한 차시에서 다음 할 일: 남은 차시로, 다 끝났으면 입학전 공부하기·3년 플랜으로
function AfterSubmit({ list, lesson, go }) {
  const left = list.filter((l) => !l.submitted_at);
  if (!left.length) {
    return (
      <NextStep title={`${list.length}차시를 모두 마쳤어요!`}
        desc="우리학교활용능력 영상 과정을 끝냈어요. 이제 전공 기초 공부와 3년 계획을 이어 가 보세요."
        actions={[{ to: "/study", label: "입학전 공부하기", primary: true }, { to: "/plan", label: "3년 플랜" }]} />
    );
  }
  const nx = left.find((l) => l.n > lesson.n) || left[0];
  return (
    <NextStep title={`${lesson.n}차시 제출 완료`} desc={`남은 차시 ${left.length}개. 다음은 ${nx.n}차시 '${nx.title}'예요.`}
      actions={[{ label: `${nx.n}차시 보기`, primary: true, onClick: () => go(nx.n) }]} />
  );
}
