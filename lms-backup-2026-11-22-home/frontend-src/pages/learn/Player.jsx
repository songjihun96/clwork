// 동영상 시청 화면: 플레이어, 진행도, 챕터, 북마크, 메모, 자막 검색, 구간 반복, 영상 퀴즈, AI 질문, 요약 노트, 자료.
import Hls from "hls.js";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, Empty, ErrorBox, Loading, Page, Progress, Tabs, useAction, useAsync, useToast } from "../../components/ui";
import { api, reportClientError } from "../../lib/api";
import { hms, pct } from "../../lib/format";
import { WatchTracker } from "../../lib/tracker";
import { MaterialsList } from "./Catalog";

const RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3];

// 초록 = 진도로 인정된 부분. 순서대로 시청이면 '처음부터 이어 본 곳'까지만 초록이고,
// 건너뛰어 본 곳은 흐리게(빈 곳을 채우면 그때 이어져 초록이 된다).
function Coverage({ coverage, duration, frontier, sequential }) {
  if (!duration) return null;
  const counted = (s) => !sequential || s <= (frontier || 0) + 0.01;
  return (
    <div className="coverage" role="img" aria-label={sequential
      ? `처음부터 이어서 본 곳 ${hms(frontier || 0)}까지`
      : `실제 시청 구간 ${coverage.map(([s, e]) => `${hms(s)}~${hms(e)}`).join(", ") || "없음"}`}>
      {coverage.map(([s, e], i) => <i key={i} className={counted(s) ? "" : "extra"} style={{ left: `${(s / duration) * 100}%`, width: `${((e - s) / duration) * 100}%` }} />)}
    </div>
  );
}

function Watermark({ text }) {
  const [pos, setPos] = useState({ top: "12%", left: "8%" });
  useEffect(() => {
    const t = setInterval(() => setPos({ top: `${8 + Math.random() * 75}%`, left: `${4 + Math.random() * 60}%` }), 15000);
    return () => clearInterval(t);
  }, []);
  return <div className="watermark" style={pos} aria-hidden="true">{text}</div>;
}

function QuizOverlay({ quiz, onDone }) {
  const [resp, setResp] = useState([]);
  const [result, setResult] = useState(null);
  const [run, busy] = useAction();
  const toggle = (v) => setResp(quiz.qtype === "multi" ? (resp.includes(v) ? resp.filter((x) => x !== v) : [...resp, v]) : [v]);
  const submit = () => run(async () => setResult(await api.post(`/api/learn/video-quizzes/${quiz.id}/answer`, { response: resp })));
  return (
    <div className="quiz-overlay" role="dialog" aria-label="영상 퀴즈">
      <div className="card">
        <h3>영상 퀴즈 {quiz.must_pass && <span className="badge warn">통과해야 이어보기</span>}</h3>
        <p>{quiz.prompt}</p>
        {quiz.qtype === "ox" ? <div className="row">{[["true", "O"], ["false", "X"]].map(([v, l]) => <button key={v} className={`btn lg ${resp[0] === v ? "primary" : ""}`} onClick={() => toggle(v)}>{l}</button>)}</div>
          : quiz.qtype === "short" ? <input className="input" aria-label="답" value={resp[0] || ""} onChange={(e) => setResp([e.target.value])} />
            : <div className="stack">{quiz.options.map((o, i) => <label key={i} className="check"><input type={quiz.qtype === "multi" ? "checkbox" : "radio"} name="q"
              checked={resp.includes(String(i))} onChange={() => toggle(String(i))} />{o}</label>)}</div>}
        {result && <div className={`alert ${result.correct ? "good" : "bad"}`} style={{ marginTop: 10 }}>{result.correct ? "✓ 정답입니다." : "× 틀렸습니다."} {result.explanation}</div>}
        <div className="row" style={{ marginTop: 12, justifyContent: "flex-end" }}>
          {!quiz.must_pass && <button className="btn" onClick={() => onDone(false)}>건너뛰기</button>}
          {result?.correct || (result && !quiz.must_pass) ? <button className="btn primary" onClick={() => onDone(result.correct)}>이어보기</button>
            : <button className="btn primary" disabled={!resp.length || busy} onClick={submit}>{result ? "다시 제출" : "제출"}</button>}
        </div>
      </div>
    </div>
  );
}

