// 우리 기수 게시판(2026-11-22). 2026-11-23 기록해 게시판과 같은 모양으로 개편(사용자 결정).
// 홈(게시판 카드·인기 순위·HOT·BEST·모아 보기) → 게시판 목록(말머리·검색·글쓰기) → 글(공감·스크랩·대댓글·댓글 공감).
// 게시판: 우리 기수 전체(같은 학교·같은 입학 연도) × 자유·정보공유, 우리 과(같은 학교·기수·학과) × 자유·정보공유.
// 서버: readyhae-backend/app/routes_board.py. 기록해 화면: frontend-journal/src/pages/Community.jsx
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../App";
import { can, NeedLicense } from "./Connect";
import { BoardTabs } from "./Student";
import { Drawer, Empty, Icon, useToast } from "../ui";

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

function AnonNote({ text }) {
  return <p className="cm-anon"><Icon name="lock" size={15} /> {text}</p>;
}

const VIEW_ICON = { mine: IDoc, commented: IBubble, scrap: IStar, hot: IFire, best: IAward };
const BOARD_EMOJI = { "cohort-free": "💬", "cohort-info": "📌", "major-free": "🏫", "major-info": "📘" };
const PERIODS = [["live", "실시간"], ["day", "일간"], ["week", "주간"], ["month", "월간"]];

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

// 학교 연결·이용권(무료/이용권 회원 스위치) 확인
function Gate({ children }) {
  const { user } = useAuth();
  if (!user.connected || !can(user, "board")) return <><BoardTabs value="cohort" /><NeedLicense what="우리 기수 게시판" /></>;
  return children;
}

function useBoards() {
  const [b, setB] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get("/community/boards").then(setB).catch((e) => setErr(e.message)); }, []);
  return [b, setB, err];
}

function Alerts({ onClose }) {
  const navigate = useNavigate();
  const { refreshBadges } = useAuth();
  const [rows, setRows] = useState(null);
  useEffect(() => {
    api.get("/community/alerts").then(setRows).catch(() => setRows([]));
    api.post("/community/alerts/read").then(refreshBadges).catch(() => {});
  }, [refreshBadges]);
  return (
    <Drawer title="알림" sub="내 글·댓글에 달린 댓글" onClose={onClose}>
      {!rows ? <p className="muted">불러오는 중…</p> : !rows.length ? <Empty>아직 알림이 없어요.</Empty> : (
        <div className="cm-alerts">
          {rows.map((a) => (
            <button type="button" key={a.id} className={`cm-alert${a.read ? "" : " new"}`}
              onClick={() => { onClose(); navigate(`/community/${a.post_id}`); }}>
              <span className="cm-alert-ico"><IBubble size={15} /></span>
              <span><span>{a.text}</span><span className="small muted">{when(a.created_at)}</span></span>
            </button>
          ))}
        </div>
      )}
    </Drawer>
  );
}

function Settings({ b, setB, onClose }) {
  const toast = useToast();
  return (
    <Drawer title="게시판 설정" onClose={onClose}>
      <div className="cm-set-row">
        <div><b>댓글 알림</b><div className="small muted">내 글·댓글에 댓글이 달리면 앱 알림과 알림함으로 알려 드려요.</div></div>
        <button type="button" className={"switch" + (b.notify ? " on" : "")} role="switch" aria-checked={b.notify}
          onClick={async () => {
            try {
              const r = await api.put("/community/settings", { notify: !b.notify });
              setB({ ...b, notify: r.notify });
              toast(r.notify ? "댓글 알림을 켰어요." : "댓글 알림을 껐어요.");
            } catch (e) { toast(e.message); }
          }}><span aria-hidden="true" />{b.notify ? "켬" : "끔"}</button>
      </div>
      <div className="cm-set-row">
        <div><b>차단한 사람</b><div className="small muted">{b.blocked ? `${b.blocked}명 — 이 사람들의 글과 댓글이 보이지 않아요.` : "차단한 사람이 없어요."}</div></div>
        {b.blocked ? (
          <button type="button" className="btn sm" onClick={async () => {
            if (!window.confirm("차단한 사람을 모두 풀까요? 그 사람들의 글과 댓글이 다시 보여요.")) return;
            try { await api.del("/community/blocks"); setB({ ...b, blocked: 0 }); toast("차단을 모두 풀었어요."); }
            catch (e) { toast(e.message); }
          }}>모두 풀기</button>
        ) : null}
      </div>
      <p className="small muted" style={{ lineHeight: 1.7 }}>
        욕설·따돌림·개인정보(이름·전화번호·사진) 올리기는 안 돼요. 신고가 3번 쌓이면 자동으로 숨겨지고 선생님이 확인해요.
      </p>
    </Drawer>
  );
}

