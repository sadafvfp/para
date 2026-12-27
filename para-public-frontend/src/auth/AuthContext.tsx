import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'

import {
  clearClientAuthState,
  ensureCsrfCookie,
  fetchAuthSession,
  loginWithCredentials,
  logoutSession,
  subscribeSessionExpired,
} from '../api/client'
import type { AuthMeResponse } from '../domain/types'

export type AuthUser = {
  username: string
  is_superuser: boolean
  is_staff: boolean
}

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated'

type AuthContextValue = {
  status: AuthStatus
  user: AuthUser | null
  isAuthenticated: boolean
  sessionExpired: boolean
  clearSessionExpired: () => void
  login: (username: string, password: string) => Promise<AuthUser>
  logout: () => Promise<void>
  refreshSession: () => Promise<AuthUser | null>
}

const AuthContext = createContext<AuthContextValue | null>(null)

function toAuthUser(me: AuthMeResponse): AuthUser | null {
  if (!me.authenticated || !me.username) {
    return null
  }
  return {
    username: me.username,
    is_superuser: Boolean(me.is_superuser),
    is_staff: Boolean(me.is_staff),
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [sessionExpired, setSessionExpired] = useState(false)
  const wasAuthenticatedRef = useRef(false)
  const loggingOutRef = useRef(false)

  const applyUser = useCallback((nextUser: AuthUser | null) => {
    setUser(nextUser)
    setStatus(nextUser ? 'authenticated' : 'unauthenticated')
    wasAuthenticatedRef.current = Boolean(nextUser)
  }, [])

  const refreshSession = useCallback(async (): Promise<AuthUser | null> => {
    try {
      const me = await fetchAuthSession()
      const nextUser = toAuthUser(me)
      applyUser(nextUser)
      return nextUser
    } catch {
      applyUser(null)
      return null
    }
  }, [applyUser])

  useEffect(() => {
    let active = true
    ;(async () => {
      try {
        await ensureCsrfCookie()
      } catch {
        // Public pages still render even if backend is temporarily unreachable
      }
      if (!active) return
      await refreshSession()
    })()
    return () => {
      active = false
    }
  }, [refreshSession])

  useEffect(() => {
    return subscribeSessionExpired(() => {
      if (loggingOutRef.current) {
        return
      }
      if (wasAuthenticatedRef.current) {
        clearClientAuthState()
        applyUser(null)
        setSessionExpired(true)
      }
    })
  }, [applyUser])

  const login = useCallback(
    async (username: string, password: string): Promise<AuthUser> => {
      clearClientAuthState()
      const loginData = await loginWithCredentials(username, password)
      const me = await fetchAuthSession().catch(() => null)
      const nextUser: AuthUser =
        (me && toAuthUser(me)) ?? {
          username: loginData.username,
          is_superuser: Boolean(loginData.is_superuser),
          is_staff: false,
        }
      setSessionExpired(false)
      applyUser(nextUser)
      return nextUser
    },
    [applyUser],
  )

  const logout = useCallback(async () => {
    loggingOutRef.current = true
    try {
      await logoutSession()
    } finally {
      clearClientAuthState()
      setSessionExpired(false)
      applyUser(null)
      loggingOutRef.current = false
      // Pre-warm CSRF cookie so immediate re-login works seamlessly
      ensureCsrfCookie().catch(() => {})
    }
  }, [applyUser])

  const clearSessionExpired = useCallback(() => {
    setSessionExpired(false)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      isAuthenticated: status === 'authenticated' && user !== null,
      sessionExpired,
      clearSessionExpired,
      login,
      logout,
      refreshSession,
    }),
    [status, user, sessionExpired, clearSessionExpired, login, logout, refreshSession],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