// SCORM 런타임: 콘텐츠가 부르는 window.API(1.2)/API_1484_11(2004)를 만들어 서버에 기록한다.
function ScormPlayer({ lessonId, onState }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/scorm/lessons/${lessonId}/launch`), [lessonId]);
  useEffect(() => {
    if (!data) return undefined;
    const cmi = { ...(data.cmi || {}) };
    const started = Date.now();
    const v12 = data.version === "1.2";
    cmi[v12 ? "cmi.core.student_id" : "cmi.learner_id"] = data.learner.id;
    cmi[v12 ? "cmi.core.student_name" : "cmi.learner_name"] = data.learner.name;
    let dirty = {};
    let lastErr = "0";
    const commit = async (final) => {
      const secs = final ? (Date.now() - started) / 1000 : 0;
      try {
        const r = await api.post(`/api/scorm/lessons/${lessonId}/commit`, { cmi: dirty, session_seconds: secs }, { keepalive: final });
        dirty = {};
        onState?.(r);
      } catch { /* 다음 커밋에 다시 */ }
      return "true";
    };
    const impl = {
      Initialize: () => "true", Terminate: () => { commit(true); return "true"; },
      GetValue: (k) => cmi[k] ?? "", SetValue: (k, v) => { cmi[k] = String(v); dirty[k] = String(v); return "true"; },
      Commit: () => { commit(false); return "true"; }, GetLastError: () => lastErr, GetErrorString: () => "", GetDiagnostic: () => "",
    };
    window.API_1484_11 = impl;
    window.API = { LMSInitialize: impl.Initialize, LMSFinish: impl.Terminate, LMSGetValue: impl.GetValue, LMSSetValue: impl.SetValue,
      LMSCommit: impl.Commit, LMSGetLastError: impl.GetLastError, LMSGetErrorString: impl.GetErrorString, LMSGetDiagnostic: impl.GetDiagnostic };
    const bye = () => commit(true);
    addEventListener("pagehide", bye);
    return () => { bye(); removeEventListener("pagehide", bye); delete window.API; delete window.API_1484_11; };
  }, [data, lessonId, onState]);
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  return <div className="player-box"><iframe title={data.title} src={data.launch_url} allow="fullscreen" /></div>;
}

// 유튜브: 공식 IFrame API 로 재생 위치를 읽는다(약관상 플레이어를 가리거나 바꾸지 않는다).
function useYouTube(url, containerRef) {
  const [player, setPlayer] = useState(null);
  useEffect(() => {
    const m = url && url.match(/(?:v=|youtu\.be\/|embed\/)([\w-]{6,})/);
    if (!m) return undefined;
    let p;
    const make = () => {
      p = new window.YT.Player(containerRef.current, { videoId: m[1], playerVars: { rel: 0, modestbranding: 1 }, events: { onReady: () => setPlayer(p) } });
    };
    if (window.YT?.Player) make();
    else {
      window.onYouTubeIframeAPIReady = make;
      if (!document.getElementById("yt-api")) {
        const s = document.createElement("script");
        s.id = "yt-api";
        s.src = "https://www.youtube.com/iframe_api";
        document.head.appendChild(s);
      }
    }
    return () => { try { p?.destroy(); } catch { /* */ } };
  }, [url, containerRef]);
  return player;
}

export function Player() {
  const { lessonId } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/learn/lessons/${lessonId}`), [lessonId]);
  const videoRef = useRef(null);
  const boxRef = useRef(null);
  const ytRef = useRef(null);
  const trackerRef = useRef(null);
  const hlsRef = useRef(null);
  // 순서대로 시청: 처음부터 이어서 본 마지막 지점. 이보다 앞으로는 건너뛸 수 없다(완료한 차시는 자유).
  const frontierRef = useRef(0);
  const lockRef = useRef(false);
  const warnedRef = useRef(0);
  const [state, setState] = useState(null);
  const [levels, setLevels] = useState([]);
  const [level, setLevel] = useState(-1);
  const [rate, setRate] = useState(1);
  const [theater, setTheater] = useState(false);
  const [loopAB, setLoopAB] = useState({ a: null, b: null });
  const [quiz, setQuiz] = useState(null);
  const [answered, setAnswered] = useState({});
  const [autoNext, setAutoNext] = useState(() => localStorage.getItem("lms_autonext") === "1");
  const [tab, setTab] = useState("chapters");
  const [playErr, setPlayErr] = useState(null);
  const [offline, setOffline] = useState(false);
  const [now, setNow] = useState(0);
  const lesson = data?.lesson;
  const pb = data?.playback;
  const maxRate = data?.progress?.max_rate || 2;
  const yt = useYouTube(lesson?.kind === "external" && pb?.provider === "youtube" ? pb.url : null, ytRef);

  const onState = useCallback((r) => {
    if (r.offline) { setOffline(true); return; }
    setOffline(false);
    setState((s) => ({ ...s, ...r }));
    if (r.newly_completed) toast("✓ 이 차시를 완료했습니다!");
  }, [toast]);

  // 플레이어 준비: HLS 또는 원본(mp4, Range 탐색)
  useEffect(() => {
    if (!data || lesson.kind !== "video" || !videoRef.current) return undefined;
    const v = videoRef.current;
    setAnswered(Object.fromEntries(data.quizzes.filter((q) => q.passed || (q.answered && !q.must_pass)).map((q) => [q.id, true])));
    if (pb.hls) {
      if (Hls.isSupported()) {
        const h = new Hls({ capLevelToPlayerSize: true });
        hlsRef.current = h;
        h.loadSource(pb.hls);
        h.attachMedia(v);
        h.on(Hls.Events.MANIFEST_PARSED, (_, d) => setLevels(d.levels.map((l, i) => ({ i, h: l.height }))));
        h.on(Hls.Events.ERROR, (_, d) => {
          if (d.fatal) {
            setPlayErr("영상을 불러오지 못했습니다. 네트워크를 확인하거나 다시 시도해 주세요.");
            reportClientError(`HLS ${d.type} ${d.details}`, { lesson: lessonId }, "player");
            if (d.type === Hls.ErrorTypes.NETWORK_ERROR) h.startLoad(); else if (d.type === Hls.ErrorTypes.MEDIA_ERROR) h.recoverMediaError();
          }
        });
      } else if (v.canPlayType("application/vnd.apple.mpegurl")) v.src = pb.hls;
    } else if (pb.mp4) v.src = pb.mp4;
    // 이어보기: 순서대로 시청인데 예전 위치가 이어 본 곳보다 뒤라면 이어 본 곳에서 시작
    const pr = data.progress;
    const start = pr.sequential && !pr.completed ? Math.min(pr.position || 0, pr.frontier || 0) : (pr.position || 0);
    const seekStart = () => { if (start > 1 && start < (v.duration || Infinity) - 3) v.currentTime = start; };
    v.addEventListener("loadedmetadata", seekStart, { once: true });
    return () => { hlsRef.current?.destroy(); hlsRef.current = null; };
  }, [data]); // eslint-disable-line

  // 시청 기록기
  useEffect(() => {
    if (!data || !["video", "external"].includes(lesson.kind)) return undefined;
    if (lesson.kind === "external" && !yt) return undefined;
    const v = videoRef.current;
    const tr = new WatchTracker({
      lessonId,
      getTime: () => (lesson.kind === "external" ? yt.getCurrentTime?.() || 0 : v?.currentTime || 0),
      getRate: () => (lesson.kind === "external" ? yt.getPlaybackRate?.() || 1 : v?.playbackRate || 1),
      isPlaying: () => (lesson.kind === "external" ? yt.getPlayerState?.() === 1 : v && !v.paused && !v.ended && v.readyState > 2),
      onState,
    });
    trackerRef.current = tr;
    tr.start(navigator.userAgent.includes("Mobile") ? "모바일" : "PC").catch((e) => setPlayErr(e.message));
    return () => { tr.stop(); trackerRef.current = null; };
  }, [data, yt]); // eslint-disable-line

  useEffect(() => { if (data) { setState(data.progress); frontierRef.current = data.progress.frontier || 0; } }, [data]);
  useEffect(() => {
    const p = state || data?.progress;
    if (!p) return;
    frontierRef.current = Math.max(frontierRef.current, p.frontier || 0);
    lockRef.current = !!p.sequential && !p.completed;
  }, [state, data]);

  // 비디오 이벤트: 배속 제한·탐색·구간 반복·영상 퀴즈
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !data) return undefined;
    let lastTime = 0;
    const onTime = () => {
      const t = v.currentTime;
      setNow(t);
      // 끊김 없이 재생해 온 경우에만 이어 본 지점을 늘린다(건너뛴 뒤의 재생은 늘리지 않음)
      if (!v.paused && !v.seeking && t > frontierRef.current && t - frontierRef.current < 3) frontierRef.current = t;
      if (loopAB.a != null && loopAB.b != null && t >= loopAB.b) v.currentTime = loopAB.a;
      const q = data.quizzes.find((x) => !answered[x.id] && t >= x.at && lastTime < x.at + 1 && t - x.at < 2);
      if (q && !quiz) { v.pause(); setQuiz(q); }
      lastTime = t;
    };
    const onSeeking = () => {
      if (lockRef.current && v.currentTime > frontierRef.current + 1.5) {
        // 아직 안 본 곳으로는 못 간다 → 이어 본 곳까지만
        v.currentTime = frontierRef.current;
        if (Date.now() - warnedRef.current > 4000) {
          warnedRef.current = Date.now();
          toast(`아직 보지 않은 부분으로는 건너뛸 수 없습니다. ${hms(frontierRef.current)}부터 이어서 보세요.`);
        }
        return;
      }
      trackerRef.current?.onSeek(lastTime, v.currentTime);
    };
    const onRate = () => { if (v.playbackRate > maxRate + 0.001) { v.playbackRate = maxRate; toast(`이 강의는 최대 ${maxRate}배속까지 허용됩니다.`); } setRate(v.playbackRate); };
    const onPause = () => trackerRef.current?.event("pause");
    const onEnded = () => {
      trackerRef.current?.event("ended");
      if (autoNext && data.next) setTimeout(() => nav(`/learn/${data.next}`), 1500);
    };
    const onErr = () => { setPlayErr("영상을 재생할 수 없습니다."); reportClientError("video element error", { lesson: lessonId, code: v.error?.code }, "player"); };
    v.addEventListener("timeupdate", onTime);
    v.addEventListener("seeking", onSeeking);
    v.addEventListener("ratechange", onRate);
    v.addEventListener("pause", onPause);
    v.addEventListener("ended", onEnded);
    v.addEventListener("error", onErr);
    return () => {
      v.removeEventListener("timeupdate", onTime); v.removeEventListener("seeking", onSeeking); v.removeEventListener("ratechange", onRate);
      v.removeEventListener("pause", onPause); v.removeEventListener("ended", onEnded); v.removeEventListener("error", onErr);
    };
  }, [data, loopAB, answered, quiz, autoNext, maxRate]); // eslint-disable-line

  const seek = (t) => {
    if (lesson.kind === "external") yt?.seekTo?.(t, true);
    else if (videoRef.current) { videoRef.current.currentTime = t; videoRef.current.play().catch(() => {}); }
  };
  const curTime = () => (lesson?.kind === "external" ? yt?.getCurrentTime?.() || 0 : videoRef.current?.currentTime || 0);
  const setSpeed = (r) => { if (videoRef.current) videoRef.current.playbackRate = r; if (yt) yt.setPlaybackRate?.(r); setRate(r); };
  const setQuality = (l) => { setLevel(l); if (hlsRef.current) hlsRef.current.currentLevel = l; };
  const fullscreen = () => (document.fullscreenElement ? document.exitFullscreen() : boxRef.current?.requestFullscreen?.());

  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /><Link to="/my">내 학습으로</Link></Page>;
  const p = state || data.progress;

  return (
    <Page>
      <div className="row between" style={{ marginBottom: 10 }}>
        <div><Link to={`/courses/${data.course.id}`} className="small">← {data.course.title}</Link><h1 style={{ margin: 0 }}>{lesson.title}</h1></div>
        <div className="row">
          {data.prev && <Link className="btn sm" to={`/learn/${data.prev}`}>이전 차시</Link>}
          {data.next && <Link className="btn sm" to={`/learn/${data.next}`}>다음 차시</Link>}
        </div>
      </div>
      {offline && <div className="alert warn" role="status">인터넷 연결이 끊겼습니다. 시청 기록은 기기에 모아 두었다가 연결되면 보냅니다.</div>}
      <div className={theater ? "" : "player-layout"}>
        <div className="stack" style={{ minWidth: 0 }}>
          {lesson.kind === "video" && (
            <div ref={boxRef} className={`player-box ${theater ? "theater" : ""}`}>
              {pb.status !== "ready" && !pb.mp4 && <div className="quiz-overlay"><div className="card">영상을 변환하고 있습니다. 잠시 후 다시 열어 주세요.</div></div>}
              <video ref={videoRef} controls playsInline preload="metadata" poster={pb.poster || undefined} controlsList="nodownload"
                     onContextMenu={(e) => e.preventDefault()} aria-label={`${lesson.title} 동영상`}>
                {pb.subtitles?.map((s, i) => <track key={s.lang} kind="subtitles" srcLang={s.lang} label={s.label} src={s.url} default={i === 0} />)}
              </video>
              {data.watermark.enabled && <Watermark text={data.watermark.text} />}
              {quiz && <QuizOverlay quiz={quiz} onDone={(ok) => { setAnswered((a) => ({ ...a, [quiz.id]: ok || !quiz.must_pass })); setQuiz(null); videoRef.current?.play(); trackerRef.current?.beat("quiz"); }} />}
            </div>)}
          {lesson.kind === "external" && (
            <div className="player-box">{pb.provider === "youtube" ? <div ref={ytRef} style={{ width: "100%", height: "100%" }} />
              : <iframe title={lesson.title} src={pb.url} allow="fullscreen" />}</div>)}
          {lesson.kind === "external" && pb.provider !== "youtube" && <div className="alert info">외부 영상은 재생 위치를 읽을 수 없어 진행도가 기록되지 않습니다.</div>}
          {lesson.kind === "scorm" && <ScormPlayer lessonId={lessonId} onState={(r) => r.completion_status && setState((s) => ({ ...s, completed: r.completion_status === "completed" || r.success_status === "passed" }))} />}
          {lesson.kind === "document" && <DocumentLesson lessonId={lessonId} lesson={lesson} materials={data.materials} done={p.completed} onDone={() => setState((s) => ({ ...s, completed: true }))} />}
          {playErr && <div className="alert bad" role="alert">{playErr} <button className="btn sm" onClick={() => { setPlayErr(null); reload(); }}>다시 시도</button></div>}

          {lesson.kind === "video" && (
            <div className="card">
              <div className="row between">
                <div className="row">
                  <label className="row small">배속
                    <select className="input" style={{ width: 86, height: 32 }} value={rate} onChange={(e) => setSpeed(Number(e.target.value))}>
                      {RATES.filter((r) => r <= maxRate).map((r) => <option key={r} value={r}>{r}x</option>)}
                    </select></label>
                  {levels.length > 0 && <label className="row small">화질
                    <select className="input" style={{ width: 96, height: 32 }} value={level} onChange={(e) => setQuality(Number(e.target.value))}>
                      <option value={-1}>자동</option>{levels.map((l) => <option key={l.i} value={l.i}>{l.h}p</option>)}
                    </select></label>}
                  <button className="btn sm" onClick={() => setTheater((t) => !t)} aria-pressed={theater}>극장 모드</button>
                  <button className="btn sm" onClick={fullscreen}>전체 화면</button>
                  <button className="btn sm" onClick={() => setLoopAB(loopAB.a == null ? { a: curTime(), b: null } : loopAB.b == null ? { ...loopAB, b: curTime() } : { a: null, b: null })}>
                    {loopAB.a == null ? "구간 반복 A" : loopAB.b == null ? `B 지정 (A ${hms(loopAB.a)})` : `반복 해제 (${hms(loopAB.a)}~${hms(loopAB.b)})`}</button>
                  <label className="check small"><input type="checkbox" checked={autoNext} onChange={(e) => { setAutoNext(e.target.checked); localStorage.setItem("lms_autonext", e.target.checked ? "1" : "0"); }} />다음 강의 자동 재생</label>
                </div>
                <span className="small muted">{hms(now)} / {hms(p.duration)}</span>
              </div>
            </div>)}

          {["video", "external"].includes(lesson.kind) && (
            <Card title="학습 진행" actions={p.completed ? <span className="badge good">✓ 완료</span> : <span className="badge">진행 중</span>}>
              <Progress value={p.progress} label="완료 기준 대비 진행률" />
              <div style={{ marginTop: 8 }}><Coverage coverage={p.coverage || []} duration={p.duration} frontier={p.frontier} sequential={p.sequential} /></div>
              <p className="small muted" style={{ marginTop: 6 }}>
                {p.sequential ? "처음부터 이어서 본 곳" : "실제 시청 구간"} {pct(p.ratio)} ({hms(p.covered_seconds)}) · 누적 재생 {hms(p.watched_seconds)} ·
                완료 기준: {p.rule?.type === "coverage" ? `시청 구간 ${Math.round((p.rule.threshold || 0.9) * 100)}%` : p.rule?.type === "chapters" ? "필수 챕터" : "지정 구간"}
                {data.quizzes.some((q) => q.must_pass) && " + 필수 퀴즈 통과"}.{" "}
                {p.sequential
                  ? (p.completed ? "완료한 차시는 자유롭게 옮겨 볼 수 있습니다." : "처음부터 차례대로 본 부분만 진도로 칩니다. 아직 안 본 곳으로는 건너뛸 수 없고, 이미 본 곳은 다시 볼 수 있습니다.")
                  : "재생바를 옮긴 구간은 시청으로 치지 않습니다."}</p>
            </Card>)}
        </div>

        <div className="stack" style={{ minWidth: 0, marginTop: theater ? 14 : 0 }}>
          <Card>
            <Tabs value={tab} onChange={setTab} tabs={[["chapters", "목차"], ["notes", "메모"], ["subs", "자막"], ["ai", "AI 질문"], ["summary", "요약"], ["files", "자료"]]} />
            {tab === "chapters" && <Chapters data={data} now={now} seek={seek} curTime={curTime} lessonId={lessonId} />}
            {tab === "notes" && <Notes lessonId={lessonId} initial={data.notes} curTime={curTime} seek={seek} />}
            {tab === "subs" && <SubtitleSearch subs={pb.subtitles || []} seek={seek} />}
            {tab === "ai" && <AskAI courseId={data.course.id} lessonId={lessonId} seek={seek} />}
            {tab === "summary" && <Summary lessonId={lessonId} seek={seek} />}
            {tab === "files" && <MaterialsList items={data.materials} />}
          </Card>
        </div>
      </div>
    </Page>
  );
}