function TopBar({ b, setB, title, sub, back }) {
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
          <Link className="cm-icon-btn" to="/community/b/all" aria-label="전체 글·검색"><ISearch size={20} /></Link>
          <button type="button" className="cm-icon-btn" aria-label={`알림${b.unread ? ` ${b.unread}개` : ""}`} onClick={() => setAlerts(true)}>
            <IBell size={20} />{b.unread ? <span className="cm-dot">{b.unread > 9 ? "9+" : b.unread}</span> : null}
          </button>
          <button type="button" className="cm-icon-btn" aria-label="게시판 설정" onClick={() => setSettings(true)}><IGear size={20} /></button>
        </div>
      </header>
      {b.preview ? <p className="cm-note">미리 보기 중이에요. 운영자가 공개하기 전까지 다른 학생에게는 게시판이 보이지 않아요.</p> : null}
      {alerts ? <Alerts onClose={() => { setAlerts(false); setB((x) => ({ ...x, unread: 0 })); }} /> : null}
      {settings ? <Settings b={b} setB={setB} onClose={() => setSettings(false)} /> : null}
    </>
  );
}

function Ranking() {
  const [period, setPeriod] = useState("live");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    let alive = true;
    setRows(null);
    api.get("/community/ranking", { period }).then((d) => alive && setRows(d.items)).catch(() => alive && setRows([]));
    return () => { alive = false; };
  }, [period]);
  return (
    <section className="cm-side-card">
      <CardHead title="실시간 인기 글" emoji="🔥" sub="공감·댓글·조회를 모아 매긴 순위예요" />
      <Pills items={PERIODS} value={period} onChange={setPeriod} label="인기 글 기간" />
      {!rows ? <p className="muted small">불러오는 중…</p> : !rows.length ? (
        <p className="cm-board-empty">이 기간에 뜬 글이 아직 없어요.</p>
      ) : (
        <ol className="cm-rank">
          {rows.map((p, i) => (
            <li key={p.id}>
              <Link to={`/community/${p.id}`}>
                <span className={`cm-rank-no${i < 3 ? " top" : ""}`}>{i + 1}</span>
                <span className="cm-rank-main"><b>{p.title}</b><span className="cm-rank-meta">{p.board_short} · 조회 {p.view_count}</span></span>
                <Counts like={p.like_count} comment={p.comment_count} liked={p.liked} />
              </Link>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Problem({ err }) {
  return <div className="cm-page"><section className="panel"><p style={{ margin: 0 }}>{err}</p></section></div>;
}

// ── 게시판 홈 ─────────────────────────────────────────────────
export default function Community() {
  return <Gate><CommunityHome /></Gate>;
}

function CommunityHome() {
  const navigate = useNavigate();
  const [b, setB, err] = useBoards();
  const [home, setHome] = useState(null);
  const [q, setQ] = useState("");
  useEffect(() => { if (b) api.get("/community/home").then(setHome).catch(() => setHome({ boards: [], hot: [] })); }, [b]);
  if (err) return <Problem err={err} />;
  if (!b) return <p className="muted">불러오는 중…</p>;
  const latest = Object.fromEntries((home?.boards || []).map((x) => [x.key, x.items]));
  return (
    <div className="cm-page">
      <BoardTabs value="cohort" />
      <TopBar b={b} setB={setB} title="우리 기수 게시판" sub={`${b.cohort} 동기${b.major ? ` · ${b.major}` : ""}`} />
      <form className="cm-searchbar" role="search" onSubmit={(e) => {
        e.preventDefault();
        if (q.trim()) navigate(`/community/b/all?q=${encodeURIComponent(q.trim())}`);
      }}>
        <ISearch size={18} />
        <input type="search" aria-label="전체 게시판에서 검색" placeholder="전체 게시판의 글을 검색해 보세요" value={q} onChange={(e) => setQ(e.target.value)} />
      </form>
      <nav className="cm-quick" aria-label="모아 보기">
        {b.views.filter((v) => VIEW_ICON[v.key]).map((v) => {
          const Ico = VIEW_ICON[v.key];
          return (
            <Link key={v.key} to={`/community/b/${v.key}`} className={`cm-quick-item q-${v.key}`}>
              <span className="cm-quick-ico"><Ico size={20} /></span>{v.name.replace(" 게시판", "")}
            </Link>
          );
        })}
      </nav>
      <div className="cm-home">
        <div className="cm-home-main">
          {b.groups.map((g) => (
            <section key={g.key} className="cm-group">
              <h2 className="cm-group-title">{g.name}</h2>
              <div className="cm-board-grid">
                {g.boards.map((bd) => (
                  <div className="cm-board-card" key={bd.key}>
                    <CardHead title={bd.name} emoji={BOARD_EMOJI[bd.key]} sub={bd.desc} to={`/community/b/${bd.key}`} />
                    <ul className="cm-board-latest">
                      {!home ? <li className="muted small">불러오는 중…</li>
                        : !(latest[bd.key] || []).length ? <li className="cm-board-empty">첫 글을 남겨 보세요</li>
                          : latest[bd.key].map((p) => (
                            <li key={p.id}>
                              <Link to={`/community/${p.id}`}>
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
          {b.major_note ? <p className="small muted">{b.major_note}</p> : null}
          <div className="cm-all-wrap"><Link className="cm-all-btn" to="/community/b/all">전체 글 보기 <INext size={15} /></Link></div>
        </div>
        <aside className="cm-home-side">
          <Ranking />
          <section className="cm-side-card">
            <CardHead title="HOT 게시물" emoji="💯" sub={`공감 ${b.hot_likes}개를 넘은 글`} to="/community/b/hot" />
            {!home ? <p className="muted small">불러오는 중…</p> : !home.hot.length ? <p className="cm-board-empty">공감 {b.hot_likes}개를 넘은 글이 여기에 모여요.</p> : (
              <ul className="cm-board-latest">
                {home.hot.map((p) => (
                  <li key={p.id}>
                    <Link to={`/community/${p.id}`}><span className="cm-latest-title">{p.title}</span></Link>
                    <span className="cm-c-like"><IHeart size={12} />{p.like_count}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="cm-side-card">
            <CardHead title="BEST 게시판" emoji="🏆" sub="최근 30일 공감을 가장 많이 받은 글" to="/community/b/best" />
          </section>
          <AnonNote text={b.notice} />
        </aside>
      </div>
    </div>
  );
}

// ── 게시판 글 목록 ─────────────────────────────────────────────
export function CommunityBoard() {
  return <Gate><BoardList /></Gate>;
}

function BoardList() {
  const toast = useToast();
  const { board } = useParams();
  const [params, setParams] = useSearchParams();
  const query = params.get("q") || "";
  const [b, setB, err] = useBoards();
  const [q, setQ] = useState(query);
  const [tag, setTag] = useState("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState([]);
  const [meta, setMeta] = useState({ total: 0, pages: 1, loading: true, error: "", board: null });
  const [writing, setWriting] = useState(false);
  const [searching, setSearching] = useState(!!query || board === "all");

  useEffect(() => { setPage(1); setQ(query); setWriting(false); setSearching(!!query || board === "all"); }, [board, query]);
  useEffect(() => { setTag(""); }, [board]);
  useEffect(() => { setPage(1); }, [tag]);
  const load = useCallback((pg) => {
    let alive = true;
    setMeta((m) => ({ ...m, loading: true, error: "" }));
    api.get("/community/posts", { board, q: query, tag, page: pg })
      .then((d) => {
        if (!alive) return;
        setItems((old) => (pg === 1 ? d.items : [...old, ...d.items]));
        setMeta({ total: d.total, pages: d.pages, loading: false, error: "", board: d.board });
      })
      .catch((e) => alive && setMeta((m) => ({ ...m, loading: false, error: e.message })));
    return () => { alive = false; };
  }, [board, query, tag]);
  useEffect(() => (b ? load(page) : undefined), [b, load, page]);

  if (err) return <Problem err={err} />;
  if (!b) return <p className="muted">불러오는 중…</p>;
  const bd = meta.board;
  const virtual = bd && !bd.writable;
  return (
    <div className="cm-page cm-narrow">
      <TopBar b={b} setB={setB} title={bd?.name || "게시판"} sub={bd?.desc} back={{ to: "/community", label: "게시판 홈으로" }} />
      {searching ? (
        <form className="cm-searchbar" role="search" onSubmit={(e) => { e.preventDefault(); const v = q.trim(); setParams(v ? { q: v } : {}); }}>
          <ISearch size={18} />
          <input type="search" aria-label="글 검색" placeholder={board === "all" ? "전체 게시판에서 찾을 낱말" : `${bd?.name || "이 게시판"}에서 검색`}
            value={q} onChange={(e) => setQ(e.target.value)} />
          {query ? <button type="button" className="cm-link" onClick={() => { setQ(""); setParams({}); }}>지우기</button> : null}
        </form>
      ) : null}
      {bd?.writable ? (
        writing ? (
          <div className="cm-card">
            <PostForm board={bd.name} notice={b.notice} cat={bd.category} tags={b.tags} onCancel={() => setWriting(false)}
              onSubmit={async (f) => {
                await api.post("/community/posts", { scope: bd.scope, category: bd.category, ...f });
                setWriting(false); toast("글을 올렸어요.");
                if (page === 1) load(1); else setPage(1);
              }} />
          </div>
        ) : (
          <div className="cm-write-row">
            <button type="button" className="cm-write-open" onClick={() => setWriting(true)}><IPen size={16} /> 새 글을 써 보세요</button>
            {!searching ? <button type="button" className="cm-icon-btn" aria-label="이 게시판에서 검색" onClick={() => setSearching(true)}><ISearch size={19} /></button> : null}
          </div>
        )
      ) : null}
      <Pills items={[["", "전체"], ...(b.tags || []).map((t) => [t.key, t.name])]} value={tag} onChange={setTag} label="말머리" />
      <section className="cm-card cm-list">
        {meta.error ? <p className="muted" style={{ padding: 16 }}>{meta.error}</p> : !items.length && !meta.loading ? (
          <p className="cm-empty">
            {query ? "찾는 글이 없어요." : tag ? "이 말머리의 글이 아직 없어요."
              : board === "hot" ? `공감 ${b.hot_likes}개를 넘은 글이 아직 없어요.`
                : board === "scrap" ? "스크랩한 글이 없어요. 글에서 ☆ 스크랩을 누르면 여기에 모여요."
                  : board === "mine" ? "아직 쓴 글이 없어요." : board === "commented" ? "댓글을 단 글이 없어요."
                    : "아직 글이 없어요. 첫 글을 남겨 보세요!"}
          </p>
        ) : items.map((p) => (
          <Link className="cm-row" to={`/community/${p.id}`} key={p.id}>
            <span className="cm-row-title">
              {p.hot && board !== "hot" ? <span className="cm-hot">HOT</span> : null}
              {p.hidden ? <span className="chip warn">신고로 숨겨짐</span> : null}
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
        ))}
        {meta.loading ? <p className="muted small" style={{ padding: "12px 16px" }}>불러오는 중이에요…</p> : null}
      </section>
      {!meta.loading && page < meta.pages ? (
        <div className="row" style={{ justifyContent: "center", marginTop: 12 }}>
          <button type="button" className="btn" onClick={() => setPage(page + 1)}>더 보기</button>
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
  const hint = cat === "info" ? "예: 교복 맞추는 날 정리했어요" : "예: 다들 입학 전에 뭐 해?";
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
          <span className="small muted">말머리</span>
          <Pills items={[["", "없음"], ...tags.map((t) => [t.key, t.name])]} value={f.tag || ""} onChange={(k) => setF({ ...f, tag: k })} label="말머리 고르기" />
        </div>
      ) : null}
      <input className="cm-form-title" aria-label="제목" type="text" maxLength={100} value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })} placeholder={`제목 — ${hint}`} autoFocus={!initial} />
      <textarea className="cm-form-body" aria-label="내용" maxLength={3000} rows={7} value={f.body}
        onChange={(e) => setF({ ...f, body: e.target.value })}
        placeholder={"다른 친구를 배려해 주세요.\n이름·전화번호·사진 같은 개인정보는 적지 말아 주세요."} />
      {err ? <p className="cm-err">{err}</p> : null}
      <div className="cm-form-foot">
        <span className="cm-anon-tag" title={notice}><Icon name="lock" size={13} /> {board} · 익명</span>
        <span className="row" style={{ gap: 6 }}>
          {onCancel ? <button className="btn sm ghost" type="button" onClick={onCancel}>취소</button> : null}
          <button className="btn sm primary" type="submit" disabled={busy}>{initial ? "고치기" : "올리기"}</button>
        </span>
      </div>
    </form>
  );
}

function ReportSheet({ target, reasons, onClose, onDone }) {
  const toast = useToast();
  const [reason, setReason] = useState("abuse");
  const [alsoBlock, setAlsoBlock] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <Drawer title={target.kind === "post" ? "글 신고하기" : "댓글 신고하기"} sub="누가 신고했는지는 다른 학생이 알 수 없어요." onClose={onClose}>
      <fieldset style={{ border: 0, padding: 0, margin: "0 0 12px" }}>
        <legend className="small muted" style={{ marginBottom: 6 }}>신고 이유</legend>
        {reasons.map((r) => (
          <label className="check" key={r.key}>
            <input type="radio" name="cmReason" value={r.key} checked={reason === r.key} onChange={() => setReason(r.key)} /><span>{r.name}</span>
          </label>
        ))}
      </fieldset>
      <label className="check" style={{ marginBottom: 14 }}>
        <input type="checkbox" checked={alsoBlock} onChange={(e) => setAlsoBlock(e.target.checked)} />
        <span>이 사람도 차단하기(글과 댓글이 더 이상 안 보여요)</span>
      </label>
      <div className="row">
        <button className="btn primary" type="button" disabled={busy} onClick={async () => {
          setBusy(true);
          try {
            const r = await api.post("/community/report", { kind: target.kind, id: target.id, reason });
            if (alsoBlock) await api.post("/community/block", { kind: target.kind, id: target.id });
            toast(alsoBlock ? "신고하고 차단했어요." : r.message);
            onDone(alsoBlock);
          } catch (e) { toast(e.message); setBusy(false); }
        }}>신고하기</button>
        <button className="btn ghost" type="button" onClick={onClose}>취소</button>
      </div>
    </Drawer>
  );
}

// ── 글 보기 ───────────────────────────────────────────────────
export function CommunityPost() {
  return <Gate><PostView /></Gate>;
}

function PostView() {
  const toast = useToast();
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
  const inputRef = useRef(null);
  const load = useCallback(() => { api.get(`/community/posts/${id}`).then(setP).catch((e) => setErr(e.message)); }, [id]);
  useEffect(() => { if (b) load(); }, [b, load]);

  if (berr) return <Problem err={berr} />;
  if (!b) return <p className="muted">불러오는 중…</p>;
  const boardLink = p ? `/community/b/${p.board_key}` : "/community";

  async function block(target) {
    if (!window.confirm("이 사람을 차단할까요? 이 사람의 글과 댓글이 내 화면에서 모두 사라져요. 누구인지는 알 수 없어요.")) return;
    try {
      const r = await api.post("/community/block", target);
      if (target.kind === "post") navigate(boardLink); else { toast(r.message); load(); }
    } catch (e) { toast(e.message); }
  }
  const startReply = (c) => { setReplyTo(c); setTimeout(() => inputRef.current?.focus(), 0); };

  const commentView = (c, reply) => (
    <div className={`cm-cmt${reply ? " reply" : ""}`} key={c.id}>
      {reply ? <span className="cm-reply-arrow" aria-hidden="true">↳</span> : null}
      <div className="cm-cmt-main">
        {c.gone ? <div className="cm-cmt-gone">{c.gone}</div> : (
          <>
            <div className="cm-cmt-head">
              <span className="cm-cmt-who">
                <Avatar small />
                <b className={c.who === "글쓴이" ? "cm-by-author" : ""}>{c.who}</b>
                {c.mine ? <span className="cm-me">나</span> : null}
                {c.hidden && c.mine ? <span className="chip warn">신고로 숨겨짐</span> : null}
              </span>
              <span className="cm-cmt-tools" role="group" aria-label="댓글 메뉴">
                {!reply ? <button type="button" onClick={() => startReply(c)} aria-label="답글 달기"><IReply size={14} /><span>답글</span></button> : null}
                {!c.mine ? (
                  <button type="button" className={c.liked ? "on" : ""} aria-pressed={c.liked} aria-label="댓글 공감" onClick={async () => {
                    try { await api.post(`/community/comments/${c.id}/like`); load(); } catch (e) { toast(e.message); }
                  }}><IHeart size={14} on={c.liked} /><span>공감</span></button>
                ) : null}
                {c.mine ? (
                  <button type="button" onClick={async () => {
                    if (!window.confirm("댓글을 지울까요?")) return;
                    try { setP(await api.del(`/community/comments/${c.id}`)); } catch (e) { toast(e.message); }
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
    <div className="cm-page cm-narrow">
      <TopBar b={b} setB={setB} title={p ? p.board.split(" · ").pop() : "게시판"} sub={p ? p.board.split(" · ").slice(0, -1).join(" · ") : ""}
        back={{ to: boardLink, label: "게시판으로" }} />
      {err ? <section className="panel"><p style={{ margin: 0 }}>{err}</p></section> : !p ? <p className="muted">불러오는 중…</p> : (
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
                      try { await api.del(`/community/posts/${p.id}`); navigate(boardLink); } catch (e) { toast(e.message); }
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
            {p.hidden ? <p className="cm-note" style={{ margin: "12px 0 0" }}>신고가 쌓여 다른 학생에게는 숨겨진 글이에요. 선생님이 확인하면 다시 보이거나 지워져요.</p> : null}
            {editing ? (
              <PostForm board={p.board} notice={b.notice} initial={{ title: p.title, body: p.body, tag: p.tag }} cat={p.category} tags={b.tags}
                onCancel={() => setEditing(false)}
                onSubmit={async (f) => {
                  setP(await api.put(`/community/posts/${p.id}`, { scope: p.scope, category: p.category, ...f }));
                  setEditing(false); toast("고쳤어요.");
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
                  try { const r = await api.post(`/community/posts/${p.id}/like`); setP({ ...p, liked: r.liked, like_count: r.like_count }); }
                  catch (e) { toast(e.message); }
                }}><IHeart size={15} on={p.liked} /> 공감</button>
              <button type="button" className={`cm-act scrap${p.scrapped ? " on" : ""}`} aria-pressed={p.scrapped}
                onClick={async () => {
                  try {
                    const r = await api.post(`/community/posts/${p.id}/scrap`);
                    setP({ ...p, scrapped: r.scrapped, scrap_count: r.scrap_count });
                    toast(r.scrapped ? "스크랩했어요. 게시판 홈 '내 스크랩'에서 다시 볼 수 있어요." : "스크랩을 풀었어요.");
                  } catch (e) { toast(e.message); }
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
              setP(await api.post(`/community/posts/${p.id}/comments`, { body: comment.trim(), parent_id: replyTo?.id || null }));
              setComment(""); setReplyTo(null);
            } catch (ex) { toast(ex.message); }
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
            <ReportSheet target={report} reasons={b.reasons || [{ key: "etc", name: "기타" }]}
              onClose={() => setReport(null)}
              onDone={(blocked) => { const k = report.kind; setReport(null); if (blocked && k === "post") navigate(boardLink); else load(); }} />
          ) : null}
        </>
      )}
    </div>
  );
}
