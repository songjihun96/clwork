// 학생: 홈, 공지사항, 게시판(학교정보·학과별), 학교/학과영상
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, fmtDate, LINKS } from "../api";
import { studentStage, useAuth } from "../App";
import { can, NeedLicense, NeedSchool } from "./Connect";
import { Attachments, Bar, Chip, Empty, Icon, Loading, PageHead, Stat, Tabs, Text, useLoad } from "../ui";
import { GuideHost, PageHelp, StartChecklist } from "../guide/Guide";
import { HELP, nextLessonN, STUDENT_WELCOME, SVC, WATCH_DONE } from "../guide/content";

export function lessonStatus(rate, submitted) {
  if (submitted) return <Chip tone="good">작성 완료</Chip>;
  if (rate >= 90) return <Chip tone="warn">미작성</Chip>;
  if (rate > 0) return <Chip tone="yellow">시청 중 {rate}%</Chip>;
  return <Chip>시작 전</Chip>;
}

export function Home() {
  const { user } = useAuth();
  const stage = studentStage(user);
  const st = useLoad(() => api.get("/student/home"), []);
  return (
    <Loading state={st}>{(d) => (
      <>
        <GuideHost svc={SVC} uid={user.id} steps={STUDENT_WELCOME} enabled={isNewStudent(d)} />
        <section className="welcome">
          <div>
            <h1>{!user.connected ? `${user.name}님, 준비해에 오신 걸 환영해요`
              : stage.grade === 0 ? `${user.name}님, ${user.school?.name} ${user.major?.name} 합격을 축하해요`
                : stage.grade > 3 ? `${user.name}님, ${user.school?.name} ${user.major?.name} 졸업을 축하해요`
                  : `${user.name}님, ${user.school?.name} ${user.major?.name} ${stage.label} 생활을 응원해요`}</h1>
            <p>&lsquo;준비해&rsquo;를 통해 입학을 준비하고 3년간의 학교생활도 계획해요!</p>
          </div>
        </section>
        <StartChecklist svc={SVC} uid={user.id} title="처음 시작하기" items={startItems(user, d)} />
        {!user.connected ? <NeedSchool /> : null}
        {user.connected && stage.grade === 0 ? <PreEntryJournal /> : null}
        <section className="grid4">
          <Stat k="영상 시청 완료" v={d.watched} unit={` / ${d.lessons_total}차시`} />
          <Stat k="작성 완료" v={d.written} unit={` / ${d.lessons_total}차시`} />
          <Stat k="내 질문" v={d.questions} unit={`건 · 답변 ${d.answered}`} />
          <Stat k="공지" v={d.notices.length} unit="건" />
        </section>
        <section className="panel">
          <div className="panel-head"><h2>우리학교활용능력1급 진행 상황<PageHelp help={HELP.home} /></h2>
            <Link className="btn sm" to="/lessons">{d.lessons.length && d.lessons.every((l) => l.submitted) ? "다시 보기" : `${nextLessonN(d.lessons)}차시 이어서 보기`}</Link></div>
          <div className="steps">
            {d.lessons.map((l) => (
              <Link className="step" to={`/lessons?n=${l.n}`} key={l.n}>
                <span className="n">{l.n}차시</span>
                <span className="small">{l.title}</span>
                <Bar p={l.rate} />
                {lessonStatus(l.rate, l.submitted)}
              </Link>
            ))}
          </div>
        </section>
        <section className="grid2">
          <div className="panel">
            <div className="panel-head"><h2>공지사항</h2><Link className="btn sm" to="/notice">전체 보기</Link></div>
            <div className="list">
              {d.notices.length ? d.notices.slice(0, 3).map((n) => (
                <div className="row" style={{ justifyContent: "space-between" }} key={n.id}>
                  <span>{n.title}</span><span className="muted small">{fmtDate(n.created_at)}</span>
                </div>
              )) : <div className="small muted">아직 올라온 공지가 없어요.</div>}
            </div>
          </div>
          <div className="panel">
            <div className="panel-head"><h2>{user.major ? `${user.major.name} 미리 공부하기` : "전공 미리 공부하기"}</h2><Link className="btn sm" to="/study">입학전 공부하기</Link></div>
            {d.study ? (
              <div className="list">
                <div className="row" style={{ justifyContent: "space-between" }}><span>전공 영어단어</span><Chip>{d.study.words}개</Chip></div>
                <div className="row" style={{ justifyContent: "space-between" }}><span>기초수학 (세트 {d.study.math_set})</span><Chip>{d.study.math_solved} / {d.study.math_total}문제</Chip></div>
                <div className="row" style={{ justifyContent: "space-between" }}><span>전공용어</span><Chip>{d.study.terms}개</Chip></div>
                <div className="row" style={{ justifyContent: "space-between" }}><span>관련 자격증 (기능사·산업기사·기사)</span><Chip>{d.study.certs}개</Chip></div>
              </div>
            ) : <div className="small muted">{user.connected ? "우리 학과의 입학전 공부 콘텐츠는 준비 중이에요." : "입학전 공부하기에서 계열(기계·전기·전자·소프트웨어)을 골라 바로 공부할 수 있어요."}</div>}
          </div>
        </section>
        <section className="panel row" style={{ justifyContent: "space-between" }}>
          <span>{d.plan_goal ? <>내 3년 목표: <b>{d.plan_goal}</b></> : "아직 3년 목표를 적지 않았어요. 졸업할 때 이루고 싶은 모습을 적어 보세요."}</span>
          <Link className="btn primary sm" to="/plan">3년 플랜</Link>
        </section>
      </>
    )}</Loading>
  );
}