function Chapters({ data, now, seek, curTime, lessonId }) {
  const [marks, setMarks] = useState(data.bookmarks);
  const [run] = useAction();
  const add = () => run(async () => {
    const b = await api.post(`/api/learn/lessons/${lessonId}/bookmarks`, { at: curTime(), label: `북마크 ${hms(curTime())}` });
    setMarks((m) => [...m, b].sort((a, c) => a.at - c.at));
  }, "북마크했습니다.");
  return (
    <div className="stack">
      {data.chapters.length ? <div className="chapter-list">{data.chapters.map((c) => (
        <button key={c.id} className={now >= c.start && (c.end == null || now < c.end) ? "on" : ""} onClick={() => seek(c.start)}>
          <span className="mono">{hms(c.start)}</span><span>{c.title} {c.required && <span className="badge warn">필수</span>}</span></button>))}</div>
        : <Empty title="챕터가 없습니다" />}
      <hr />
      <div className="row between"><b>북마크</b><button className="btn sm" onClick={add}>지금 위치 북마크</button></div>
      <div className="side-list">{marks.map((b) => (
        <div key={b.id} className="row between"><button onClick={() => seek(b.at)}><span className="mono">{hms(b.at)}</span>{b.label}</button>
          <button className="btn ghost sm" aria-label="북마크 삭제" onClick={() => run(async () => { await api.del(`/api/learn/bookmarks/${b.id}`); setMarks((m) => m.filter((x) => x.id !== b.id)); })}>✕</button></div>))}</div>
    </div>
  );
}

