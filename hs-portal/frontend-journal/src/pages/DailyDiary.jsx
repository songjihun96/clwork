import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { EmptyGuide, PageHelp } from "../guide/Guide";
import { HELP } from "../guide/content";

/** 하루 일기(2026-10-31) — 그날 쓴 일지들을 AI 가 일기처럼 엮어 보여 준다.
 *  탭: 오늘 하루 돌아보기(날짜 고르고 일기 만들기) · 지난 일기 · 타임라인(일기 속 핵심 사건).
 *  일기는 학생 본인만 본다. 보기·지우기·타임라인은 AI 를 부르지 않고, [일기 만들기]를 눌렀을 때만 AI 를 쓴다. */
const TABS = [["today", "오늘 하루 돌아보기"], ["past", "지난 일기"], ["timeline", "타임라인"]];
const DAYS = ["일", "월", "화", "수", "목", "금", "토"];

function dateLabel(iso, withYear = false) {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return `${withYear ? `${d.getFullYear()}년 ` : ""}${d.getMonth() + 1}월 ${d.getDate()}일 ${DAYS[d.getDay()]}요일`;
}

export default function DailyDiary() {
  const [search, setSearch] = useSearchParams();
  const tab = TABS.some(([k]) => k === search.get("tab")) ? search.get("tab") : "today";
  const setTab = (k) => setSearch(k === "today" ? {} : { tab: k }, { replace: true });

  return (
    <div className="wrap page" style={{ maxWidth: 860 }}>
      <span className="label">하루 일기</span>
      <h1 style={{ margin: "4px 0 6px" }}>내 하루를 일기로<PageHelp help={HELP.dailyDiary} /></h1>
      {/* 하루 일기는 손으로 쓰는 게 아니라 그날 일지(세 종류 모두 — 서버 daily_diary._day_journals)로 만든다(첫 이용자 UX 2026-12) */}
      <p className="meta" style={{ margin: "0 0 12px", lineHeight: 1.7 }}>
        하루 일기는 직접 쓰지 않아요. 그날 쓴 일지(수업·학교생활·외부활동/학습)를 AI 가 한 편의 일기로 엮어 줘요. 일지에 적힌 내용만 쓰고, 나만 볼 수 있어요.
      </p>
      {/* 처음 온 학생이 '하루 일기'가 무엇인지 몰라 그냥 지나치지 않게 쓰는 법을 먼저 보여 준다.
          다 아는 학생은 접어 둘 수 있다. */}
      <details className="dd-intro" open>
        <summary>하루 일기는 무엇인가요?</summary>
        <p>
          하루 일기는 그날 쓴 수업일지·학교생활일지·외부활동/학습일지를 모아, 하루를 한 편의 일기로 정리해 드리는 기능이에요.
          따로 일기를 쓰지 않아도, 일지만 꾸준히 남겨 두시면 그날의 이야기를 다시 읽어 보실 수 있어요.
        </p>
        <ol>
          <li><b>먼저 일지를 써 주세요.</b> 어떤 일지든 하나 이상 쓰시면 그 날짜가 아래 목록에 나타나요.</li>
          <li><b>날짜를 고르고 [이 날 일기 만들기]를 눌러 주세요.</b> 그날 쓴 일지만으로 일기와 '오늘의 핵심 사건'을 만들어 드려요.</li>
          <li><b>지난 일기와 타임라인에서 다시 볼 수 있어요.</b> 자기소개서나 면접을 준비하실 때, 그동안 해 온 일을 한눈에 돌아보시기 좋아요.</li>
        </ol>
        <p className="dd-intro-note">
          일지에 없는 내용은 지어내지 않아요. 만든 일기는 본인만 볼 수 있고, 선생님께도 보이지 않아요.
          AI 는 [이 날 일기 만들기]를 누르실 때만 쓰여요.
        </p>
      </details>
      <div className="dd-tabs" role="tablist" aria-label="하루 일기 보기">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={`dd-tab${tab === k ? " on" : ""}`}
            onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {tab === "today" && <TodayTab />}
      {tab === "past" && <PastTab />}
      {tab === "timeline" && <TimelineTab />}
    </div>
  );
}

