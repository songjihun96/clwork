// 우리동네 직업계고 전국·지역 익명 게시판(2026-11-29). 기록해 게시판(frontend-journal/src/pages/Community.jsx)과
// 같은 화면: 게시판 홈 → 게시판 → 글 3단, 모아 보기(내 글·댓글 단 글·스크랩·HOT·BEST).
// 전국 4개 + 우리 지역 4개. 지역 = 현재 위치의 시·도(사용자 결정 2026-11-29: 계정에 저장하지 않음).
// '현재 위치로 확인'을 누르면 브라우저가 위치를 묻고, 서버가 시·도만 알아내 확인표를 준다(api.js setBoardRegion).
// 서버: backend/app/board.py
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, clearBoardRegion, getBoardRegion, setBoardRegion } from "../api";
import "../board.css";

// 서버 시각은 UTC(끝에 Z 없음). 1시간 안은 'n분 전', 오늘은 시:분, 올해는 월/일, 그 밖엔 날짜.
export function when(s) {
  if (!s) return "";
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`);
  const now = new Date();
  const mins = Math.floor((now - d) / 60000);
  if (mins < 1) return "방금";
  if (mins < 60) return `${mins}분 전`;
  const p = (n) => String(n).padStart(2, "0");
  if (d.toDateString() === now.toDateString()) return `${p(d.getHours())}:${p(d.getMinutes())}`;
  if (d.getFullYear() === now.getFullYear()) return `${p(d.getMonth() + 1)}/${p(d.getDate())}`;
  return `${String(d.getFullYear()).slice(2)}/${p(d.getMonth() + 1)}/${p(d.getDate())}`;
}

// 다른 화면(머리 메뉴 배지)에 알림 수가 바뀌었다고 알린다.
export const refreshBoardBadge = () => window.dispatchEvent(new Event("board:refresh"));

// ── 작은 아이콘(선 그림) ───────────────────────────────────────
const Svg = ({ children, size = 16, fill = "none", ...rest }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={fill} stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>{children}</svg>
);
const IHeart = ({ on, ...p }) => <Svg fill={on ? "currentColor" : "none"} {...p}><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8z" /></Svg>;
const IBubble = (p) => <Svg {...p}><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.6A8 8 0 1 1 21 12z" /></Svg>;
const IStar = ({ on, ...p }) => <Svg fill={on ? "currentColor" : "none"} {...p}><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z" /></Svg>;
const IBell = (p) => <Svg {...p}><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.7 21a2 2 0 0 1-3.4 0" /></Svg>;
const ISearch = (p) => <Svg {...p}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></Svg>;
const IGear = (p) => <Svg {...p}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></Svg>;
const IPen = (p) => <Svg {...p}><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4z" /></Svg>;
const IBack = (p) => <Svg {...p}><path d="m15 18-6-6 6-6" /></Svg>;
const INext = (p) => <Svg {...p}><path d="m9 18 6-6-6-6" /></Svg>;
const IReply = (p) => <Svg {...p}><path d="M9 14 4 9l5-5" /><path d="M20 20v-7a4 4 0 0 0-4-4H4" /></Svg>;
const ISend = (p) => <Svg {...p}><path d="m22 2-7 20-4-9-9-4z" /><path d="M22 2 11 13" /></Svg>;
const IFire = (p) => <Svg {...p}><path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.4-.5-2-1-3-1.1-2.1-.2-4 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.2.4-2.3 1-3.3.3 1.6 1.4 2.8 2.5 2.8z" /></Svg>;
const IAward = (p) => <Svg {...p}><circle cx="12" cy="8" r="6" /><path d="M15.5 13 17 22l-5-3-5 3 1.5-9" /></Svg>;
const IDoc = (p) => <Svg {...p}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6M8 13h8M8 17h5" /></Svg>;

const Avatar = ({ small }) => (
  <span className={`cm-avatar${small ? " sm" : ""}`} aria-hidden="true">
    <svg viewBox="0 0 24 24" width="100%" height="100%"><circle cx="12" cy="9" r="4" fill="currentColor" /><path d="M4 21c1.2-4 4.3-6 8-6s6.8 2 8 6" fill="currentColor" /></svg>
  </span>
);

function Counts({ like, comment, scrap, liked }) {
  return (
    <span className="cm-counts">
      {like ? <span className={`cm-c-like${liked ? " on" : ""}`}><IHeart size={13} on={liked} />{like}</span> : null}
      {comment ? <span className="cm-c-cmt"><IBubble size={13} />{comment}</span> : null}
      {scrap ? <span className="cm-c-scrap"><IStar size={13} />{scrap}</span> : null}
    </span>
  );
}

function useFlash() {
  const [msg, setMsg] = useState(null);
  const timer = useRef(0);
  const flash = useCallback((text, type = "ok") => {
    setMsg({ text, type });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setMsg(null), 3500);
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  const view = msg ? <div className={`notice notice-${msg.type} cm-flash`} role="status">{msg.text}</div> : null;
  return [flash, view];
}

function AnonNote({ text }) {
  return <p className="cm-anon"><span aria-hidden="true">🔒</span> {text}</p>;
}

// 게시판을 쓸 수 없을 때(공개 전·게시판 닫음) 이유와 갈 곳
function Locked({ access }) {
  if (access.hidden) {
    return (
      <div className="wrap page cm-page cm-narrow">
        <div className="cm-card" style={{ padding: 24, textAlign: "center" }}>
          <p style={{ margin: "0 0 12px" }}>{access.reason}</p>
          <Link className="btn btn-ghost" to="/">홈으로</Link>
        </div>
      </div>
    );
  }
  return (
    <div className="wrap page cm-page">
      <span className="label">우리동네 직업계고 게시판</span>
      <h1>전국·지역 게시판</h1>
      <div className="panel" style={{ marginTop: 16 }}>
        <p style={{ margin: 0, lineHeight: 1.7 }}>{access.reason}</p>
      </div>
    </div>
  );
}

function Sheet({ title, sub, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="saved-backdrop" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cm-sheet" role="dialog" aria-modal="true" aria-label={title}>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <button type="button" className="btn btn-sm btn-ghost" onClick={onClose} aria-label="닫기">닫기</button>
        </div>
        {sub ? <p className="meta" style={{ margin: "0 0 12px", fontSize: 13 }}>{sub}</p> : null}
        {children}
      </div>
    </div>
  );
}

function Alerts({ onClose }) {
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  useEffect(() => {
    api.boardAlerts().then(setRows).catch(() => setRows([]));
    api.readBoardAlerts().then(refreshBoardBadge).catch(() => {});
  }, []);
  return (
    <Sheet title="알림" sub="내 글·댓글에 달린 댓글" onClose={onClose}>
      {!rows ? <p className="meta">불러오는 중…</p> : rows.length === 0 ? <p className="meta">아직 알림이 없어요.</p> : (
        <div className="cm-alerts">
          {rows.map((a) => (
            <button type="button" key={a.id} className={`cm-alert${a.read ? "" : " new"}`}
              onClick={() => { onClose(); navigate(`/board/${a.post_id}`); }}>
              <span className="cm-alert-ico"><IBubble size={15} /></span>
              <span><span>{a.text}</span><span className="meta">{when(a.created_at)}</span></span>
            </button>
          ))}
        </div>
      )}
    </Sheet>
  );
}

// 내 설정: 차단 풀기, 지역 확인 지우기
function Settings({ b, setB, onClose, flash }) {
  return (
    <Sheet title="게시판 설정" onClose={onClose}>
      <div className="cm-set-row">
        <div><b>우리 지역</b><div className="meta" style={{ fontSize: 13 }}>{b.region ? `지금 ${b.region}(으)로 확인돼 있어요. 위치(좌표)는 저장하지 않았어요.` : "현재 위치를 확인하지 않았어요. 전국 게시판만 보여요."}</div></div>
        {b.region ? (
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => {
            clearBoardRegion(); window.location.reload();
          }}>지역 확인 지우기</button>
        ) : null}
      </div>
      <div className="cm-set-row">
        <div><b>차단한 사람</b><div className="meta" style={{ fontSize: 13 }}>{b.blocked ? `${b.blocked}명 — 이 사람들의 글과 댓글이 보이지 않아요.` : "차단한 사람이 없어요."}</div></div>
        {b.blocked ? (
          <button type="button" className="btn btn-sm btn-ghost" onClick={async () => {
            if (!window.confirm("차단한 사람을 모두 풀까요? 그 사람들의 글과 댓글이 다시 보여요.")) return;
            try { await api.clearBoardBlocks(); setB({ ...b, blocked: 0 }); flash("차단을 모두 풀었어요."); }
            catch (e) { flash(e.message, "error"); }
          }}>모두 풀기</button>
        ) : null}
      </div>
      <p className="meta" style={{ fontSize: 13, lineHeight: 1.7, margin: "12px 0 0" }}>
        욕설·따돌림·개인정보(이름·전화번호·학교·사진) 올리기는 안 돼요. 신고가 3번 쌓이면 자동으로 숨겨지고 우리동네 직업계고 운영자가 확인해요.
      </p>
    </Sheet>
  );
}

function useBoards() {
  const [b, setB] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.boardBoards().then(setB).catch((e) => setErr(e.message)); }, []);
  return [b, setB, err];
}

// 우리 지역 = 지금 있는 곳의 시·도. 누를 때만 브라우저가 위치를 묻는다(들어오자마자 묻지 않는다).
function LocationCard({ b, notice }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const pass = getBoardRegion();
  const locate = () => {
    if (!navigator.geolocation) { setErr("이 브라우저는 현재 위치를 지원하지 않아요. 전국 게시판은 그대로 쓸 수 있어요."); return; }
    setBusy(true); setErr("");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const r = await api.boardLocate(pos.coords.latitude, pos.coords.longitude);
          setBoardRegion(r);
          window.location.reload();
        } catch (e) { setErr(e.message); setBusy(false); }
      },
      (e) => {
        setErr(e.code === 1
          ? "위치 권한을 허용하지 않았어요. 브라우저 주소창의 위치 설정에서 허용하면 우리 지역 게시판을 쓸 수 있어요."
          : "현재 위치를 가져오지 못했어요. 잠시 뒤에 다시 해 주세요.");
        setBusy(false);
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 },
    );
  };
  const until = pass?.expires_at ? new Date(pass.expires_at) : null;
  const hhmm = until ? `${String(until.getHours()).padStart(2, "0")}:${String(until.getMinutes()).padStart(2, "0")}` : "";
  const denied = err && err.startsWith("위치 권한");

  // 확인을 마친 뒤: 지금 지역과 언제까지인지만 짧게(2026-11-30 사용자 요청으로 눈에 띄게).
  if (b.region) {
    return (
      <div className="cm-loc cm-loc-on" role="region" aria-label="우리 지역 확인">
        <span className="cm-loc-ic" aria-hidden="true">📍</span>
        <div style={{ flex: "1 1 280px", minWidth: 0 }}>
          <b className="cm-loc-title">지금 위치: {b.region}</b>
          <div className="meta">
            {hhmm ? `${hhmm}까지 ` : ""}{b.region} 지역 게시판 4개(자유, 자격증·공부, 진로·취업, 정보)를 보고 쓸 수 있어요.
            시간이 지나거나 이 창을 닫으면 다시 확인해요. 다른 지역으로 옮겼다면 「위치 다시 확인」을 눌러 주세요.
          </div>
          {err ? <div className="notice notice-error" style={{ marginTop: 8 }}>{err}</div> : null}
        </div>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={locate}>
          {busy ? "확인 중…" : "위치 다시 확인"}
        </button>
      </div>
    );
  }

  // 확인 전: 무엇이 열리는지, 무엇을 묻는지, 무엇을 저장하지 않는지를 한눈에.
  return (
    <section className="cm-loc cm-loc-off" role="region" aria-label="우리 지역 게시판 열기">
      <div className="cm-loc-head">
        <span className="cm-loc-ic" aria-hidden="true">📍</span>
        <div style={{ flex: "1 1 260px", minWidth: 0 }}>
          <b className="cm-loc-title">우리 지역 게시판을 열려면 현재 위치를 확인해 주세요</b>
          <div className="meta">같은 시·도에 있는 학생끼리만 보는 게시판 4개(자유, 자격증·공부, 진로·취업, 정보)가 열려요.</div>
        </div>
        <button type="button" className="btn" disabled={busy} onClick={locate}>
          {busy ? "확인 중…" : "📍 현재 위치로 확인"}
        </button>
      </div>
      <ol className="cm-loc-steps">
        <li><b>버튼을 누르면</b> 브라우저가 「위치 정보를 사용하도록 허용할까요?」라고 물어요. <b>허용</b>을 눌러 주세요.</li>
        <li><b>지금 있는 곳의 시·도</b>(예: 경기, 부산)만 알아내요. 동네·주소까지는 보지 않아요.</li>
        <li><b>그 시·도 게시판이 열려요.</b> 같은 시·도에 있는 학생만 글을 볼 수 있어요.</li>
      </ol>
      <ul className="cm-loc-facts">
        <li>🔒 위치(좌표)는 시·도를 알아내는 데만 쓰고 <b>저장하지 않아요.</b> 다른 학생에게도 보이지 않아요.</li>
        <li>⏱ 확인한 지역은 <b>6시간</b> 동안 유지돼요. 시간이 지나거나 이 창을 닫으면 다시 확인해요.</li>
        <li>🏫 학교·집 주소가 아니라 <b>지금 있는 곳</b> 기준이에요. 다른 지역에 가면 그 지역 게시판이 열려요.</li>
        <li>🌏 허용하지 않아도 <b>전국 게시판</b>은 그대로 쓸 수 있어요.</li>
      </ul>
      {err ? (
        <div className="notice notice-error" style={{ marginTop: 10 }}>
          {err}
          {denied && (
            <div style={{ marginTop: 6, fontSize: 12.5, lineHeight: 1.7 }}>
              · PC: 주소창 왼쪽 자물쇠(또는 설정) 아이콘 → 위치 → 허용 → 이 화면 새로고침<br />
              · 휴대폰: 설정 → 사용하는 브라우저(크롬·사파리·삼성 인터넷) → 위치 → 허용 → 다시 누르기
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}

// 게시판 머리: 제목과 검색·알림·설정 아이콘
function TopBar({ b, setB, flash, title, sub, back }) {
  const [alerts, setAlerts] = useState(false);
  const [settings, setSettings] = useState(false);
  return (
    <>
      <header className="cm-top">
        <div className="cm-top-title">
          {back ? <Link className="cm-icon-btn" to={back.to} aria-label={back.label}><IBack size={20} /></Link> : null}
          <div style={{ minWidth: 0 }}>
            <h1>{title}</h1>
            {sub ? <p>{sub}</p> : null}
          </div>
        </div>
        <div className="cm-top-actions">
          <Link className="cm-icon-btn" to="/board/b/all" aria-label="전체 검색"><ISearch size={20} /></Link>
          <button type="button" className="cm-icon-btn" aria-label={`알림${b.unread ? ` ${b.unread}개` : ""}`} onClick={() => setAlerts(true)}>
            <IBell size={20} />{b.unread ? <span className="cm-dot">{b.unread > 9 ? "9+" : b.unread}</span> : null}
          </button>
          <button type="button" className="cm-icon-btn" aria-label="게시판 설정" onClick={() => setSettings(true)}><IGear size={20} /></button>
        </div>
      </header>
      {b.access?.preview ? (
        <p className="cm-paid-soon">미리 보기 중이에요. 관리자가 공개하기 전까지 다른 학생에게는 게시판이 보이지 않아요.</p>
      ) : null}
      {alerts ? <Alerts onClose={() => { setAlerts(false); setB((x) => ({ ...x, unread: 0 })); }} /> : null}
      {settings ? <Settings b={b} setB={setB} flash={flash} onClose={() => setSettings(false)} /> : null}
    </>
  );
}

const VIEW_ICON = { mine: IDoc, commented: IBubble, scrap: IStar, hot: IFire, best: IAward };
// 카드 제목 옆 이모지(게시판마다)
const BOARD_EMOJI = {
  "nation-free": "💬", "nation-cert": "📘", "nation-career": "💼", "nation-info": "📌",
  "region-free": "🏠", "region-cert": "📗", "region-career": "🧰", "region-info": "📍",
};
const PERIODS = [["live", "실시간"], ["day", "일간"], ["week", "주간"], ["month", "월간"]];

// 알약 모양 탭(말머리·기간)
function Pills({ items, value, onChange, label }) {
  return (
    <div className="cm-pills" role="tablist" aria-label={label}>
      {items.map(([k, name]) => (
        <button key={k || "all"} type="button" role="tab" aria-selected={value === k}
          className={`cm-pill${value === k ? " on" : ""}`} onClick={() => onChange(k)}>{name}</button>
      ))}
    </div>
  );
}

// 카드 머리: 주황 제목 + 이모지 + 회색 한 줄 설명(+ 더 보기 꺾쇠)
function CardHead({ title, emoji, sub, to }) {
  const inner = (
    <>
      <span className="cm-ch-text">
        <b>{title}{emoji ? <span className="cm-ch-emoji" aria-hidden="true"> {emoji}</span> : null}</b>
        {sub ? <small>{sub}</small> : null}
      </span>
      {to ? <INext size={18} /> : null}
    </>
  );
  return to ? <Link className="cm-ch" to={to}>{inner}</Link> : <div className="cm-ch">{inner}</div>;
}

// 기간별 인기 글 순위(실시간·일간·주간·월간)
function Ranking() {
  const [period, setPeriod] = useState("live");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    let alive = true;
    setRows(null);
    api.boardRanking(period).then((d) => alive && setRows(d.items)).catch(() => alive && setRows([]));
    return () => { alive = false; };
  }, [period]);
  return (
    <section className="cm-side-card">
      <CardHead title="실시간 인기 글" emoji="🔥" sub="공감·댓글·조회를 모아 매긴 순위예요" />
      <Pills items={PERIODS} value={period} onChange={setPeriod} label="인기 글 기간" />
      {!rows ? <p className="meta">불러오는 중…</p> : !rows.length ? (
        <p className="cm-board-empty">이 기간에 뜬 글이 아직 없어요.</p>
      ) : (
        <ol className="cm-rank">
          {rows.map((p, i) => (
            <li key={p.id}>
              <Link to={`/board/${p.id}`}>
                <span className={`cm-rank-no${i < 3 ? " top" : ""}`}>{i + 1}</span>
                <span className="cm-rank-main">
                  <b>{p.title}</b>
                  <span className="cm-rank-meta">{p.board_short} · 조회 {p.view_count}</span>
                </span>
                <Counts like={p.like_count} comment={p.comment_count} liked={p.liked} />
              </Link>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

// ── 게시판 홈 ─────────────────────────────────────────────────
export default function Board() {
  const navigate = useNavigate();
  const [b, setB, err] = useBoards();
  const [home, setHome] = useState(null);
  const [homeErr, setHomeErr] = useState("");
  const [q, setQ] = useState("");
  const [flash, flashView] = useFlash();
  const ok = b?.access?.ok;

  useEffect(() => {
    if (ok) api.boardHome().then(setHome).catch((e) => setHomeErr(e.message));
  }, [ok]);

  if (err) return <div className="wrap page"><div className="notice notice-error">{err}</div></div>;
  if (!b) return <div className="wrap page"><p>불러오는 중…</p></div>;
  if (!ok) return <Locked access={b.access} />;

  const latest = Object.fromEntries((home?.boards || []).map((x) => [x.key, x.items]));
  const quick = b.views.filter((v) => VIEW_ICON[v.key]);

  return (
    <div className="wrap page cm-page">
      <TopBar b={b} setB={setB} flash={flash} title="학생 게시판"
        sub={b.region ? `전국 학생 · 우리 지역 ${b.region}` : "전국 학생과 익명으로"} />
      {flashView}
      <LocationCard b={b} notice={b.location_notice} />

      <form className="cm-searchbar" role="search" onSubmit={(e) => {
        e.preventDefault();
        if (q.trim()) navigate(`/board/b/all?q=${encodeURIComponent(q.trim())}`);
      }}>
        <ISearch size={18} />
        <input type="search" aria-label="전체 게시판에서 검색" placeholder="전체 게시판의 글을 검색해 보세요"
          value={q} onChange={(e) => setQ(e.target.value)} />
      </form>

      <nav className="cm-quick" aria-label="모아 보기">
        {quick.map((v) => {
          const Ico = VIEW_ICON[v.key];
          return (
            <Link key={v.key} to={`/board/b/${v.key}`} className={`cm-quick-item q-${v.key}`}>
              <span className="cm-quick-ico"><Ico size={20} /></span>{v.name.replace(" 게시판", "")}
            </Link>
          );
        })}
      </nav>

      <div className="cm-home">
        <div className="cm-home-main">
          {homeErr ? <div className="notice notice-error">{homeErr}</div> : null}
          {b.groups.map((g) => (
            <section key={g.key} className="cm-group">
              <h2 className="cm-group-title">{g.name}</h2>
              <div className="cm-board-grid">
                {g.boards.map((bd) => (
                  <div className="cm-board-card" key={bd.key}>
                    <CardHead title={bd.name} emoji={BOARD_EMOJI[bd.key]} sub={bd.desc} to={`/board/b/${bd.key}`} />
                    <ul className="cm-board-latest">
                      {!home ? <li className="meta">불러오는 중…</li>
                        : !(latest[bd.key] || []).length ? <li className="cm-board-empty">첫 글을 남겨 보세요</li>
                          : latest[bd.key].map((p) => (
                            <li key={p.id}>
                              <Link to={`/board/${p.id}`}>
                                <span className="cm-latest-title">{p.title}</span>
                                {p.comment_count ? <span className="cm-latest-cmt">[{p.comment_count}]</span> : null}
                              </Link>
                              <time>{when(p.created_at)}</time>
                            </li>
                          ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          ))}
          <div className="cm-all-wrap">
            <Link className="cm-all-btn" to="/board/b/all">전체 글 보기 <INext size={15} /></Link>
          </div>
        </div>

        <aside className="cm-home-side">
          <Ranking />
          <section className="cm-side-card">
            <CardHead title="HOT 게시물" emoji="💯" sub={`공감 ${b.hot_likes}개를 넘은 글`} to="/board/b/hot" />
            {!home ? <p className="meta">불러오는 중…</p> : !home.hot.length ? <p className="cm-board-empty">공감 {b.hot_likes}개를 넘은 글이 여기에 모여요.</p> : (
              <ul className="cm-board-latest">
                {home.hot.map((p) => (
                  <li key={p.id}>
                    <Link to={`/board/${p.id}`}><span className="cm-latest-title">{p.title}</span></Link>
                    <span className="cm-c-like"><IHeart size={12} />{p.like_count}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="cm-side-card">
            <CardHead title="BEST 게시판" emoji="🏆" sub="최근 30일 공감을 가장 많이 받은 글" to="/board/b/best" />
          </section>
          <AnonNote text={b.notice} />
        </aside>
      </div>
    </div>
  );
}

// ── 게시판 글 목록 ─────────────────────────────────────────────
export function BoardList() {
  const { board } = useParams();
  const [params, setParams] = useSearchParams();
  const query = params.get("q") || "";
  const [b, setB, err] = useBoards();
  const [q, setQ] = useState(query);
  const [page, setPage] = useState(1);
  const [items, setItems] = useState([]);
  const [meta, setMeta] = useState({ total: 0, pages: 1, loading: true, error: "", board: null });
  const [writing, setWriting] = useState(false);
  const [searching, setSearching] = useState(!!query || board === "all");
  const [tag, setTag] = useState("");
  const [flash, flashView] = useFlash();
  const ok = b?.access?.ok;

  useEffect(() => { setPage(1); setQ(query); setWriting(false); setSearching(!!query || board === "all"); }, [board, query]);
  useEffect(() => { setTag(""); }, [board]);
  useEffect(() => { setPage(1); }, [tag]);
  const load = useCallback((pg) => {
    let alive = true;
    setMeta((m) => ({ ...m, loading: true, error: "" }));
    api.boardPosts({ board, q: query, tag, page: pg })
      .then((d) => {
        if (!alive) return;
        setItems((old) => (pg === 1 ? d.items : [...old, ...d.items]));
        setMeta({ total: d.total, pages: d.pages, loading: false, error: "", board: d.board });
      })
      .catch((e) => alive && setMeta((m) => ({ ...m, loading: false, error: e.message })));
    return () => { alive = false; };
  }, [board, query, tag]);
  useEffect(() => (ok ? load(page) : undefined), [ok, load, page]);

  if (err) return <div className="wrap page"><div className="notice notice-error">{err}</div></div>;
  if (!b) return <div className="wrap page"><p>불러오는 중…</p></div>;
  if (!ok) return <Locked access={b.access} />;

  const bd = meta.board;
  const virtual = bd && !bd.writable;
  return (
    <div className="wrap page cm-page cm-narrow">
      <TopBar b={b} setB={setB} flash={flash} title={bd?.name || "게시판"} sub={bd?.desc}
        back={{ to: "/board", label: "게시판 홈으로" }} />
      {flashView}

      {searching ? (
        <form className="cm-searchbar" role="search" onSubmit={(e) => {
          e.preventDefault();
          const v = q.trim();
          setParams(v ? { q: v } : {});
        }}>
          <ISearch size={18} />
          <input type="search" aria-label="글 검색" autoFocus={board === "all"}
            placeholder={board === "all" ? "전체 게시판에서 찾을 낱말" : `${bd?.name || "이 게시판"}에서 검색`}
            value={q} onChange={(e) => setQ(e.target.value)} />
          {query ? <button type="button" className="cm-link" onClick={() => { setQ(""); setParams({}); }}>지우기</button> : null}
        </form>
      ) : null}

      {bd?.writable ? (
        writing ? (
          <div className="cm-card">
            <PostForm board={bd.name} notice={b.notice} cat={bd.category} tags={b.tags} onCancel={() => setWriting(false)}
              onSubmit={async (f) => {
                await api.createBoardPost({ scope: bd.scope, category: bd.category, ...f });
                setWriting(false); flash("글을 올렸어요.");
                if (page === 1) load(1); else setPage(1);
              }} />
          </div>
        ) : (
          <div className="cm-write-row">
            <button type="button" className="cm-write-open" onClick={() => setWriting(true)}>
              <IPen size={16} /> 새 글을 써 보세요
            </button>
            {!searching ? <button type="button" className="cm-icon-btn" aria-label="이 게시판에서 검색" onClick={() => setSearching(true)}><ISearch size={19} /></button> : null}
          </div>
        )
      ) : null}

      <Pills items={[["", "전체"], ...(b.tags || []).map((t) => [t.key, t.name])]} value={tag} onChange={setTag} label="말머리" />

      <section className="cm-card cm-list">
        {meta.error ? <p className="meta" style={{ padding: 16 }}>{meta.error}</p> : !items.length && !meta.loading ? (
          <p className="cm-empty">
            {query ? "찾는 글이 없어요."
              : tag ? "이 말머리의 글이 아직 없어요."
                : board === "hot" ? `공감 ${b.hot_likes}개를 넘은 글이 아직 없어요.`
                  : board === "scrap" ? "스크랩한 글이 없어요. 글에서 ☆ 스크랩을 누르면 여기에 모여요."
                    : board === "mine" ? "아직 쓴 글이 없어요."
                      : board === "commented" ? "댓글을 단 글이 없어요."
                        : "아직 글이 없어요. 첫 글을 남겨 보세요!"}
          </p>
        ) : (
          items.map((p) => (
            <Link className="cm-row" to={`/board/${p.id}`} key={p.id}>
              <span className="cm-row-title">
                {p.hot && board !== "hot" ? <span className="cm-hot">HOT</span> : null}
                {p.hidden ? <span className="badge badge-danger">신고로 숨겨짐</span> : null}
                <b>{p.title}</b>
              </span>
              <span className="cm-row-body">{p.preview}</span>
              <span className="cm-row-foot">
                <span className="cm-row-meta">
                  {virtual ? <span className="cm-chip">{p.board_short}</span> : null}
                  {p.tag_name ? <span className="cm-tag">{p.tag_name}</span> : null}
                  <time>{when(p.created_at)}</time><span>조회 {p.view_count}</span>{p.mine ? <span>내 글</span> : null}
                </span>
                <Counts like={p.like_count} comment={p.comment_count} liked={p.liked} />
              </span>
            </Link>
          ))
        )}
        {meta.loading ? <p className="meta" style={{ padding: "12px 16px" }}>불러오는 중이에요…</p> : null}
      </section>
      {!meta.loading && page < meta.pages ? (
        <div className="row" style={{ justifyContent: "center", marginTop: 12 }}>
          <button type="button" className="btn btn-ghost" onClick={() => setPage(page + 1)}>더 보기</button>
        </div>
      ) : null}
      {bd?.writable ? <AnonNote text={b.notice} /> : null}
    </div>
  );
}

function PostForm({ board, notice, initial, onSubmit, onCancel, cat, tags = [] }) {
  const [f, setF] = useState(initial || { title: "", body: "", tag: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const hint = {
    info: "예: 국가자격 시험 일정 정리했어요", cert: "예: 전기기능사 필기 2주 합격 후기",
    career: "예: 현장실습 면접 이렇게 준비했어요",
  }[cat] || "예: 다들 점심 뭐 먹어?";
  return (
    <form className="cm-form" onSubmit={async (e) => {
      e.preventDefault();
      if (!f.title.trim() || !f.body.trim()) { setErr("제목과 내용을 적어 주세요."); return; }
      setBusy(true); setErr("");
      try { await onSubmit({ title: f.title.trim(), body: f.body.trim(), tag: f.tag || "" }); if (!initial) setF({ title: "", body: "", tag: "" }); }
      catch (ex) { setErr(ex.message); }
      setBusy(false);
    }}>
      {tags.length ? (
        <div className="cm-form-tags">
          <span className="meta">말머리</span>
          <Pills items={[["", "없음"], ...tags.map((t) => [t.key, t.name])]} value={f.tag || ""}
            onChange={(k) => setF({ ...f, tag: k })} label="말머리 고르기" />
        </div>
      ) : null}
      <input className="cm-form-title" aria-label="제목" type="text" maxLength={100} value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })} placeholder={`제목 — ${hint}`} autoFocus={!initial} />
      <textarea className="cm-form-body" aria-label="내용" maxLength={3000} rows={7} value={f.body}
        onChange={(e) => setF({ ...f, body: e.target.value })}
        placeholder={"다른 친구를 배려해 주세요.\n이름·전화번호·학교·사진 같은 개인정보는 적지 말아 주세요."} />
      {err ? <div className="notice notice-error" style={{ margin: "8px 0" }}>{err}</div> : null}
      <div className="cm-form-foot">
        <span className="cm-anon-tag" title={notice}><span aria-hidden="true">🔒</span> {board} · 익명</span>
        <span className="row" style={{ gap: 6 }}>
          {onCancel ? <button className="btn btn-sm btn-ghost" type="button" onClick={onCancel}>취소</button> : null}
          <button className="btn btn-sm btn-primary" type="submit" disabled={busy}>{initial ? "고치기" : "올리기"}</button>
        </span>
      </div>
    </form>
  );
}

function ReportSheet({ target, reasons, onClose, onDone, flash }) {
  const [reason, setReason] = useState("abuse");
  const [alsoBlock, setAlsoBlock] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <Sheet title={target.kind === "post" ? "글 신고하기" : "댓글 신고하기"} sub="누가 신고했는지는 다른 학생이 알 수 없어요." onClose={onClose}>
      <fieldset style={{ border: 0, padding: 0, margin: "0 0 12px" }}>
        <legend className="label" style={{ marginBottom: 6 }}>신고 이유</legend>
        {reasons.map((r) => (
          <label className="row cm-radio" key={r.key}>
            <input type="radio" name="cmReason" value={r.key} checked={reason === r.key} onChange={() => setReason(r.key)} />{r.name}
          </label>
        ))}
      </fieldset>
      <label className="row cm-radio" style={{ marginBottom: 14 }}>
        <input type="checkbox" checked={alsoBlock} onChange={(e) => setAlsoBlock(e.target.checked)} />
        이 사람도 차단하기(글과 댓글이 더 이상 안 보여요)
      </label>
      <div className="row">
        <button className="btn btn-primary" type="button" disabled={busy} onClick={async () => {
          setBusy(true);
          try {
            const r = await api.reportBoard({ kind: target.kind, id: target.id, reason });
            if (alsoBlock) await api.blockBoard({ kind: target.kind, id: target.id });
            flash(alsoBlock ? "신고하고 차단했어요." : r.message);
            onDone(alsoBlock);
          } catch (e) { flash(e.message, "error"); setBusy(false); }
        }}>신고하기</button>
        <button className="btn btn-ghost" type="button" onClick={onClose}>취소</button>
      </div>
    </Sheet>
  );
}

// ── 글 보기 ───────────────────────────────────────────────────
export function BoardPost() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [b, setB, berr] = useBoards();
  const [p, setP] = useState(null);
  const [err, setErr] = useState("");
  const [comment, setComment] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [report, setReport] = useState(null);
  const [flash, flashView] = useFlash();
  const inputRef = useRef(null);

  const load = useCallback(() => {
    api.boardPost(id).then(setP).catch((e) => setErr(e.message));
  }, [id]);
  useEffect(() => { if (b?.access?.ok) load(); }, [b, load]);

  if (berr) return <div className="wrap page"><div className="notice notice-error">{berr}</div></div>;
  if (!b) return <div className="wrap page"><p>불러오는 중…</p></div>;
  if (!b.access.ok) return <Locked access={b.access} />;

  const boardLink = p ? `/board/b/${p.board_key}` : "/board";

  async function block(target) {
    if (!window.confirm("이 사람을 차단할까요? 이 사람의 글과 댓글이 내 화면에서 모두 사라져요. 누구인지는 알 수 없어요.")) return;
    try {
      const r = await api.blockBoard(target);
      if (target.kind === "post") navigate(boardLink); else { flash(r.message); load(); }
    } catch (e) { flash(e.message, "error"); }
  }

  const startReply = (c) => {
    setReplyTo(c);
    setTimeout(() => inputRef.current?.focus(), 0);
  };

  const commentView = (c, reply) => (
    <div className={`cm-cmt${reply ? " reply" : ""}${c.gone ? " gone" : ""}`} key={c.id}>
      {reply ? <span className="cm-reply-arrow" aria-hidden="true">↳</span> : null}
      <div className="cm-cmt-main">
        {c.gone ? <div className="cm-cmt-gone">{c.gone}</div> : (
          <>
            <div className="cm-cmt-head">
              <span className="cm-cmt-who">
                <Avatar small />
                <b className={c.who === "글쓴이" ? "cm-by-author" : ""}>{c.who}</b>
                {c.mine ? <span className="cm-me">나</span> : null}
                {c.hidden && c.mine ? <span className="badge badge-danger">신고로 숨겨짐</span> : null}
              </span>
              <span className="cm-cmt-tools" role="group" aria-label="댓글 메뉴">
                {!reply ? <button type="button" onClick={() => startReply(c)} aria-label="답글 달기"><IReply size={14} /><span>답글</span></button> : null}
                {!c.mine ? (
                  <button type="button" className={c.liked ? "on" : ""} aria-pressed={c.liked} aria-label="댓글 공감" onClick={async () => {
                    try { await api.likeBoardComment(c.id); load(); } catch (e) { flash(e.message, "error"); }
                  }}><IHeart size={14} on={c.liked} /><span>공감</span></button>
                ) : null}
                {c.mine ? (
                  <button type="button" onClick={async () => {
                    if (!window.confirm("댓글을 지울까요?")) return;
                    try { setP(await api.deleteBoardComment(c.id)); } catch (e) { flash(e.message, "error"); }
                  }}><span>지우기</span></button>
                ) : (
                  <>
                    <button type="button" onClick={() => setReport({ kind: "comment", id: c.id })}><span>신고</span></button>
                    <button type="button" onClick={() => block({ kind: "comment", id: c.id })}><span>차단</span></button>
                  </>
                )}
              </span>
            </div>
            <div className="cm-cmt-body">{c.body}</div>
            <div className="cm-cmt-foot">
              <time>{when(c.created_at)}</time>
              {c.like_count ? <span className="cm-c-like"><IHeart size={12} on />{c.like_count}</span> : null}
            </div>
          </>
        )}
      </div>
    </div>
  );

  return (
    <div className="wrap page cm-page cm-narrow">
      <TopBar b={b} setB={setB} flash={flash} title={p ? p.board.split(" · ").pop() : "게시판"}
        sub={p ? (p.scope === "nation" ? "전국" : `우리 지역 · ${p.region}`) : ""}
        back={{ to: boardLink, label: "게시판으로" }} />
      {flashView}
      {err ? <div className="cm-card" style={{ padding: 16 }}><p style={{ margin: 0 }}>{err}</p></div> : !p ? <p>불러오는 중…</p> : (
        <>
          <article className="cm-card cm-article">
            <div className="cm-art-head">
              <Avatar />
              <div>
                <b>{p.mine ? "익명 (내 글)" : "익명"}</b>
                <time>{when(p.created_at)}{p.edited ? " · 수정됨" : ""} · 조회 {p.view_count}</time>
              </div>
              <span className="cm-art-tools">
                {p.mine ? (
                  <>
                    {!editing ? <button type="button" onClick={() => setEditing(true)}>고치기</button> : null}
                    <button type="button" onClick={async () => {
                      if (!window.confirm("이 글을 지울까요? 지우면 되돌릴 수 없어요.")) return;
                      try { await api.deleteBoardPost(p.id); navigate(boardLink); } catch (e) { flash(e.message, "error"); }
                    }}>지우기</button>
                  </>
                ) : (
                  <>
                    <button type="button" onClick={() => setReport({ kind: "post", id: p.id })}>신고</button>
                    <button type="button" onClick={() => block({ kind: "post", id: p.id })}>차단</button>
                  </>
                )}
              </span>
            </div>
            {p.hidden ? (
              <div className="notice notice-error" style={{ margin: "12px 0 0" }}>
                신고가 쌓여 다른 학생에게는 숨겨진 글이에요. 운영자가 확인하면 다시 보이거나 지워져요.
              </div>
            ) : null}
            {editing ? (
              <PostForm board={p.board} notice={b.notice} initial={{ title: p.title, body: p.body, tag: p.tag }} cat={p.category} tags={b.tags}
                onCancel={() => setEditing(false)}
                onSubmit={async (f) => {
                  setP(await api.editBoardPost(p.id, { scope: p.scope, category: p.category, ...f }));
                  setEditing(false); flash("고쳤어요.");
                }} />
            ) : (
              <>
                <h2 className="cm-art-title">{p.tag_name ? <span className="cm-tag lg">{p.tag_name}</span> : null}{p.title}</h2>
                <div className="cm-art-body">{p.body}</div>
              </>
            )}
            <div className="cm-art-stats">
              <span className="cm-c-like"><IHeart size={14} on={p.liked} />{p.like_count}</span>
              <span className="cm-c-cmt"><IBubble size={14} />{p.comment_count}</span>
              <span className="cm-c-scrap"><IStar size={14} on={p.scrapped} />{p.scrap_count}</span>
            </div>
            <div className="cm-art-actions">
              <button type="button" className={`cm-act like${p.liked ? " on" : ""}`} disabled={p.mine} aria-pressed={p.liked}
                title={p.mine ? "내 글에는 공감할 수 없어요" : ""}
                onClick={async () => {
                  try { const r = await api.likeBoardPost(p.id); setP({ ...p, liked: r.liked, like_count: r.like_count }); }
                  catch (e) { flash(e.message, "error"); }
                }}><IHeart size={15} on={p.liked} /> 공감</button>
              <button type="button" className={`cm-act scrap${p.scrapped ? " on" : ""}`} aria-pressed={p.scrapped}
                onClick={async () => {
                  try {
                    const r = await api.scrapBoardPost(p.id);
                    setP({ ...p, scrapped: r.scrapped, scrap_count: r.scrap_count });
                    flash(r.scrapped ? "스크랩했어요. 게시판 홈 '내 스크랩'에서 다시 볼 수 있어요." : "스크랩을 풀었어요.");
                  } catch (e) { flash(e.message, "error"); }
                }}><IStar size={15} on={p.scrapped} /> 스크랩</button>
            </div>
          </article>

          <section className="cm-card cm-cmts" aria-label="댓글">
            {p.comments.length ? p.comments.map((c) => (
              <div className="cm-thread" key={c.id}>
                {commentView(c, false)}
                {(c.replies || []).map((r) => commentView(r, true))}
              </div>
            )) : <p className="cm-empty" style={{ padding: "18px 8px" }}>첫 댓글을 남겨 보세요.</p>}
          </section>

          <form className="cm-cmt-input" onSubmit={async (e) => {
            e.preventDefault();
            if (!comment.trim()) return;
            setBusy(true);
            try {
              setP(await api.addBoardComment(p.id, comment.trim(), replyTo?.id));
              setComment(""); setReplyTo(null);
            } catch (ex) { flash(ex.message, "error"); }
            setBusy(false);
          }}>
            {replyTo ? (
              <div className="cm-replying">
                <span><IReply size={13} /> {replyTo.who}에게 답글</span>
                <button type="button" className="cm-link" onClick={() => setReplyTo(null)}>취소</button>
              </div>
            ) : null}
            <div className="cm-cmt-bar">
              <span className="cm-anon-tag" title={b.notice}>{p.mine ? "글쓴이" : "익명"}</span>
              <textarea ref={inputRef} rows={1} maxLength={500} value={comment} aria-label={replyTo ? "답글 쓰기" : "댓글 쓰기"}
                onChange={(e) => setComment(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form.requestSubmit(); } }}
                placeholder={replyTo ? "답글을 입력하세요" : "댓글을 입력하세요"} />
              <button type="submit" className="cm-send" disabled={busy || !comment.trim()} aria-label="보내기"><ISend size={18} /></button>
            </div>
            <AnonNote text={b.notice} />
          </form>

          {report ? (
            <ReportSheet target={report} reasons={b.reasons || [{ key: "etc", name: "기타" }]} flash={flash}
              onClose={() => setReport(null)}
              onDone={(blocked) => { const k = report.kind; setReport(null); if (blocked && k === "post") navigate(boardLink); else load(); }} />
          ) : null}
        </>
      )}
    </div>
  );
}