function Notes({ lessonId, initial, curTime, seek }) {
  const [notes, setNotes] = useState(initial);
  const [text, setText] = useState("");
  const [stamp, setStamp] = useState(true);
  const [run] = useAction();
  const add = (e) => {
    e.preventDefault();
    if (!text.trim()) return;
    run(async () => {
      const n = await api.post(`/api/learn/lessons/${lessonId}/notes`, { body: text, at: stamp ? curTime() : null });
      setNotes((x) => [...x, n]);
      setText("");
    });
  };
  return (
    <div className="stack">
      <form onSubmit={add} className="stack">
        <textarea className="input" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="개인 메모(나만 볼 수 있어요)" aria-label="메모" />
        <div className="row between"><label className="check small"><input type="checkbox" checked={stamp} onChange={(e) => setStamp(e.target.checked)} />지금 시각 붙이기</label>
          <button className="btn primary sm">메모 저장</button></div>
      </form>
      {notes.map((n) => (
        <div key={n.id} className="card" style={{ padding: 10 }}>
          <div className="row between">{n.at != null ? <button className="cite" onClick={() => seek(n.at)}>▶ {hms(n.at)}</button> : <span />}
            <button className="btn ghost sm" aria-label="메모 삭제" onClick={() => run(async () => { await api.del(`/api/learn/notes/${n.id}`); setNotes((x) => x.filter((y) => y.id !== n.id)); })}>삭제</button></div>
          <div style={{ whiteSpace: "pre-wrap" }}>{n.body}</div>
        </div>))}
    </div>
  );
}

