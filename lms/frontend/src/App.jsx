import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AdminLayout, LearnerLayout } from "./components/Layouts";
import { Loading, ToastHost } from "./components/ui";
import { AuthProvider, useAuth } from "./lib/auth";

// 배포 전에 열어 둔 탭은 지워진 옛 화면 파일을 찾는다 → 한 번만 새로 고쳐 새 파일을 받는다(흰 화면 방지)
const L = (f, name) => lazy(() => f().then((m) => {
  try { sessionStorage.removeItem("lms_chunk_reload"); } catch { /* */ }
  return { default: m[name] };
}, (err) => {
  let tried = false;
  try { tried = sessionStorage.getItem("lms_chunk_reload") === "1"; sessionStorage.setItem("lms_chunk_reload", "1"); } catch { /* */ }
  if (!tried) { location.reload(); return new Promise(() => {}); }
  throw err;
}));
const learnAuth = () => import("./pages/learn/Auth");
const home = () => import("./pages/learn/Home");
const catalog = () => import("./pages/learn/Catalog");
const player = () => import("./pages/learn/Player");
const my = () => import("./pages/learn/My");
const exam = () => import("./pages/learn/Exam");
const community = () => import("./pages/learn/Community");
const store = () => import("./pages/learn/Store");
const account = () => import("./pages/learn/Account");
const aDash = () => import("./pages/admin/Dashboard");
const aUsers = () => import("./pages/admin/Users");
const aCourses = () => import("./pages/admin/Courses");
const aVideos = () => import("./pages/admin/Videos");
const aAssess = () => import("./pages/admin/Assess");
const aEngage = () => import("./pages/admin/Engage");
const aServices = () => import("./pages/admin/Services");
const plat = () => import("./pages/platform/Platform");
const legal = () => import("./pages/Legal");
const plan = () => import("./pages/admin/Plan");
const discover = () => import("./pages/learn/Discover");
const profile = () => import("./pages/admin/Profile");
const sales = () => import("./pages/admin/Sales");
const siteAdmin = () => import("./pages/admin/Site");

const P = {
  Instructor: L(discover, "InstructorPage"), AProfile: L(profile, "Profile"),
  Portal: L(() => import("./pages/learn/Portal"), "Portal"),
  Login: L(learnAuth, "Login"), Signup: L(learnAuth, "Signup"), OAuthDone: L(learnAuth, "OAuthDone"), CheckIn: L(learnAuth, "CheckIn"),
  Home: L(home, "Home"), Catalog: L(catalog, "Catalog"), Course: L(catalog, "CourseDetail"), Curriculum: L(catalog, "CurriculumDetail"),
  Player: L(player, "Player"), My: L(my, "My"), Exam: L(exam, "ExamPage"), Attempt: L(exam, "AttemptPage"), Assignment: L(exam, "AssignmentPage"),
  Community: L(community, "Community"), Board: L(community, "BoardPage"), Post: L(community, "PostPage"), Inquiry: L(community, "InquiryPage"),
  Surveys: L(community, "Surveys"), Store: L(store, "Store"), Notifications: L(account, "Notifications"), Account: L(account, "Account"),
  ADash: L(aDash, "Dashboard"), AAnalytics: L(aDash, "Analytics"), AOrg: L(aDash, "Organizations"), AReports: L(aDash, "Reports"), ARisk: L(aDash, "Risk"),
  AUsers: L(aUsers, "Users"), AUser: L(aUsers, "UserDetail"), ADepts: L(aUsers, "Departments"), ARoles: L(aUsers, "Roles"), AInv: L(aUsers, "Invitations"),
  ACourses: L(aCourses, "Courses"), ACourse: L(aCourses, "CourseEditor"), ACurricula: L(aCourses, "Curricula"), ACurriculum: L(aCourses, "CurriculumEditor"),
  AEnroll: L(aCourses, "Enrollments"), AVideos: L(aVideos, "Videos"), AVideo: L(aVideos, "VideoDetail"),
  AQuestions: L(aAssess, "Questions"), AExams: L(aAssess, "Exams"), AExam: L(aAssess, "ExamEditor"), AAttempt: L(aAssess, "AttemptGrading"),
  AAssignments: L(aAssess, "Assignments"), AAssignment: L(aAssess, "AssignmentReview"), AGrades: L(aAssess, "Grades"),
  AAttendance: L(aAssess, "Attendance"), AQr: L(aAssess, "QrScreen"),
  ABoards: L(aEngage, "Boards"), AInquiries: L(aEngage, "Inquiries"), ASurveys: L(aEngage, "Surveys"), ANotif: L(aEngage, "Notifications"),
  AAI: L(aServices, "AI"), ABilling: L(aServices, "Billing"), AIntegrations: L(aServices, "Integrations"), AStorage: L(aServices, "Storage"),
  ASecurity: L(aServices, "Security"), AAudit: L(aServices, "Audit"), ASettings: L(aServices, "Settings"),
  Platform: L(plat, "Platform"), Start: L(() => import("./pages/Start"), "Start"), APlan: L(plan, "Plan"), ASales: L(sales, "Sales"), ASite: L(siteAdmin, "Site"),
  SiteEditor: L(() => import("./pages/admin/SiteEditor"), "SiteEditor"), SitePublic: L(() => import("./pages/SitePublic"), "SitePublic"),
  Terms: L(legal, "Terms"), InstructorTerms: L(legal, "InstructorTerms"), Privacy: L(legal, "Privacy"),
};

