// 학습자 화면(위쪽 메뉴 + 휴대폰 아래 메뉴)과 관리자 화면(왼쪽 메뉴).
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, withTenant } from "../lib/api";
import { useAuth } from "../lib/auth";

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
            <NavLink to="/catalog">강의</NavLink>
            <NavLink to="/my">내 학습</NavLink>
            <NavLink to="/community">커뮤니티</NavLink>
            <NavLink to="/store">이용권</NavLink>
          </nav>
          <div className="top-actions">
            {isStaff && <NavLink className="btn sm" to="/admin">관리</NavLink>}
            <NotifBell />
            <NavLink to="/account" className="btn ghost sm" title="내 계정">{user?.name}</NavLink>
            <button className="btn ghost sm" onClick={async () => { await logout(); nav("/login"); }}>로그아웃</button>
          </div>
        </div>
      </header>
      <Outlet />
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
const ADMIN_MENU = [
  ["운영", [
    ["/admin", "대시보드", null], ["/admin/analytics", "학습 통계", "analytics.read"], ["/admin/organizations", "조직별 비교", "analytics.read"],
    ["/admin/reports", "보고서", "analytics.read"],
  ]],
  ["사람", [
    ["/admin/users", "사용자", "user.read"], ["/admin/departments", "부서·조직도", "dept.manage"], ["/admin/roles", "권한", "role.manage"],
    ["/admin/invitations", "초대", "user.manage"],
  ]],
  ["교육", [
    ["/admin/courses", "강의", ["course.manage", "content.manage"]], ["/admin/curricula", "교육과정", "course.manage"],
    ["/admin/videos", "영상·자막", ["course.manage", "content.manage"]], ["/admin/enrollments", "수강 현황", ["enrollment.manage", "progress.read"]],
    ["/admin/risk", "학습 중단·이탈", "progress.read"],
  ]],
  ["평가", [
    ["/admin/questions", "문제은행", ["exam.manage", "course.manage"]], ["/admin/exams", "시험", ["exam.manage", "exam.grade", "course.manage"]],
    ["/admin/assignments", "과제", ["assignment.manage", "assignment.grade", "course.manage"]], ["/admin/grades", "종합 성적", "grade.manage"],
    ["/admin/attendance", "출석", "attendance.manage"],
  ]],
  ["소통", [
    ["/admin/boards", "게시판·신고", "board.moderate"], ["/admin/inquiries", "1:1 문의", "inquiry.manage"], ["/admin/surveys", "만족도 조사", "survey.manage"],
    ["/admin/notifications", "알림", "notification.manage"],
  ]],
  ["서비스", [
    ["/admin/ai", "AI", "ai.manage"], ["/admin/billing", "결제·이용권", "billing.manage"], ["/admin/integrations", "외부 연동", "integration.manage"],
    ["/admin/storage", "파일·작업", ["storage.manage", "content.manage"]], ["/admin/security", "부정 수강 의심", "progress.read"],
    ["/admin/audit", "감사 기록", "audit.read"], ["/admin/settings", "기관 설정", "tenant.settings"],
  ]],
];

export function AdminLayout() {
  const { tenant, user, can, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setOpen(false), [loc.pathname]);
  const allowed = (perm) => !perm || (Array.isArray(perm) ? can(...perm) : can(perm));
  return (
    <div className="admin">
      <a href="#main" className="skip-link">본문 바로가기</a>
      <aside className={`side ${open ? "open" : ""}`} aria-label="관리 메뉴">
        <BrandMark tenant={tenant} />
        {ADMIN_MENU.map(([group, items]) => {
          const vis = items.filter(([, , perm]) => allowed(perm));
          if (!vis.length) return null;
          return (
            <div key={group}>
              <h5>{group}</h5>
              {vis.map(([to, label]) => <NavLink key={to} to={to} end={to === "/admin"}>{label}</NavLink>)}
            </div>
          );
        })}
        <h5>나</h5>
        <NavLink to="/">학습 화면으로</NavLink>
        {user?.is_platform_admin && <NavLink to="/platform">플랫폼 관리</NavLink>}
        <a href="#" onClick={async (e) => { e.preventDefault(); await logout(); nav("/login"); }}>로그아웃 ({user?.name})</a>
      </aside>
      <div className="admin-main">
        <div className="admin-bar">
          <button className="btn ghost icon-btn" onClick={() => setOpen((o) => !o)} aria-label="메뉴 열기" aria-expanded={open}>☰</button>
          <b>{tenant?.name} 관리</b>
        </div>
        <Outlet />
      </div>
      {open && <div className="modal-back" style={{ zIndex: 45, background: "rgba(0,0,0,.3)" }} onClick={() => setOpen(false)} />}
    </div>
  );
}
