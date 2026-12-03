import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import './styles.css'
import { AuthProvider, homePath, useAuth } from './lib/auth'
import { ToastProvider, Spinner } from './components/ui'
import { useTheme } from './components/Shell'
import Login from './pages/Login'
import Account from './pages/Account'
import NetworkCheck from './pages/NetworkCheck'
import SuperAdmin from './pages/SuperAdmin'
import SchoolAdmin from './pages/SchoolAdmin'
import TeacherHome from './pages/TeacherHome'
import SessionForm from './pages/SessionForm'
import ControlRoom from './pages/ControlRoom'
import SessionResult from './pages/SessionResult'
import ProjectGallery from './pages/ProjectGallery'
import StudentHome from './pages/StudentHome'
import Workspace from './pages/Workspace'

function Guard({ role, children }: { role: string; children: ReactNode }) {
  const { me, loading } = useAuth()
  if (loading)
    return (
      <div className="auth-page">
        <Spinner />
      </div>
    )
  if (!me) return <Navigate to="/login" replace />
  if (me.must_change_password) return <Navigate to="/account?first=1" replace />
  if (me.role !== role) return <Navigate to={homePath(me.role)} replace />
  return <>{children}</>
}

function Home() {
  const { me, loading } = useAuth()
  if (loading) return null
  return <Navigate to={me ? homePath(me.role) : '/login'} replace />
}

function App() {
  useTheme()
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<Login />} />
      <Route path="/account" element={<Account />} />
      <Route path="/network-check" element={<NetworkCheck />} />
      <Route path="/super/*" element={<Guard role="super_admin"><SuperAdmin /></Guard>} />
      <Route path="/school/*" element={<Guard role="school_admin"><SchoolAdmin /></Guard>} />
      <Route path="/teacher" element={<Guard role="teacher"><TeacherHome /></Guard>} />
      <Route path="/teacher/usage" element={<Guard role="teacher"><TeacherHome tab="usage" /></Guard>} />
      <Route path="/teacher/templates" element={<Guard role="teacher"><TeacherHome tab="templates" /></Guard>} />
      <Route path="/teacher/sessions/new" element={<Guard role="teacher"><SessionForm /></Guard>} />
      <Route path="/teacher/sessions/:id" element={<Guard role="teacher"><ControlRoom /></Guard>} />
      <Route path="/teacher/sessions/:id/result" element={<Guard role="teacher"><SessionResult /></Guard>} />
      <Route path="/teacher/sessions/:id/projects" element={<Guard role="teacher"><ProjectGallery /></Guard>} />
      <Route path="/student" element={<Guard role="student"><StudentHome /></Guard>} />
      <Route path="/student/sessions/:id" element={<Guard role="student"><Workspace /></Guard>} />
      <Route path="*" element={<Home />} />
    </Routes>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
