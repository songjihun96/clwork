// 학교 관리 > 학교 미리보기(선생님 탭). 서버는 backend/app/preview.py 의 /api/preview/admin/*.
// 총괄(학교 계정)·입학 담당·학과 담당이 함께 쓰고, 무엇을 고칠 수 있는지는 서버 응답(can_edit 등)대로 따른다.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { pv } from "../../previewApi";
import "../../preview.css";
import "../../preview-admin.css";
import { Loading } from "./AdminCommon";
import AdminHome from "./AdminHome";
import AdminInbox from "./AdminInbox";
import AdminDepts from "./AdminDepts";
import AdminCareer from "./AdminCareer";
import AdminStories from "./AdminStories";
import AdminSessions from "./AdminSessions";
import AdminLibrary from "./AdminLibrary";
import AdminNotices from "./AdminNotices";
import AdminVideos from "./AdminVideos";
import AdminPress from "./AdminPress";

const SUBS = [
  ["home", "운영 현황"],
  ["inbox", "문의 답변"],
  ["dept", "학과 정보"],
  ["career", "졸업생 진로"],
  ["story", "선배 이야기 관리"],
  ["session", "설명회 관리"],
  ["lib", "자료실 관리"],
  ["notice", "학교 공지사항"],
  ["video", "영상 관리"],
  ["press", "보도자료"],
];
// '선생님 계정'은 2026-12-01 학교 관리의 독립 탭(TeacherAccountsTab)으로 옮겼다. 예전 링크(sub=acct)는 그 탭으로 보낸다.

// 플랜에 따라 잠기는 메뉴(명세서 1-1장: 선생님 화면은 「🔒 베이직」처럼 보이고, 누르면 안내).
const SUB_FEATURE = { career: "career", story: "story", session: "session", lib: "content", notice: "content", video: "content" };

function Locked({ label, plan, isAdmin }) {
  return (
    <div className="panel">
      <h3>🔒 {label}</h3>
      <p className="pva-muted" style={{ margin: "6px 0 12px" }}>
        {plan ? `${plan} 플랜부터 쓸 수 있어요.` : "지금 플랜에서는 쓸 수 없어요."} 플랜에 없는 기능은 중학생 화면에서도 숨겨져요.
        예전에 입력한 내용은 지우지 않았으니, 플랜을 올리면 바로 다시 보여요.
      </p>
      {isAdmin
        ? <a className="btn btn-signal" href="/my-school?tab=plan">플랜 비교·바꾸기</a>
        : <p className="pva-small">플랜은 총괄 선생님(학교 계정)이 바꿀 수 있어요.</p>}
    </div>
  );
}

export default function PreviewAdmin() {
  const [summary, setSummary] = useState(null);
  const [err, setErr] = useState("");
  const [sub, setSub] = useState(() => {
    const s = new URLSearchParams(window.location.search).get("sub");
    if (s === "acct") { window.location.replace("/my-school?tab=teachers"); return "home"; }
    return SUBS.some(([k]) => k === s) ? s : "home";
  });

  const refresh = useCallback(() => pv.summary()
    .then((s) => { setSummary(s); setErr(""); })
    .catch((e) => setErr(e.message)), []);

  useEffect(() => { refresh(); }, [refresh]);

  if (err && !summary) {
    return (
      <div className="pva">
        <div className="notice notice-error">{err}</div>
        <div><button className="btn btn-ghost btn-sm" onClick={refresh}>다시 불러오기</button></div>
      </div>
    );
  }
  if (!summary) return <div className="pva"><Loading /></div>;

  const { me, todo, school } = summary;
  const isAdmin = me.role === "admin";
  const subs = SUBS;
  const cur = subs.some(([k]) => k === sub) ? sub : "home";
  const count = { inbox: todo.unanswered, story: todo.stories_pending };
  const props = { summary, refresh, go: setSub };
  const lockOf = (k) => (SUB_FEATURE[k] && !summary.features[SUB_FEATURE[k]] ? summary.feature_plans[SUB_FEATURE[k]] || "잠김" : "");
  const curLabel = subs.find(([k]) => k === cur)?.[1] || "";

  return (
    <div className="pva">
      <div className="pva-top">
        <div className="grow">
          <span className="label">학교 미리보기 관리</span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
            <b style={{ fontSize: 15 }}>{me.name} 선생님</b>
            <span className="badge badge-cat">{me.label}</span>
          </div>
        </div>
        <Link className="btn btn-ghost btn-sm" to={`/schools/${school.id}`} target="_blank" rel="noopener">
          중학생 화면 보기
        </Link>
      </div>

      <div className="iv-regions pva-subs" role="tablist" aria-label="학교 미리보기 관리 메뉴">
        {subs.map(([k, label]) => {
          const lock = lockOf(k);
          return (
            <button key={k} type="button" role="tab" aria-selected={cur === k}
              className={`iv-region ${cur === k ? "on" : ""}${lock ? " locked" : ""}`} onClick={() => setSub(k)}>
              {label}{lock ? <small> 🔒 {lock}</small> : count[k] > 0 && <small> {count[k]}</small>}
            </button>
          );
        })}
      </div>

      <div className="pva-body">
        {lockOf(cur) ? <Locked label={curLabel} plan={summary.feature_plans[SUB_FEATURE[cur]]} isAdmin={isAdmin} /> : <>
        {cur === "home" && <AdminHome {...props} />}
        {cur === "inbox" && <AdminInbox {...props} />}
        {cur === "dept" && <AdminDepts {...props} />}
        {cur === "career" && <AdminCareer {...props} />}
        {cur === "story" && <AdminStories {...props} />}
        {cur === "session" && <AdminSessions {...props} />}
        {cur === "lib" && <AdminLibrary {...props} />}
        {cur === "notice" && <AdminNotices {...props} />}
        {cur === "video" && <AdminVideos {...props} />}
        {cur === "press" && <AdminPress {...props} />}
        </>}
      </div>
    </div>
  );
}