/** 합격생(입학 전)에게 기록해 외부활동/학습일지를 권하는 안내(2026-11-29 사용자 요청).
 *  기록해는 같은 계정으로 로그인되고, 쓴 일지는 입학 뒤에도 그 계정에 그대로 남는다.
 *  기록해에 처음 로그인한 날 무료 체험이 시작된다(기록해 upsert_user → start_free_trial). */
function PreEntryJournal() {
  return (
    <section className="panel preentry">
      <div className="panel-head">
        <h2>입학 전에도 기록해에 외부활동/학습일지를 써 두세요</h2>
        <a className="btn primary sm" href={LINKS.diaryActivity} target="_blank" rel="noopener noreferrer">
          일지 쓰러 가기 <Icon name="external" size={14} /><span className="sr-only">(새 창)</span>
        </a>
      </div>
      <ul className="preentry-list">
        <li><b>무엇을</b> 혼자 따로 한 공부나 학교 밖에서 한 활동(체험·캠프·봉사·대회 등)을 적어요.</li>
        <li><b>왜</b> 입학 전부터 쌓인 기록은 입학 뒤 자기소개서의 재료와 면접 준비 자료가 돼요.</li>
        <li><b>어떻게</b> 준비해 계정으로 기록해에 바로 로그인돼요. 쓴 일지는 입학한 뒤에도 그대로 이어져요.</li>
      </ul>
      <p className="small muted" style={{ margin: "8px 0 0" }}>기록해에 처음 로그인한 날부터 무료 체험 기간이 시작돼요.</p>
    </section>
  );
}

export function PostList({ posts, openFirst }) {
  if (!posts.length) return <Empty>아직 올라온 글이 없어요.</Empty>;
  return (
    <div className="form">
      {posts.map((p, i) => (
        <details className="notice" key={p.id} open={openFirst && i === 0}>
          <summary>
            <span className="row" style={{ minWidth: 0 }}><b>{p.title}</b>{p.files.length ? <Chip>첨부 {p.files.length}</Chip> : null}</span>
            <span className="small muted">{p.author ? p.author + " · " : ""}{fmtDate(p.created_at)}</span>
          </summary>
          <Text className="nb">{p.body}</Text>
          {p.files.length ? <div style={{ padding: "0 16px 16px" }}><Attachments files={p.files} /></div> : null}
        </details>
      ))}
    </div>
  );
}

export function Notices() {
  const { user } = useAuth();
  const st = useLoad(() => api.get("/notices"), []);
  return (
    <>
      <PageHead title="공지사항" lead="학교에서 합격생에게 알리는 소식이에요." help={HELP.notice} />
      {!user.connected || !can(user, "notice") ? <NeedLicense what="학교 공지" /> : <Loading state={st}>{(d) => <PostList posts={d} openFirst />}</Loading>}
    </>
  );
}

// 메뉴 '게시판' 하나 안의 탭(2026-11-24 대표님 요청): 학교정보·학과별(/board)과
// 우리 기수 게시판(/community — 최종관리자가 공개한 뒤에만 보인다, me.board_open)
export function BoardTabs({ value, infoCount }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const items = [["info", `학교정보게시판${infoCount != null ? ` (${infoCount})` : ""}`], ["major", "학과별 게시판"]];
  if (user.board_open) items.push(["cohort", "우리 기수 게시판"]);
  return <Tabs value={value} items={items}
    onChange={(k) => navigate(k === "cohort" ? "/community" : k === "major" ? "/board?tab=major" : "/board")} />;
}

