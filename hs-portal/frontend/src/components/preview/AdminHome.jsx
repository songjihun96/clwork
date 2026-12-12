// 운영 현황: 플랜 · 할 일 · 숫자 카드 · 공유 주소. 학교 홈페이지 배너는 12/1 에 없앴다(최종판).
import { dot } from "../../previewApi";
import { copyText, Msi, SOURCE_LABEL } from "./AdminCommon";
import { InterestPanel, LinkPanel, ReportAndMail } from "./AdminInterest";

function Stat({ label, value, unit, children }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <div className="stat-value">{value}<small> {unit}</small></div>
      {children && <p>{children}</p>}
    </div>
  );
}

/** 오픈 전 온보딩 체크리스트(점검답변지 4-3). 서버가 실제 데이터로 완료 여부를 정한다 — 손으로 체크하지 않는다.
 *  다 마치면 접힌 한 줄로 줄어든다. */
function Onboarding({ items, go }) {
  const done = items.filter((x) => x.done).length;
  const all = done === items.length;
  const pct = Math.round((done * 100) / items.length);
  const open = (x) => {
    if (x.tab) { window.location.href = `/my-school?tab=${x.tab}`; return; }
    go(x.sub);
  };
  return (
    <details className="panel pva-onb" open={!all}>
      <summary>
        <span className="t">오픈 전 체크리스트</span>
        <span className="n">{all ? "모두 마쳤어요" : `${done} / ${items.length} 완료`}</span>
        <span className="pva-onb-bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
      </summary>
      <p className="pva-muted" style={{ margin: "10px 0 8px" }}>
        중학생에게 학교 미리보기를 알리기 전에 채워 두면 좋은 것들이에요. 입력하면 저절로 체크돼요.
        빈 칸은 중학생 화면에서 숨겨지니, 덜 채워도 화면이 깨지지는 않아요.
      </p>
      <ol className="pva-onb-list">
        {items.map((x, i) => (
          <li key={x.key} className={x.done ? "done" : ""}>
            <span className="mark" aria-label={x.done ? "완료" : "아직"}>{x.done ? "✓" : i + 1}</span>
            <div className="body">
              <b>{x.title}</b>
              <span className="desc">{x.desc}{x.note && !x.done ? ` (${x.note})` : ""}</span>
            </div>
            {!x.done && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => open(x)}>하러 가기</button>
            )}
          </li>
        ))}
      </ol>
      <p className="pva-small" style={{ marginTop: 8 }}>
        마지막으로 「중학생 화면 보기」로 우리 학교 화면을 직접 열어 보고, 휴대폰으로도 한 번 확인해 주세요.
      </p>
    </details>
  );
}

// 플랜별 기능 이름(서버 features 키와 같다).
export const FEATURE_NAME = {
  career: "졸업 후 진로", session: "학교설명회 신청", content: "자료실·영상·학과 찾기 테스트",
  faq: "자주 묻는 문의·3일 재알림", story: "선배 이야기",
  interest: "관심 행동 통계", report: "학과별 관심도·연말 성과 리포트", link: "학교 전용 주소·QR",
};

