// 학습자 화면(위쪽 메뉴 + 휴대폰 아래 메뉴)과 관리자 화면(왼쪽 메뉴).
import { lazy, Suspense, useEffect, useState } from "react";
import { SiteFooter } from "./LegalLinks";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, withTenant } from "../lib/api";
import { useAuth } from "../lib/auth";
import { TenantSwitcher } from "./TenantSwitch";
import { BillingBanner } from "./BillingBanner";
// 초대 창은 누를 때만 불러온다(첫 화면을 가볍게)
const InviteModal = lazy(() => import("../pages/admin/Users").then((m) => ({ default: m.InviteModal })));

function BrandMark({ tenant }) {
  const b = tenant?.branding || {};
  return (
    <NavLink to="/" className="brand" aria-label={`${b.site_title || tenant?.name || "LMS"} 홈`}>
      {b.logo_url ? <img src={withTenant(b.logo_url)} alt="" /> : <span className="dot" aria-hidden="true">{(tenant?.name || "L")[0]}</span>}
      <span>{b.site_title || tenant?.name || "LMS"}</span>
    </NavLink>
  );
}

function NotifBell() {
  const [n, setN] = useState(0);
  const loc = useLocation();
  useEffect(() => {
    api.get("/api/notifications?size=1").then((r) => setN(r.unread)).catch(() => {});
  }, [loc.pathname]);
  return (
    <NavLink to="/notifications" className="btn ghost icon-btn" aria-label={`알림 ${n}건`} title="알림">
      <span aria-hidden="true">🔔</span>{n > 0 && <span className="badge bad" style={{ marginLeft: -6 }}>{n > 99 ? "99+" : n}</span>}
    </NavLink>
  );
}