function parseVtt(text) {
  const cues = [];
  const toSec = (t) => { const p = t.trim().replace(",", ".").split(":").map(Number); return p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p[0] * 60 + p[1]; };
  text.replace(/\r/g, "").split("\n\n").forEach((b) => {
    const lines = b.split("\n");
    const i = lines.findIndex((l) => l.includes("-->"));
    if (i >= 0) cues.push({ start: toSec(lines[i].split("-->")[0]), text: lines.slice(i + 1).join(" ") });
  });
  return cues;
}

function SubtitleSearch({ subs, seek }) {
  const [lang, setLang] = useState(subs[0]?.lang);
  const [q, setQ] = useState("");
  const cues = useAsync(async () => {
    const s = subs.find((x) => x.lang === lang);
    if (!s) return [];
    return parseVtt(await (await fetch(s.url)).text());
  }, [lang]);
  if (!subs.length) return <Empty title="자막이 없습니다" />;
  const hits = (cues.data || []).filter((c) => !q || c.text.includes(q));
  return (
    <div className="stack">
      <div className="row"><select className="input" style={{ width: 120 }} value={lang} onChange={(e) => setLang(e.target.value)} aria-label="자막 언어">
        {subs.map((s) => <option key={s.lang} value={s.lang}>{s.label}</option>)}</select>
        <input className="input" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="자막에서 찾기" aria-label="자막 검색" /></div>
      <div className="side-list" style={{ maxHeight: 360, overflow: "auto" }}>
        {hits.map((c, i) => <button key={i} onClick={() => seek(c.start)}><span className="mono">{hms(c.start)}</span><span>{c.text}</span></button>)}
        {!hits.length && <Empty title="찾은 자막이 없습니다" />}
      </div>
    </div>
  );
}

