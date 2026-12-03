import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { get, post } from './api'

export interface Me {
  id: number
  username: string
  name: string
  role: 'super_admin' | 'school_admin' | 'teacher' | 'student'
  student_number?: string | null
  must_change_password: boolean
  school: null | {
    id: number
    name: string
    code: string
    license: { active: boolean; plan: string | null; ends_on: string | null; screen_monitoring: boolean; ai_practice: boolean }
  }
}

interface AuthCtx {
  me: Me | null
  loading: boolean
  setMe: (m: Me | null) => void
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

const Ctx = createContext<AuthCtx>(null as any)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const refresh = useCallback(async () => {
    try {
      setMe(await get<Me>('/api/auth/me'))
    } catch {
      setMe(null)
    } finally {
      setLoading(false)
    }
  }, [])
  const logout = useCallback(async () => {
    try {
      await post('/api/auth/logout')
    } finally {
      setMe(null)
    }
  }, [])
  useEffect(() => {
    refresh()
    const onExpired = () => setMe(null)
    window.addEventListener('auth:expired', onExpired)
    return () => window.removeEventListener('auth:expired', onExpired)
  }, [refresh])
  return <Ctx.Provider value={{ me, loading, setMe, refresh, logout }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)

export function homePath(role?: string): string {
  return role === 'super_admin' ? '/super' : role === 'school_admin' ? '/school' : role === 'teacher' ? '/teacher' : role === 'student' ? '/student' : '/login'
}