export function LearnerLayout() {
  const { tenant, user, isStaff, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  useEffect(() => { document.title = tenant?.branding?.site_title || tenant?.name || "LMS"; }, [loc.pathname, tenant]);
  return (
    <>
      <a href="#main" className="skip-link">본문 바로가기</a>
      <header className="app-top">
        <div className="inner">
          <BrandMark tenant={tenant} />
          <nav className="topnav" aria-label="주 메뉴">
            <NavLink to="/" end>홈</NavLink>
            {tenant?.site?.home && <NavLink to="/site/home">소개</NavLink>}
            <NavLink to="/catalog">강의</NavLink>
            <NavLink to="/my">내 학습</NavLink>
            <NavLink to="/community">커뮤니티</NavLink>
            <NavLink to="/store">이용권</NavLink>
          </nav>
          <div className="top-actions">
            <TenantSwitcher />
            {isStaff && <NavLink className="btn sm" to="/admin" onClick={() => { try { sessionStorage.removeItem("lms_learner_view"); } catch { /* */ } }}>관리</NavLink>}
            <NotifBell />
            <NavLink to="/account" className="btn ghost sm" title="내 계정">{user?.name}</NavLink>
            <button className="btn ghost sm" onClick={async () => { await logout(); nav("/login"); }}>로그아웃</button>
          </div>
        </div>
      </header>
      <Outlet />
      <SiteFooter className="app-foot" />
      <nav className="bottom-nav" aria-label="휴대폰 메뉴">
        <NavLink to="/" end><span aria-hidden="true">🏠</span>홈</NavLink>
        <NavLink to="/catalog"><span aria-hidden="true">📚</span>강의</NavLink>
        <NavLink to="/my"><span aria-hidden="true">📈</span>내 학습</NavLink>
        <NavLink to="/community"><span aria-hidden="true">💬</span>소통</NavLink>
        <NavLink to="/account"><span aria-hidden="true">👤</span>계정</NavLink>
      </nav>
    </>
  );
}

// 관리자 메뉴: 권한이 있는 항목만 보인다(서버도 같은 권한으로 막는다)
// 관리 메뉴: 하나의 일을 하려고 여러 메뉴를 오가지 않게 관련 화면을 묶었다.
// 왼쪽에는 묶음만 보이고, 묶음 안의 화면은 위쪽 탭으로 오간다(주소는 그대로라 예전 링크도 열린다).
const ADMIN_MENU = [
  ["운영", [
    ["대시보드", [["/admin", "대시보드", null]]],
    ["통계·보고서", [["/admin/analytics", "학습 통계", "analytics.read"], ["/admin/organizations", "조직별 비교", "analytics.read"],
      ["/admin/reports", "보고서", "analytics.read"], ["/admin/risk", "학습 중단·이탈", "progress.read"], ["/admin/security", "부정 수강 의심", "progress.read"]]],
  ]],
  ["교육", [
    ["강의·영상", [["/admin/courses", "강의", ["course.manage", "content.manage"]], ["/admin/curricula", "교육과정", "course.manage"],
      ["/admin/videos", "영상 보관함", ["course.manage", "content.manage"]], ["/admin/profile", "내 강사 프로필", ["course.manage", "content.manage", "tenant.settings"]]]],
    ["수강·출석", [["/admin/enrollments", "수강 현황", ["enrollment.manage", "progress.read"]], ["/admin/attendance", "출석", "attendance.manage"]]],
    ["시험·과제", [["/admin/exams", "시험", ["exam.manage", "exam.grade", "course.manage"]], ["/admin/assignments", "과제", ["assignment.manage", "assignment.grade", "course.manage"]],
      ["/admin/questions", "문제은행", ["exam.manage", "course.manage"]], ["/admin/grades", "종합 성적", "grade.manage"]]],
  ]],
  ["사람·소통", [
    ["사용자·조직", [["/admin/users", "사용자", "user.read"], ["/admin/invitations", "초대", "user.manage"],
      ["/admin/departments", "부서·조직도", "dept.manage"], ["/admin/roles", "권한", "role.manage"]]],
    ["소통·알림", [["/admin/boards", "게시판·신고", "board.moderate"], ["/admin/inquiries", "1:1 문의", "inquiry.manage"],
      ["/admin/surveys", "만족도 조사", "survey.manage"], ["/admin/notifications", "알림", "notification.manage"]]],
  ]],
  ["설정", [
    ["기관 설정", [["/admin/settings", "기관 설정", "tenant.settings"], ["/admin/site", "사이트 꾸미기", "tenant.settings"], ["/admin/plan", "이용권·연회비", ["tenant.settings", "billing.manage"], "saas"], ["/admin/billing", "결제·이용권", "billing.manage"], ["/admin/sales", "판매 설정", "billing.manage"], ["/admin/ai", "AI", "ai.manage"],
      ["/admin/integrations", "외부 연동", "integration.manage"], ["/admin/storage", "파일·작업", ["storage.manage", "content.manage"]], ["/admin/audit", "감사 기록", "audit.read"]]],
  ]],
];

const inTab = (path, to) => (to === "/admin" ? path === "/admin" || path === "/admin/" : path === to || path.startsWith(to + "/"));

export function AdminLayout() {
  const { tenant, user, can, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setOpen(false), [loc.pathname]);
  const allowed = (perm) => !perm || (Array.isArray(perm) ? can(...perm) : can(perm));
  // 권한이 있는 화면만 남긴 메뉴, 지금 보고 있는 묶음
  const menu = ADMIN_MENU.map(([group, hubs]) => [group, hubs
    // "saas" 표시 메뉴는 연회비로 쓰는 기관(강사 셀프 가입)에만
    .map(([name, tabs]) => [name, tabs.filter(([, , perm, only]) => allowed(perm) && (only !== "saas" || tenant?.billing))])
    .filter(([, tabs]) => tabs.length)]).filter(([, hubs]) => hubs.length);
  const hub = menu.flatMap(([, hubs]) => hubs).find(([, tabs]) => tabs.some(([to]) => inTab(loc.pathname, to)));
  // 펼친 묶음: 지금 보고 있는 묶음은 늘 펼친다. 다른 묶음은 눌러서 펼치고 접는다.
  const [expanded, setExpanded] = useState(() => new Set());
  const hubName = hub?.[0];
  useEffect(() => { if (hubName) setExpanded((s) => (s.has(hubName) ? s : new Set([...s, hubName]))); }, [hubName]);
  const toggle = (name) => setExpanded((s) => { const n = new Set(s); if (n.has(name)) n.delete(name); else n.add(name); return n; });
  const [invite, setInvite] = useState(false);
  return (
    <div className="admin">
      <a href="#main" className="skip-link">본문 바로가기</a>
      <aside className={`side ${open ? "open" : ""}`} aria-label="관리 메뉴">
        <BrandMark tenant={tenant} />
        {can("user.manage") && <button className="btn primary block side-invite" onClick={() => setInvite(true)}>+ 초대 링크 만들기</button>}
        {menu.map(([group, hubs]) => (
          <div key={group}>
            <h5>{group}</h5>
            {hubs.map(([name, tabs]) => {
              if (tabs.length === 1) {
                return <NavLink key={name} to={tabs[0][0]} end={tabs[0][0] === "/admin"}
                  className={() => (inTab(loc.pathname, tabs[0][0]) ? "active" : "")}>{name}</NavLink>;
              }
              const isOpen = expanded.has(name);
              const here = hub && hub[0] === name;
              return (
                <div key={name} className={`side-hub ${isOpen ? "open" : ""}`}>
                  <button type="button" className={`side-hub-btn ${here ? "here" : ""}`} aria-expanded={isOpen}
                    onClick={() => toggle(name)}>{name}<span className="caret" aria-hidden="true">▾</span></button>
                  {isOpen && <div className="side-sub">
                    {tabs.map(([to, label]) => (
                      <NavLink key={to} to={to} className={() => (inTab(loc.pathname, to) ? "active" : "")}>{label}</NavLink>
                    ))}
                  </div>}
                </div>
              );
            })}
          </div>
        ))}
        <h5>나</h5>
        <div style={{ padding: "2px 4px" }}><TenantSwitcher /></div>
        <NavLink to="/?learner=1">학습 화면으로</NavLink>
        {user?.is_platform_admin && <NavLink to="/platform">플랫폼 관리</NavLink>}
        <a href="#" onClick={async (e) => { e.preventDefault(); await logout(); nav("/login"); }}>로그아웃 ({user?.name})</a>
      </aside>
      <div className="admin-main">
        <div className="admin-bar">
          <button className="btn ghost icon-btn" onClick={() => setOpen((o) => !o)} aria-label="메뉴 열기" aria-expanded={open}>☰</button>
          <b>{tenant?.name} 관리</b>
        </div>
        <div className="billing-banner"><BillingBanner /></div>
        <Outlet />
        {invite && <Suspense fallback={null}><InviteModal onClose={() => setInvite(false)} /></Suspense>}
      </div>
      {open && <div className="modal-back" style={{ zIndex: 45, background: "rgba(0,0,0,.3)" }} onClick={() => setOpen(false)} />}
    </div>
  );
}