function AskAI({ courseId, lessonId, seek }) {
  const [msgs, setMsgs] = useState([]);
  const [q, setQ] = useState("");
  const [sid, setSid] = useState(null);
  const [busy, setBusy] = useState(false);
  const ask = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    const question = q;
    setQ("");
    setMsgs((m) => [...m, { me: true, text: question }]);
    setBusy(true);
    try {
      const r = await api.post("/api/ai/ask", { question, course_id: Number(courseId), lesson_id: Number(lessonId), session_id: sid });
      if (r.session_id) setSid(r.session_id);
      setMsgs((m) => [...m, { text: r.answer || r.error, grounded: r.grounded, cites: r.citations || [], error: !!r.error, offTopic: r.off_topic }]);
    } catch (ex) {
      setMsgs((m) => [...m, { text: ex.message, error: true, cites: [] }]);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
      <p className="small muted">이 강의의 자막·자료만 근거로 답합니다. 자료에 없는 내용은 없다고 알려 줍니다.</p>
      <div className="chat" aria-live="polite">
        {msgs.map((m, i) => (
          <div key={i} className={`msg ${m.me ? "me" : ""}`}>
            {!m.me && m.grounded === false && !m.error && <span className="badge warn">자료에서 확인되지 않음</span>}
            {m.offTopic && <span className="badge">강의 주제 밖</span>} {m.error && <span className="badge bad">AI 사용 불가</span>}
            <div>{m.text}</div>
            {m.cites?.length > 0 && <div>{m.cites.map((c, j) => <button key={j} className="cite" title={c.excerpt}
              onClick={() => c.start != null && String(c.lesson_id) === String(lessonId) ? seek(c.start) : null}>{c.start != null ? `▶ ${hms(c.start)} ` : "📄 "}{c.label}</button>)}</div>}
          </div>))}
        {busy && <Loading text="답을 찾는 중" />}
      </div>
      <form onSubmit={ask} className="row"><input className="input" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="이 영상에 대해 질문하기" aria-label="AI 질문" />
        <button className="btn primary" disabled={busy}>질문</button></form>
    </div>
  );
}