const fmtFree = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${y}년 ${m}월 ${d}일`; };

/** 이 학교 플랜(명세서 1-1장). 켜진 기능과 🔒 기능, 계정 수를 한눈에. */
function PlanPanel({ summary }) {
  const { plan, features: f, feature_plans: fp, accounts } = summary;
  return (
    <div className="panel">
      <div className="pva-row between" style={{ flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>이 학교 플랜: {plan.label}{plan.paused ? " (기간 정지 중 — 무료로 보여요)" : ""}</h3>
        {summary.me.role === "admin" && !plan.free_until && <a className="btn btn-ghost btn-sm" href="/my-school?tab=plan">플랜 비교·바꾸기</a>}
      </div>
      {plan.free_until && !plan.paused && (
        <p className="pva-small" style={{ margin: "6px 0 0" }}>
          {fmtFree(plan.free_until)}까지 모든 학교가 프리미엄 혜택을 무료로 써요. 따로 신청하거나 결제하지 않아도 돼요.
        </p>
      )}
      <ul className="pva-plan">
        <li className="on">학교 정보·학과 소개·언론 보도·문의 답변 <small>모든 플랜</small></li>
        {Object.keys(FEATURE_NAME).map((k) => (
          <li key={k} className={f[k] ? "on" : "off"}>
            {f[k] ? "" : "🔒 "}{FEATURE_NAME[k]}
            {!f[k] && fp[k] && <small>{fp[k]} 플랜부터</small>}
          </li>
        ))}
        <li className="on">
          선생님 계정 {accounts.used}개 사용
          <small>{accounts.limit == null ? "제한 없음" : `${accounts.limit}개까지(총괄 포함)`}</small>
        </li>
      </ul>
      <p className="pva-small" style={{ marginTop: 8 }}>
        플랜에 없는 기능은 중학생 화면에서 숨겨요. 플랜을 내려도 입력한 내용은 지우지 않고, 다시 올리면 바로 보여요.
      </p>
    </div>
  );
}

export default function AdminHome({ summary, go, refresh }) {
  const { todo, numbers: n, features: f, page_url: pageUrl, share_url: shareUrl } = summary;

  const todos = [
    [todo.unanswered, "답변을 기다리는 문의", "inbox", true],
    [todo.overdue, "3일 넘게 답이 없는 문의", "inbox", true],
    [todo.stories_pending, "확인을 기다리는 선배 이야기", "story", f.story],
    [todo.reported, "신고가 들어온 선배 이야기", "story", f.story],
    [todo.closing.length, "신청 마감이 3일 안 남은 설명회", "session", f.session],
    [todo.empty_video, "비어 있는 영상 칸", "video", f.content],
  ].filter((x) => x[3]);

  const sources = Object.entries(n.visits_by_source || {}).filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1]);
  const testRate = n.test_start_30d > 0 ? Math.round((n.test_done_30d * 100) / n.test_start_30d) : null;

  return (
    <>
      {summary.onboarding && summary.onboarding.length > 0 && <Onboarding items={summary.onboarding} go={go} />}

      <PlanPanel summary={summary} />

      <div className="panel">
        <h3>할 일</h3>
        <div className="pva-todo">
          {todos.map(([cnt, label, sub]) => (
            <button key={label} type="button" onClick={() => go(sub)}>
              <span className="t">{label}</span>
              <span className={`n ${cnt > 0 ? "on" : "zero"}`}>{cnt > 0 ? `${cnt}건` : "없음"}</span>
              <Msi name="chevron_right" />
            </button>
          ))}
        </div>
        {f.session && todo.closing.length > 0 && (
          <p className="pva-small" style={{ marginTop: 6 }}>
            마감 임박: {todo.closing.map((e) => `${e.title}(${dot(e.close)} 마감)`).join(" · ")}
          </p>
        )}
      </div>

      <div className="panel">
        <h3>숫자로 보기</h3>
        <div className="pva-stats">
          <Stat label="최근 30일 방문" value={n.visits_30d} unit="명">
            {sources.length > 0
              ? sources.map(([k, v]) => `${SOURCE_LABEL[k] || k} ${v}`).join(" · ")
              : "같은 사람은 하루 한 번만 세요"}
          </Stat>
          {f.content && (
            <Stat label="학과 찾기 테스트(30일)" value={n.test_start_30d} unit="명 시작">
              완료 {n.test_done_30d}명{testRate !== null ? ` · 끝까지 한 비율 ${testRate}%` : ""}
            </Stat>
          )}
          <Stat label="받은 문의" value={n.inquiries} unit="건">답변 {n.answered}건</Stat>
          {n.avg_first_answer_days !== null && n.avg_first_answer_days !== undefined && (
            <Stat label="평균 첫 답변" value={n.avg_first_answer_days} unit="일">문의한 날부터 첫 답변까지</Stat>
          )}
          {f.story && <Stat label="공개된 선배 이야기" value={n.stories_pub} unit="편">사실 확인을 마친 글</Stat>}
          {f.session && (
            <Stat label="설명회 신청" value={n.session_apps} unit="건">
              {n.session_people > 0 ? `모두 ${n.session_people}명` : null}
            </Stat>
          )}
          {f.content && <Stat label="자료 내려받기" value={n.downloads} unit="회">자료실 전체</Stat>}
        </div>
        <p className="pva-small" style={{ marginTop: 10 }}>
          실제로 쌓인 숫자만 보여요. 계산할 데이터가 없는 칸은 숨겨요.
        </p>
      </div>

      <InterestPanel summary={summary} />
      <ReportAndMail summary={summary} refresh={refresh} />
      <LinkPanel summary={summary} />

      <div className="panel">
        <h3>우리 학교 화면 주소</h3>
        <p className="pva-muted" style={{ marginBottom: 8 }}>
          중학생은 우동직에서 학교를 검색해 들어와요. 카카오톡·문자로 보낼 때는 아래 공유 주소를 쓰면 공유로 들어온 방문을 따로 세요.
        </p>
        <div className="pva-scroll">
          <table className="table">
            <tbody>
              {[["우리 학교 화면", pageUrl], ["카카오톡·문자로 보내는 주소", shareUrl]].map(([label, url]) => (
                <tr key={label}>
                  <td style={{ whiteSpace: "nowrap" }}>{label}</td>
                  <td className="pva-mono" style={{ wordBreak: "break-all" }}>{url}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <button type="button" className="btn btn-ghost btn-sm" style={{ whiteSpace: "nowrap" }}
                      onClick={() => copyText(url, "주소를 복사했어요.")}>복사</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