function RequireAuth({ children, staff }) {
  const { user, ready, isStaff, tenant } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading />;
  // 꾸민 첫 화면이 있으면 로그인하지 않은 방문자는 그 화면을 본다
  if (!user && loc.pathname === "/" && tenant?.site?.home) return <P.SitePublic slug="home" />;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (staff && !isStaff) return <Navigate to="/" replace />;
  return children;
}

function TenantGate({ children }) {
  const { ready, tenantError } = useAuth();
  if (!ready) return <Loading />;
  if (tenantError) {
    // 공용 주소(기관 도메인이 아닌 곳)로 들어왔으면 기관을 고르는 포털을 보여 준다
    if (tenantError.code === "tenant_not_found") return <P.Portal />;
    return (
      <div className="auth-wrap"><div className="card auth-card">
        <h1>기관을 찾을 수 없습니다</h1>
        <p className="muted">{tenantError.message}</p>
        <p className="small muted">개발 환경이라면 주소 뒤에 <span className="mono">?tenant=기관주소</span> 를 붙여 들어오세요.</p>
      </div></div>
    );
  }
  return children;
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastHost>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/platform/*" element={<P.Platform />} />
            <Route path="/start" element={<P.Start />} />
            <Route path="/terms" element={<P.Terms />} />
            <Route path="/terms/instructor" element={<P.InstructorTerms />} />
            <Route path="/privacy" element={<P.Privacy />} />
            <Route path="*" element={
              <AuthProvider>
                <TenantGate>
                  <Suspense fallback={<Loading />}>
                    <Routes>
                      <Route path="/login" element={<P.Login />} />
                      <Route path="/signup" element={<P.Signup />} />
                      <Route path="/oauth/:provider" element={<P.OAuthDone />} />
                      <Route path="/checkin" element={<RequireAuth><P.CheckIn /></RequireAuth>} />
                      <Route path="/site/:slug" element={<P.SitePublic />} />
                      <Route path="/admin/site/:id/edit" element={<RequireAuth staff><P.SiteEditor /></RequireAuth>} />
                      <Route path="/admin/attendance/qr/:sid" element={<RequireAuth staff><P.AQr /></RequireAuth>} />
                      <Route element={<RequireAuth><LearnerLayout /></RequireAuth>}>
                        <Route path="/" element={<P.Home />} />
                        <Route path="/catalog" element={<P.Catalog />} />
                        <Route path="/instructors/:id" element={<P.Instructor />} />
                        <Route path="/courses/:id" element={<P.Course />} />
                        <Route path="/curricula/:id" element={<P.Curriculum />} />
                        <Route path="/learn/:lessonId" element={<P.Player />} />
                        <Route path="/my" element={<P.My />} />
                        <Route path="/exams/:id" element={<P.Exam />} />
                        <Route path="/attempts/:id" element={<P.Attempt />} />
                        <Route path="/assignments/:id" element={<P.Assignment />} />
                        <Route path="/community" element={<P.Community />} />
                        <Route path="/boards/:id" element={<P.Board />} />
                        <Route path="/posts/:id" element={<P.Post />} />
                        <Route path="/inquiries/:id" element={<P.Inquiry />} />
                        <Route path="/surveys" element={<P.Surveys />} />
                        <Route path="/store" element={<P.Store />} />
                        <Route path="/billing" element={<P.Store />} />
                        <Route path="/notifications" element={<P.Notifications />} />
                        <Route path="/account" element={<P.Account />} />
                      </Route>
                      <Route path="/admin" element={<RequireAuth staff><AdminLayout /></RequireAuth>}>
                        <Route index element={<P.ADash />} />
                        <Route path="analytics" element={<P.AAnalytics />} />
                        <Route path="organizations" element={<P.AOrg />} />
                        <Route path="reports" element={<P.AReports />} />
                        <Route path="risk" element={<P.ARisk />} />
                        <Route path="users" element={<P.AUsers />} />
                        <Route path="users/:id" element={<P.AUser />} />
                        <Route path="departments" element={<P.ADepts />} />
                        <Route path="roles" element={<P.ARoles />} />
                        <Route path="invitations" element={<P.AInv />} />
                        <Route path="courses" element={<P.ACourses />} />
                        <Route path="profile" element={<P.AProfile />} />
                        <Route path="courses/:id" element={<P.ACourse />} />
                        <Route path="curricula" element={<P.ACurricula />} />
                        <Route path="curricula/:id" element={<P.ACurriculum />} />
                        <Route path="enrollments" element={<P.AEnroll />} />
                        <Route path="videos" element={<P.AVideos />} />
                        <Route path="videos/:id" element={<P.AVideo />} />
                        <Route path="questions" element={<P.AQuestions />} />
                        <Route path="exams" element={<P.AExams />} />
                        <Route path="exams/:id" element={<P.AExam />} />
                        <Route path="attempts/:id" element={<P.AAttempt />} />
                        <Route path="assignments" element={<P.AAssignments />} />
                        <Route path="assignments/:id" element={<P.AAssignment />} />
                        <Route path="grades" element={<P.AGrades />} />
                        <Route path="attendance" element={<P.AAttendance />} />
                        <Route path="boards" element={<P.ABoards />} />
                        <Route path="inquiries" element={<P.AInquiries />} />
                        <Route path="surveys" element={<P.ASurveys />} />
                        <Route path="notifications" element={<P.ANotif />} />
                        <Route path="ai" element={<P.AAI />} />
                        <Route path="billing" element={<P.ABilling />} />
                        <Route path="plan" element={<P.APlan />} />
                        <Route path="sales" element={<P.ASales />} />
                        <Route path="site" element={<P.ASite />} />
                        <Route path="integrations" element={<P.AIntegrations />} />
                        <Route path="storage" element={<P.AStorage />} />
                        <Route path="security" element={<P.ASecurity />} />
                        <Route path="audit" element={<P.AAudit />} />
                        <Route path="settings" element={<P.ASettings />} />
                      </Route>
                      <Route path="*" element={<Navigate to="/" replace />} />
                    </Routes>
                  </Suspense>
                </TenantGate>
              </AuthProvider>
            } />
          </Routes>
        </Suspense>
      </ToastHost>
    </BrowserRouter>
  );
}