export function Board() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const tab = params.get("tab") === "major" ? "major" : "info";
  const [major, setMajor] = useState(null);
  const st = useLoad(() => api.get("/board", { major_id: major }), [major]);
  return (
    <>
      <PageHead title="게시판" lead="학교와 학과 선생님이 입학 전에 알려 주고 싶은 정보를 모아 둔 곳이에요." help={HELP.board} />
      {!user.connected || !can(user, "notice") ? <><BoardTabs value={tab} /><NeedLicense what="학교정보·학과별 게시판" /></> : <Loading state={st}>{(d) => (
        <>
          <BoardTabs value={tab} infoCount={d.info.length} />
          {tab === "major" ? (
            <div className="row">
              <label className="small muted" htmlFor="boardMajor">학과</label>
              <select id="boardMajor" style={{ width: "auto" }} value={d.major_id || ""} onChange={(e) => setMajor(Number(e.target.value))}>
                {d.majors.map((m) => <option key={m.id} value={m.id}>{m.name}{m.id === user.major?.id ? " (내 학과)" : ""}</option>)}
              </select>
            </div>
          ) : null}
          <PostList posts={tab === "info" ? d.info : d.major} openFirst />
        </>
      )}</Loading>}
    </>
  );
}

export function LinkList({ items }) {
  if (!items || !items.length) return <Empty>아직 등록된 영상이 없어요.</Empty>;
  return (
    <div className="links">
      {items.map((v, i) => (
        <a className="link" key={v.id || i} href={v.url} target="_blank" rel="noopener noreferrer">
          <span className="no">{i + 1}</span><span className="ti">{v.title}</span><span className="go">보러 가기 ↗</span>
        </a>
      ))}
    </div>
  );
}

export function Videos() {
  const { user } = useAuth();
  const [major, setMajor] = useState(null);
  const st = useLoad(() => api.get("/videos", { major_id: major }), [major]);
  return (
    <>
      <PageHead title="학교/학과영상" lead="학교와 학과 선생님이 입학 전에 보면 좋다고 고른 영상이에요." help={HELP.videos} />
      {!user.connected || !can(user, "videos") ? <NeedLicense what="학교/학과영상" /> : <Loading state={st}>{(d) => (
        <>
          <section className="panel">
            <div className="panel-head"><h2>학교 추천 영상</h2><Chip>{d.school.length}개</Chip></div>
            <LinkList items={d.school} />
          </section>
          <section className="panel">
            <div className="panel-head"><h2>학과 추천 영상</h2>
              <div className="row">
                <label className="small muted" htmlFor="videoMajor">학과</label>
                <select id="videoMajor" style={{ width: "auto" }} value={d.major_id || ""} onChange={(e) => setMajor(Number(e.target.value))}>
                  {d.majors.map((m) => <option key={m.id} value={m.id}>{m.name}{m.id === user.major?.id ? " (내 학과)" : ""}</option>)}
                </select>
                <Chip>{d.major.length}개</Chip>
              </div>
            </div>
            <LinkList items={d.major} />
          </section>
        </>
      )}</Loading>}
    </>
  );
}

// 처음 쓰는 학생으로 보이는지(아무 기록이 없을 때만 첫 안내를 자동으로 띄운다. 반복 이용자는 [이용 안내]에서 다시 본다)
function isNewStudent(d) {
  return !d.watched && !d.written && !d.questions && !d.plan_goal && d.lessons.every((l) => !l.rate);
}

// '처음 시작하기' 목록. 모두 서버가 준 홈 데이터로 판정한다.
function startItems(user, d) {
  const first = d.lessons[0];
  return [
    { key: "school", label: "학교 코드 등록하기", hint: "학교에서 받은 코드를 넣으면 학교 공지·게시판·질문하기가 열려요. 코드가 없으면 건너뛰고 다음 단계를 먼저 해도 돼요.",
      done: !!user.connected, to: "/connect", cta: "등록하기" },
    { key: "watch1", label: `1차시 영상 ${WATCH_DONE}% 이상 보기`, hint: "건너뛴 부분은 시청률에 들어가지 않아요.",
      done: !!first && first.rate >= WATCH_DONE, to: "/lessons?n=1", cta: "보러 가기" },
    { key: "write1", label: "1차시 요약·느낀 점 제출하기", hint: "제출하면 학교 선생님이 읽어요.",
      done: !!first && !!first.submitted, to: "/lessons?n=1", cta: "쓰러 가기" },
    { key: "all", label: `${d.lessons_total}차시 모두 제출하기`, hint: `지금 ${d.written} / ${d.lessons_total}차시 제출했어요.`,
      done: d.lessons_total > 0 && d.written >= d.lessons_total, to: "/lessons", cta: "이어서 하기" },
    { key: "plan", label: "3년 목표 적기", hint: "졸업할 때 이루고 싶은 모습을 한 줄로 적어요.",
      done: !!d.plan_goal, to: "/plan", cta: "적으러 가기" },
  ];
}
