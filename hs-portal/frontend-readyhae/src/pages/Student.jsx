// 학생: 홈, 공지사항, 게시판(학교정보·학과별), 학교/학과영상
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, fmtDate } from "../api";
import { studentStage, useAuth } from "../App";
import { can, NeedLicense, NeedSchool } from "./Connect";
import { Attachments, Bar, Chip, Empty, Loading, PageHead, Stat, Tabs, Text, useLoad } from "../ui";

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
        <section className="welcome">
          <div>
            <h1>{!user.connected ? `${user.name}님, 준비해에 오신 걸 환영해요`
              : stage.grade === 0 ? `${user.name}님, ${user.school?.name} ${user.major?.name} 합격을 축하해요`
                : stage.grade > 3 ? `${user.name}님, ${user.school?.name} ${user.major?.name} 졸업을 축하해요`
                  : `${user.name}님, ${user.school?.name} ${user.major?.name} ${stage.label} 생활을 응원해요`}</h1>
            <p>&lsquo;준비해&rsquo;를 통해 입학을 준비하고 3년간의 학교생활도 계획해요!</p>
          </div>
        </section>
        {!user.connected ? <NeedSchool /> : null}
        <section className="grid4">
          <Stat k="영상 시청 완료" v={d.watched} unit={` / ${d.lessons_total}차시`} />
          <Stat k="작성 완료" v={d.written} unit={` / ${d.lessons_total}차시`} />
          <Stat k="내 질문" v={d.questions} unit={`건 · 답변 ${d.answered}`} />
          <Stat k="공지" v={d.notices.length} unit="건" />
        </section>
        <section className="panel">
          <div className="panel-head"><h2>우리학교활용능력 진행 상황</h2><Link className="btn sm" to="/lessons">이어서 보기</Link></div>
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
      <PageHead title="공지사항" lead="학교에서 합격생에게 알리는 소식이에요." />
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
      <PageHead title="게시판" lead="학교와 학과 선생님이 입학 전에 알려 주고 싶은 정보를 모아 둔 곳이에요." />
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
      <PageHead title="학교/학과영상" lead="학교와 학과 선생님이 입학 전에 보면 좋다고 고른 영상이에요." />
      {!user.connected || !can(user, "videos") ? <NeedLicense what="학교/학과영상" /> : <Loading state={st}>{(d) => (
        <>
          <section className="panel">
            <div className="panel-head"><h2>학교 추천 영상</h2><Chip>{d.school.length} / 10</Chip></div>
            <LinkList items={d.school} />
          </section>
          <section className="panel">
            <div className="panel-head"><h2>학과 추천 영상</h2>
              <div className="row">
                <label className="small muted" htmlFor="videoMajor">학과</label>
                <select id="videoMajor" style={{ width: "auto" }} value={d.major_id || ""} onChange={(e) => setMajor(Number(e.target.value))}>
                  {d.majors.map((m) => <option key={m.id} value={m.id}>{m.name}{m.id === user.major?.id ? " (내 학과)" : ""}</option>)}
                </select>
                <Chip>{d.major.length} / 10</Chip>
              </div>
            </div>
            <LinkList items={d.major} />
          </section>
        </>
      )}</Loading>}
    </>
  );
}
