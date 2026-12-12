// 연말 입학 홍보 성과 리포트(명세서 1-2장 ⑥, 프리미엄). 매년 12월 1일 사이트가 만든 스냅숏을
// 인쇄용 한 장으로 보여 주고, 「PDF로 저장」은 브라우저 인쇄 창의 'PDF로 저장'을 쓴다.
// 숫자는 우동직이 센 값만 — 다른 학교 비교·순위·개인 정보는 넣지 않는다.
import { useEffect, useState } from "react";
import { pv } from "../previewApi";
import "../preview.css";

const DID = [
  ["answered", "답변한 문의", "건"], ["articles", "실린 기사", "건"], ["sessions", "연 설명회", "회"],
  ["session_apps", "설명회 신청", "건"], ["library", "올린 자료", "개"], ["downloads", "자료 내려받기", "회"],
  ["videos", "올린 영상", "편"], ["stories", "공개한 선배 이야기", "편"],
];

function Num({ label, v, unit, prev }) {
  return (
    <div className="rp-num">
      <span>{label}</span>
      <b>{(v ?? 0).toLocaleString()}<small> {unit}</small></b>
      {prev !== undefined && prev !== null && <em>작년 {prev.toLocaleString()}{unit}</em>}
    </div>
  );
}

export default function PreviewReport() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [year, setYear] = useState(() => Number(new URLSearchParams(window.location.search).get("year")) || null);
  useEffect(() => {
    pv.yearReport(year).then(setD).catch((e) => setErr(e.message));
  }, [year]);

  if (err) return <div className="wrap" style={{ padding: "60px 0" }}><div className="notice notice-error">{err}</div></div>;
  if (!d) return <div className="wrap" style={{ padding: "60px 0" }}><div className="empty"><p>불러오는 중…</p></div></div>;
  const r = d.report;
  const p = r.prev;
  const max = Math.max(1, ...r.months.map((v) => v || 0));
  const did = DID.filter(([k]) => r.did[k] !== undefined);

  return (
    <div className="rp">
      <div className="rp-bar no-print">
        <div>
          {d.years.length > 1 && (
            <select className="select" value={r.year} onChange={(e) => setYear(Number(e.target.value))}>
              {d.years.map((y) => <option key={y} value={y}>{y}년</option>)}
            </select>
          )}
        </div>
        <button type="button" className="btn btn-signal" onClick={() => window.print()}>PDF로 저장·인쇄</button>
      </div>
      <p className="rp-hint no-print">인쇄 창이 열리면 대상에서 &lsquo;PDF로 저장&rsquo;을 고르세요.</p>

      <article className="rp-page">
        <header>
          <span className="label">{r.year}년 입학 홍보 성과 리포트</span>
          <h1>{r.school}</h1>
          <p>우리동네 직업계고 학교 미리보기 · {r.year}년 1월 1일 ~ 리포트를 만든 날({r.generated_at.slice(0, 10)}) · 우동직이 센 숫자만 담았어요</p>
        </header>

        <section>
          <h2>1. 올해 우리 학교가 한 일</h2>
          <div className="rp-grid">
            {did.map(([k, label, unit]) => <Num key={k} label={label} v={r.did[k]} unit={unit} prev={p?.did?.[k]} />)}
          </div>
          {r.did.avg_first_answer_days != null && (
            <p className="rp-note">문의에 첫 답변까지 평균 {r.did.avg_first_answer_days}일 걸렸어요.</p>
          )}
        </section>

        <section>
          <h2>2. 찾아온 중학생</h2>
          <div className="rp-grid">
            <Num label="우동직 검색에 보인 횟수" v={r.numbers.exposure} unit="번" prev={p?.numbers?.exposure} />
            <Num label="우리 학교 방문" v={r.numbers.visits} unit="명" prev={p?.numbers?.visits} />
            <Num label="즐겨찾기" v={r.numbers.favorites} unit="명" prev={p?.numbers?.favorites} />
            <Num label="받은 문의" v={r.numbers.inquiries} unit="건" prev={p?.numbers?.inquiries} />
            {r.numbers.link_visits > 0 && <Num label="전용 주소·QR로 온 방문" v={r.numbers.link_visits} unit="명" />}
          </div>
          <div className="rp-months" aria-label="월별 방문">
            {r.months.map((v, i) => (
              <div key={i} className={`m ${r.season.includes(i + 1) ? "season" : ""} ${v == null ? "none" : ""}`}>
                <i style={{ height: v == null ? 0 : `${Math.max(3, (v / max) * 100)}%` }} />
                <span>{i + 1}월</span>
                {v != null && <small>{v}</small>}
              </div>
            ))}
          </div>
          <p className="rp-note">
            같은 사람은 하루 한 번만 세고, 우리 학교 선생님·관리자·검색 로봇은 뺐어요. 주황 막대는 원서 시즌(9~11월),
            비어 있는 달은 학교 미리보기를 열기 전이거나 아직 오지 않은 달이에요.
            {r.season_ratio && <> 원서 시즌에는 다른 달보다 <b>{r.season_ratio}배</b> 많이 찾아왔어요.</>}
          </p>
          {r.interest && (
            <p className="rp-note">
              {r.interest.pct != null
                ? <>방문한 {r.interest.visitors}명 중 {r.interest.acted}명({r.interest.pct}%)이 즐겨찾기·자료 받기·설명회 신청·문의·학과 찾기 테스트 중 하나를 했어요.</>
                : <>관심 행동 비율은 방문 {r.interest.min}명부터 보여 드려요(지금 {r.interest.visitors}명).</>}
            </p>
          )}
        </section>

        {(r.depts.some((x) => x.people > 0) || r.top.length > 0) && (
          <section>
            <h2>3. 가장 관심 받은 학과와 콘텐츠</h2>
            {r.depts.some((x) => x.people > 0) && (
              <ol className="rp-list">
                {r.depts.filter((x) => x.people > 0).map((x) => <li key={x.name}><b>{x.name}</b> 학과 소개를 연 사람 {x.people}명</li>)}
              </ol>
            )}
            {r.top.length > 0 && (
              <ol className="rp-list">
                {r.top.map((x, i) => <li key={i}>[{x.kind}] {x.title} — {x.people}명</li>)}
              </ol>
            )}
          </section>
        )}

        <section>
          <h2>4. 내년에 해 보면 좋은 것</h2>
          {r.suggest.length > 0
            ? <ul className="rp-list">{r.suggest.map((x) => <li key={x}>{x}</li>)}</ul>
            : <p className="rp-note">우리 학교 페이지를 모두 채웠어요(준비도 {r.readiness}%). 지금처럼 꾸준히 답해 주세요.</p>}
        </section>

        <footer>우리동네 직업계고 · 특성화고신문 · 다른 학교와 비교한 숫자는 넣지 않았어요.</footer>
      </article>
    </div>
  );
}
