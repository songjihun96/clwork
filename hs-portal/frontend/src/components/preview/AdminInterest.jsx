// 운영 현황 아래: 우리 학교 관심 현황(명세서 1-2장 ①~⑤) · 연말 성과 리포트(⑥) · 학교 전용 주소·QR(1-3장).
// 학교가 한 일을 먼저 보여 주고, 숫자는 우동직이 센 값만. 다른 학교 비교·순위는 없다.
import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { copyText } from "./AdminCommon";

const DID = [
  ["answered", "답변한 문의", "건"], ["articles", "실린 기사", "건"], ["sessions", "설명회", "회"],
  ["session_apps", "설명회 신청", "건"], ["library", "자료", "개"], ["downloads", "자료 내려받기", "회"],
  ["videos", "영상", "편"], ["stories", "공개한 선배 이야기", "편"],
];

function Lock({ title, plan }) {
  return (
    <div className="pva-lock">
      <b>🔒 {title}</b>
      <span>{plan ? `${plan} 플랜부터 볼 수 있어요.` : "지금 플랜에서는 볼 수 없어요."}</span>
    </div>
  );
}

export function InterestPanel({ summary }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { pv.interest().then(setD).catch((e) => setErr(e.message)); }, []);
  const fp = summary.feature_plans;
  if (err) return <div className="panel"><div className="notice notice-error">{err}</div></div>;
  if (!d) return null;
  const did = DID.filter(([k]) => d.did[k] !== undefined);
  const max = Math.max(1, ...d.months.map((v) => v || 0));
  const nb = d.numbers;
  return (
    <div className="panel">
      <h3>우리 학교 관심 현황 <small className="pva-small" style={{ display: "inline" }}>{d.year}년 1월 1일부터</small></h3>

      <div className="pva-sub">① 올해 우리 학교가 한 일</div>
      <div className="pva-stats">
        {did.map(([k, label, unit]) => (
          <div className="stat" key={k}><span className="label">{label}</span><div className="stat-value">{d.did[k]}<small> {unit}</small></div></div>
        ))}
      </div>
      {d.did.avg_first_answer_days != null && <p className="pva-small">문의 첫 답변까지 평균 {d.did.avg_first_answer_days}일</p>}

      <div className="pva-sub">② 우리 학교 페이지 준비도 <b>{d.readiness.pct}%</b></div>
      <div className="pva-ready"><span style={{ width: `${d.readiness.pct}%` }} /></div>
      <ul className="pva-ready-list">
        {d.readiness.items.map((x) => <li key={x.key} className={x.done ? "done" : ""}>{x.done ? "✓" : "○"} {x.label}</li>)}
      </ul>

      <div className="pva-sub">③ 관심 숫자</div>
      <div className="pva-stats">
        <div className="stat"><span className="label">우동직 검색에 보인 횟수</span><div className="stat-value">{nb.exposure.toLocaleString()}<small> 번</small></div></div>
        <div className="stat"><span className="label">우리 학교 방문</span><div className="stat-value">{nb.visits.toLocaleString()}<small> 명</small></div>
          {nb.link_visits > 0 && <p>전용 주소·QR로 {nb.link_visits}명</p>}</div>
        <div className="stat"><span className="label">즐겨찾기</span><div className="stat-value">{nb.favorites}<small> 명</small></div>
          {nb.favorites_total != null && <p>지금까지 모두 {nb.favorites_total}명</p>}</div>
        <div className="stat"><span className="label">받은 문의</span><div className="stat-value">{nb.inquiries}<small> 건</small></div></div>
      </div>
      <div className="rp-months" aria-label="월별 방문">
        {d.months.map((v, i) => (
          <div key={i} className={`m ${d.season.includes(i + 1) ? "season" : ""} ${v == null ? "none" : ""}`}>
            <i style={{ height: v == null ? 0 : `${Math.max(3, (v / max) * 100)}%` }} />
            <span>{i + 1}월</span>{v != null && <small>{v}</small>}
          </div>
        ))}
      </div>
      {nb.rank > 0 && <p className="pva-small">우동직 학교 찾기에서 같은 지역·계열 학교 가운데 <b>{nb.rank}번째</b>로 보여요(플랜 순서 → 학교 이름 가나다순).</p>}
      <p className="pva-small">같은 사람은 하루 한 번, 우리 학교 선생님·관리자·검색 로봇은 빼고 세요. 주황은 원서 시즌(9~11월), 빈 달은 열기 전이거나 아직 안 온 달이에요.</p>

      <div className="pva-sub">④ 관심 행동</div>
      {d.interest ? (
        d.interest.pct != null
          ? <p>방문 {d.interest.visitors}명 중 <b>{d.interest.acted}명({d.interest.pct}%)</b>이 즐겨찾기·자료 받기·설명회 신청·문의·학과 찾기 테스트 중 하나를 했어요.</p>
          : <p className="pva-muted">아직 표본이 적어요 (지금 {d.interest.visitors}명 · {d.interest.min}명부터)</p>
      ) : <Lock title="관심 행동" plan={fp.interest} />}

      <div className="pva-sub">⑤ 학과별 관심도 · 많이 본 콘텐츠</div>
      {d.depts ? (
        <div className="pva-two">
          <ol className="rp-list">{d.depts.map((x) => <li key={x.name}>{x.name} — {x.people}명</li>)}</ol>
          {d.top.length > 0
            ? <ol className="rp-list">{d.top.map((x, i) => <li key={i}>[{x.kind}] {x.title} — {x.people}명</li>)}</ol>
            : <p className="pva-muted">아직 집계 중이에요.</p>}
        </div>
      ) : <Lock title="학과별 관심도·많이 본 콘텐츠" plan={fp.report} />}
      <p className="pva-small" style={{ marginTop: 8 }}>다른 학교와 비교한 숫자는 보여 주지 않아요. 이름·연락처 같은 개인 정보 없이 합계만 세요.</p>
    </div>
  );
}