/* ── 오늘 하루 돌아보기 ── */
function TodayTab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState("");
  const [diary, setDiary] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => api.diaryDays(30).then((d) => {
    setData(d);
    setSel((s) => s || d.days[0]?.date || "");
  }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const day = data?.days.find((x) => x.date === sel);
  useEffect(() => {
    setDiary(null); setMsg(null);
    if (day?.diary) api.dailyDiary(day.diary.id).then(setDiary).catch((e) => setMsg({ type: "error", text: e.message }));
  }, [sel, day?.diary?.id]);

  const make = async () => {
    setBusy(true); setMsg(null);
    try {
      const d = await api.makeDailyDiary(sel);
      setDiary(d);
      if (d.warnings?.length) setMsg({ type: "warn", text: d.warnings.join(" ") });
      load();
    } catch (e) { setMsg({ type: "error", text: e.message }); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!confirm("이 일기를 지울까요? 근거가 된 일지는 그대로 남아요.")) return;
    try { await api.deleteDailyDiary(diary.id); setDiary(null); load(); } catch (e) { setMsg({ type: "error", text: e.message }); }
  };

  if (error) return <div className="notice notice-error">{error}</div>;
  if (!data) return <p className="meta">불러오는 중…</p>;
  if (!data.days.length) {
    return (
      // 스타일 없던 .empty-state 대신 안내 조각(첫 이용자 UX 2026-12)
      <EmptyGuide title="최근 30일 동안 쓴 일지가 없어요"
        desc="하루 일기는 그날 쓴 일지로 만들어요. 일지를 쓰면 그 날짜가 여기에 나타나요."
        action={{ to: "/journals?new=1", label: "오늘 일지 쓰기" }} />
    );
  }
  const canMake = data.enabled && data.ai_left > 0;

  return (
    <div className="dd-today">
      <aside className="dd-days" aria-label="일지를 쓴 날">
        {data.days.map((d) => (
          <button key={d.date} type="button" className={`dd-day${d.date === sel ? " on" : ""}`} aria-pressed={d.date === sel}
            onClick={() => setSel(d.date)}>
            <b>{dateLabel(d.date)}</b>
            <span>{d.kinds.join(" · ")} {d.count}편</span>
            <span className={`dd-state${d.diary ? (d.diary.outdated ? " warn" : " ok") : ""}`}>
              {d.diary ? (d.diary.outdated ? "일지가 바뀜" : "일기 있음") : "일기 없음"}
            </span>
          </button>
        ))}
      </aside>

      <section className="dd-main" aria-live="polite">
        {day && (
          <div className="dd-sources">
            <span className="meta">이 날 쓴 일지</span>
            <ul>{day.titles.map((t) => <li key={t}>{t}</li>)}</ul>
          </div>
        )}
        {msg && <div className={`notice ${msg.type === "error" ? "notice-error" : ""}`} style={{ fontSize: 13 }}>{msg.text}</div>}
        {diary ? (
          <>
            {diary.outdated && (
              <div className="notice" style={{ fontSize: 13 }}>
                일기를 만든 뒤 이 날 일지가 바뀌었어요.{" "}
                <button type="button" className="btn btn-sm" disabled={!canMake || busy} onClick={make}>
                  {busy ? "다시 만드는 중…" : "다시 만들기"}
                </button>
              </div>
            )}
            <DiaryCard diary={diary} onDelete={remove} />
          </>
        ) : day && (
          <div className="dd-make">
            <p>{dateLabel(day.date)}에 쓴 일지 {day.count}편으로 일기를 만들어 볼까요?</p>
            <button type="button" className="btn btn-primary" disabled={!canMake || busy} onClick={make}>
              {busy ? <><span className="spinner" aria-hidden="true" /> 일기 쓰는 중…</> : "이 날 일기 만들기"}
            </button>
            <p className="fg-small">
              {!data.enabled ? "AI 도우미가 지금은 꺼져 있어 일기를 만들 수 없어요. 만들어 둔 일기는 볼 수 있어요."
                : data.ai_left <= 0 ? "오늘 AI 작성 도움 횟수를 다 썼어요. 내일 다시 만들 수 있어요."
                  : `일지가 국외(미국) AI 서비스로 전송돼요. 이름·학교·전화번호는 가려서 보내요. 오늘 ${data.ai_left}번 더 만들 수 있어요.`}
            </p>
          </div>
        )}
      </section>
    </div>
  );
}