function Summary({ lessonId, seek }) {
  const { data, loading } = useAsync(() => api.get(`/api/lessons/${lessonId}/summary`), [lessonId]);
  if (loading) return <Loading />;
  const s = data?.summary;
  if (!s) return <Empty title="요약 노트가 아직 없습니다">강사가 AI 요약을 검토해 공개하면 여기에 보입니다.</Empty>;
  return (
    <div className="stack">
      {data.draft && <span className="badge warn">검토 전 초안(관리자만 보임)</span>}
      <p style={{ whiteSpace: "pre-wrap" }}>{s.summary}</p>
      {s.key_points?.length > 0 && <><b>핵심 내용</b><ul>{s.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul></>}
      {s.timeline?.length > 0 && <><b>시간대별 정리</b><div className="side-list">{s.timeline.map((t, i) => <button key={i} onClick={() => seek(t.start)}><span className="mono">{hms(t.start)}</span><span><b>{t.title}</b> {t.summary}</span></button>)}</div></>}
      {s.terms?.length > 0 && <><b>주요 용어</b><dl className="kv">{s.terms.map((t, i) => <Fragment key={i}><dt>{t.term}</dt><dd>{t.definition}</dd></Fragment>)}</dl></>}
      {s.difficulty?.level && <p className="small muted">난이도 {s.difficulty.level} · 예상 {s.difficulty.estimated_minutes}분 · 선수 지식: {(s.difficulty.prerequisites || []).join(", ") || "없음"}</p>}
    </div>
  );
}

function DocumentLesson({ lessonId, lesson, materials, done, onDone }) {
  const started = useMemo(() => Date.now(), []);
  const [run, busy] = useAction();
  return (
    <Card title="문서 학습">
      <p style={{ whiteSpace: "pre-wrap" }}>{lesson.description || "아래 자료를 읽어 주세요."}</p>
      <MaterialsList items={materials} />
      <div className="row" style={{ marginTop: 12 }}>
        {done ? <span className="badge good">✓ 읽음 완료</span>
          : <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.post(`/api/learn/lessons/${lessonId}/complete`, { seconds_viewed: Math.round((Date.now() - started) / 1000) }); onDone(); }, "학습 완료로 기록했습니다.")}>읽음 완료</button>}
      </div>
    </Card>
  );
}