export function ReportAndMail({ summary, refresh }) {
  const [msg, setMsg] = useState(null);
  const f = summary.features;
  const isAdmin = summary.me.role === "admin";
  const toggle = async () => {
    try { await pv.reportMail(!summary.report_mail); setMsg(okMsg(summary.report_mail ? "월간 메일을 껐어요." : "월간 메일을 켰어요.")); refresh(); }
    catch (e) { setMsg(errMsg(e.message)); }
  };
  return (
    <div className="panel">
      <h3>성과 리포트·메일</h3>
      {f.report ? (
        <p style={{ margin: "4px 0 10px" }}>
          매년 12월 1일에 그해 <b>입학 홍보 성과 리포트</b>가 저절로 만들어져요(교장선생님 보고용 PDF).{" "}
          {summary.report_ready
            ? <a className="btn btn-signal btn-sm" href="/preview-report" target="_blank" rel="noopener">리포트 보기·PDF</a>
            : <span className="pva-muted">첫 리포트는 {summary.report_first.slice(0, 4)}년 12월 1일에 만들어져요.</span>}
        </p>
      ) : <Lock title="연말 성과 리포트" plan={summary.feature_plans.report} />}
      {isAdmin && (
        <label className="pva-row" style={{ gap: 8, marginTop: 10, cursor: "pointer" }}>
          <input type="checkbox" checked={!!summary.report_mail} onChange={toggle} />
          <span>「이번 달 우리 학교」 메일 받기 <small className="pva-small" style={{ display: "inline" }}>매달 1일 총괄 선생님에게 · 한 일도 새 관심도 없으면 안 보내요</small></span>
        </label>
      )}
      {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 8 }}>{msg.text}</div>}
    </div>
  );
}

function download(name, href) {
  const a = document.createElement("a");
  a.href = href; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
}

export function LinkPanel({ summary }) {
  const { link, features: f, feature_plans: fp, school } = summary;
  const [png, setPng] = useState("");
  useEffect(() => {
    if (f.link && link.url) QRCode.toDataURL(link.url, { width: 1024, margin: 2 }).then(setPng).catch(() => setPng(""));
  }, [f.link, link.url]);
  const name = (school.short_name || school.name).replace(/\s/g, "");
  const svg = async () => {
    const text = await QRCode.toString(link.url, { type: "svg", margin: 2 });
    download(`${name}_QR.svg`, URL.createObjectURL(new Blob([text], { type: "image/svg+xml" })));
  };
  return (
    <div className="panel">
      <h3>우리 학교 전용 주소 · QR</h3>
      {!f.link ? <Lock title="학교 전용 주소·QR" plan={fp.link} /> : !link.url ? (
        <p className="pva-muted">전용 주소를 아직 정하지 않았어요. 우리동네 직업계고 운영팀이 정해 드려요(문의하기로 원하는 영문 주소를 알려 주세요).</p>
      ) : (
        <div className="pva-qr">
          {png && <img src={png} alt={`${school.name} 전용 주소 QR`} width={132} height={132} />}
          <div className="grow">
            <p className="pva-muted" style={{ margin: "0 0 6px" }}>우리 학교만 보이는 화면이에요(우동직 메뉴·다른 학교 없이). 안내문·포스터·학교 홈페이지 링크에 쓰세요.</p>
            <div className="pva-row" style={{ flexWrap: "wrap", gap: 6 }}>
              <span className="pva-mono" style={{ wordBreak: "break-all" }}>{link.url}</span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyText(link.url, "주소를 복사했어요.")}>주소 복사</button>
              <button type="button" className="btn btn-ghost btn-sm" disabled={!png} onClick={() => download(`${name}_QR.png`, png)}>QR PNG</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={svg}>QR SVG</button>
            </div>
            <p className="pva-small" style={{ marginTop: 6 }}>올해 전용 주소·QR로 들어온 방문 {link.visits_year}명</p>
          </div>
        </div>
      )}
    </div>
  );
}