/* ── 지난 일기 ── */
function PastTab() {
  const [list, setList] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const load = () => api.dailyDiaries().then(setList).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  const show = (id) => api.dailyDiary(id).then(setOpen).catch((e) => setError(e.message));
  const remove = async () => {
    if (!confirm("이 일기를 지울까요? 근거가 된 일지는 그대로 남아요.")) return;
    try { await api.deleteDailyDiary(open.id); setOpen(null); load(); } catch (e) { setError(e.message); }
  };

  if (error) return <div className="notice notice-error">{error}</div>;
  if (!list) return <p className="meta">불러오는 중…</p>;
  if (open) {
    return (
      <div>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(null)}>← 지난 일기 목록</button>
        <DiaryCard diary={open} onDelete={remove} />
      </div>
    );
  }
  if (!list.items.length) {
    // 빈 목록에 다음 할 일(첫 이용자 UX 2026-12)
    return (
      <EmptyGuide title="아직 만든 일기가 없어요"
        desc="'오늘 하루 돌아보기'에서 일지를 쓴 날짜를 골라 [이 날 일기 만들기]를 누르세요. 쓴 일지가 없으면 먼저 일지를 써요."
        action={{ to: "/journals?new=1", label: "오늘 일지 쓰기" }}
        secondary={{ to: "/my-diary", label: "오늘 하루 돌아보기" }} />
    );
  }
  return (
    <ul className="dd-list">
      {list.items.map((d) => (
        <li key={d.id}>
          <button type="button" className="dd-list-item" onClick={() => show(d.id)}>
            <span className="dd-list-date">{dateLabel(d.date, true)}{d.weather ? ` · ${d.weather}` : ""}</span>
            <b>{d.title || "제목 없는 하루"}</b>
            <span className="dd-list-excerpt">{d.excerpt}{d.excerpt.length >= 80 ? "…" : ""}</span>
            {d.outdated && <span className="dd-state warn">일지가 바뀜</span>}
          </button>
        </li>
      ))}
    </ul>
  );
}

/* ── 타임라인 ── */
function TimelineTab() {
  const [months, setMonths] = useState(3);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { setData(null); api.diaryTimeline(months).then(setData).catch((e) => setError(e.message)); }, [months]);

  if (error) return <div className="notice notice-error">{error}</div>;
  if (!data) return <p className="meta">불러오는 중…</p>;
  const groups = [];
  for (const d of data.days) {
    const ym = d.date.slice(0, 7);
    if (!groups.length || groups[groups.length - 1].ym !== ym) groups.push({ ym, days: [] });
    groups[groups.length - 1].days.push(d);
  }
  return (
    <div>
      <div className="row" style={{ gap: 8, marginBottom: 12 }}>
        <span className="meta">기간</span>
        <select className="select" style={{ width: "auto" }} value={months} onChange={(e) => setMonths(Number(e.target.value))}
          aria-label="타임라인 기간">
          <option value={1}>최근 1개월</option><option value={3}>최근 3개월</option>
          <option value={6}>최근 6개월</option><option value={12}>최근 1년</option>
        </select>
      </div>
      {!groups.length && <p className="meta">이 기간에 만든 일기가 없어요. 일기를 만들면 그날의 핵심 사건이 여기에 모여요.</p>}
      {groups.map((g) => (
        <section key={g.ym} className="dd-tl-month" aria-label={`${g.ym.slice(0, 4)}년 ${Number(g.ym.slice(5))}월`}>
          <h3>{g.ym.slice(0, 4)}년 {Number(g.ym.slice(5))}월</h3>
          <ol className="dd-tl">
            {g.days.map((d) => (
              <li key={d.date} className="dd-tl-day">
                <span className="dd-tl-dot" aria-hidden="true" />
                <div className="dd-tl-date">{dateLabel(d.date)}{d.title ? ` · ${d.title}` : ""}</div>
                <ul className="dd-tl-events">
                  {d.events.length === 0 && <li className="meta">핵심 사건이 없어요</li>}
                  {d.events.map((e, i) => (
                    <li key={i}>
                      {e.kind && <span className={`dd-kind${e.kind === "수업일지" ? " lesson" : ""}`}>{e.kind === "수업일지" ? "수업" : "생활"}</span>}
                      {e.journal_id ? <Link to={`/journals/${e.journal_id}`}>{e.text}</Link> : <span>{e.text}</span>}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}

/* ── 일기 한 편 ── */
function DiaryCard({ diary, onDelete }) {
  return (
    <article className="dd-card">
      <header className="dd-card-head">
        <span>{dateLabel(diary.date, true)}</span>
        {diary.weather && <span className="dd-weather">날씨 {diary.weather}</span>}
      </header>
      <h2 className="dd-card-title">{diary.title || "오늘 하루"}</h2>
      <p className="dd-card-body">{diary.body}</p>
      {diary.events.length > 0 && (
        <div className="dd-card-events">
          <span className="meta">오늘의 핵심 사건</span>
          <ul>
            {diary.events.map((e, i) => (
              <li key={i}>{e.journal_id ? <Link to={`/journals/${e.journal_id}`}>{e.text}</Link> : e.text}</li>
            ))}
          </ul>
        </div>
      )}
      <footer className="dd-card-foot">
        <span className="fg-small">내 일지로 AI 가 엮은 일기예요. 나만 볼 수 있어요. 일지와 다른 내용이 있으면 일지를 믿어 주세요.</span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onDelete}>일기 지우기</button>
      </footer>
    </article>
  );
}
