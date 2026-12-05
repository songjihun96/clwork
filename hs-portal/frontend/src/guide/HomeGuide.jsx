// 홈 '처음 오셨나요?' 길잡이(첫 이용자 UX 2026-12).
// 누구인지(중학생·학부모 / 직업계고 학생 / 선생님·학교) 고른 값은 이 브라우저에만 저장한다(localStorage).
// 가입 정보·DB 는 바꾸지 않는다(2026-12 사용자 결정 2).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { readFlag, useGuideFlag, writeFlag } from "./Guide";
import { DIARY_URL, HOME_FLAGS, HOME_PATHS, SVC } from "./content";

export const ORDER = ["middle", "high", "teacher"];

/** 게시판은 학생 메뉴에 보일 때만 안내한다(App.jsx 헤더와 같은 기준: 학생 + 관리자가 공개). */
export function useBoardOn(user) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (user?.role !== "student") { setOn(false); return; }
    api.boardBoards().then((r) => setOn(!r.access.hidden)).catch(() => setOn(false));
  }, [user?.role, user?.id]);
  return on;
}

/** '길잡이 다시 보기': 이 브라우저에 저장한 고른 길·닫음 표시를 지운다(로그인 전 값도 함께). */
export function resetHomeGuide(uid) {
  [uid ?? null, null].forEach((u) => HOME_FLAGS.forEach((n) => writeFlag(SVC, u, n, null)));
  window.dispatchEvent(new Event("guide:changed"));
}

// bare: 바깥 .wrap 없이(G 홈 왼쪽 칸 안에 넣을 때, 2026-12-05)
export default function HomeGuide({ bare = false }) {
  const { user } = useAuth();
  const uid = user?.id ?? null;
  const [path, setPath] = useGuideFlag(SVC, uid, "home_path");
  const [closed, setClosed] = useGuideFlag(SVC, uid, "home_closed");
  // 로그인 전에 고른 길이 있으면 로그인 뒤에도 이어서 보여 준다(그 계정 값이 없을 때만).
  const guestPath = uid != null ? readFlag(SVC, null, "home_path") : null;
  const guestClosed = uid != null ? readFlag(SVC, null, "home_closed") : null;
  // path 가 ""(다른 길 보기)이면 고르기 화면으로 — 로그인 전 값으로 되돌아가지 않는다.
  const pick = path != null ? path : guestPath;
  const curPath = HOME_PATHS[pick] ? pick : null;
  const isClosed = closed != null ? closed === "1" : guestClosed === "1";

  const boardOn = useBoardOn(user);

  if (isClosed) {
    return (
      <div className={`${bare ? "" : "wrap "}ug-line`}>
        <span>처음 오셨나요?</span>
        <button type="button" className="g-text-btn" onClick={() => setClosed("0")}>길잡이 보기</button>
        <span aria-hidden="true">·</span>
        <Link to="/guide" className="g-text-btn">이용 안내</Link>
      </div>
    );
  }

  const p = curPath ? HOME_PATHS[curPath] : null;
  const steps = p ? [...p.steps, ...(curPath === "high" && boardOn ? [p.board] : [])]
    .filter((s) => !(user && s.to === "/login")) : [];   // 이미 로그인했으면 '로그인' 단계는 뺀다

  return (
    <div className={bare ? "ug-inline" : "wrap"}>
      <section className="ug-box" aria-labelledby="ug-title">
        <div className="ug-head">
          <div className="ug-title">
            {/* 고른 길을 보다가 '닫기'를 누르면 길잡이 전체가 닫혀 헷갈렸다(2026-12-03) — 고르기 화면으로 돌아가는 버튼 */}
            {p && (
              <button type="button" className="ug-back" onClick={() => setPath("")} aria-label="뒤로 가기(누구신지 다시 고르기)">
                <span aria-hidden="true">←</span> 뒤로
              </button>
            )}
            <h2 id="ug-title">{p ? p.title : "처음 오셨나요?"}</h2>
          </div>
          <button type="button" className="g-text-btn" onClick={() => setClosed("1")}>닫기</button>
        </div>
        {!p ? (
          <>
            <div className="ug-pick" role="group" aria-label="이용하는 사람">
              {ORDER.map((k) => (
                <button key={k} type="button" className="g-btn" onClick={() => setPath(k)}>{HOME_PATHS[k].label}</button>
              ))}
            </div>
            <p className="ug-sub">버튼을 선택하시면 사용법을 안내해드려요. 선택한 값은 이 기기에만 저장돼요.</p>
          </>
        ) : (
          <>
            <ol className="ug-steps">
              {steps.map((s, i) => (
                <li key={s.label}>
                  <span className="ug-n" aria-hidden="true">{i + 1}</span>
                  {s.to ? <Link to={s.to}><b>{s.label}</b><small>{s.note}</small></Link>
                    : <span><b>{s.label}</b><small>{s.note}</small></span>}
                </li>
              ))}
            </ol>
            {p.note && <p className="ug-sub">{p.note}</p>}
            <div className="ug-foot">
              {p.more && <Link to={p.more.to} className="g-btn g-primary">{p.more.label}</Link>}
              {curPath === "high" && (
                <a href={DIARY_URL} target="_blank" rel="noopener noreferrer" className="g-btn">기록해 열기<span className="g-sr">(새 창)</span></a>
              )}
              <button type="button" className="g-text-btn" onClick={() => setPath("")}>다른 길 보기</button>
              <Link to="/guide" className="g-text-btn">이용 안내 전체</Link>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
