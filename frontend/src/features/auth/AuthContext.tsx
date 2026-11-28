import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api, ApiError, UNAUTHORIZED_EVENT } from '../../lib/api'
import { AuthContext, MFA_ENROLLMENT_EVENT, mfaOf } from './auth'
import type { AuthState, AuthValue, Me, Permission, Role } from './auth'

/** A user payload becomes "signed in" only once the second sign-in step is done. */
function stateFor(me: Me): AuthState {
  return mfaOf(me).pending ? { status: 'mfa_pending', me } : { status: 'signed_in', me }
}

async function fetchMe(): Promise<AuthState> {
  try {
    const me = await api.get<Me>('/auth/me', { quietUnauthorized: true })
    return stateFor(me)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return { status: 'signed_out' }
    return { status: 'error', message: error instanceof Error ? error.message : 'Error' }
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  useEffect(() => {
    let active = true
    const refresh = () =>
      void fetchMe().then((next) => {
        if (active) setState(next)
      })
    refresh()
    // A 401 may mean "session gone" or "second step pending" (401 mfa_pending), and a 403
    // mfa_enrollment_required means set-up is now needed: ask the server which one it is.
    window.addEventListener(UNAUTHORIZED_EVENT, refresh)
    window.addEventListener(MFA_ENROLLMENT_EVENT, refresh)
    return () => {
      active = false
      window.removeEventListener(UNAUTHORIZED_EVENT, refresh)
      window.removeEventListener(MFA_ENROLLMENT_EVENT, refresh)
    }
  }, [])

  const reload = useCallback(async () => {
    setState(await fetchMe())
  }, [])

  const signIn = useCallback(async (username: string, password: string, alertStation = false) => {
    const me = await api.post<Me>(
      '/auth/login',
      { username, password, alert_station: alertStation },
      { quietUnauthorized: true },
    )
    setState(stateFor(me))
    return me
  }, [])

  const signOut = useCallback(async () => {
    try {
      await api.post('/auth/logout', {}, { quietUnauthorized: true })
    } finally {
      setState({ status: 'signed_out' })
    }
  }, [])

  const value = useMemo<AuthValue>(() => {
    const me = state.status === 'signed_in' ? state.me : null
    return {
      state,
      me,
      signIn,
      signOut,
      reload,
      setMe: (next: Me) => setState(stateFor(next)),
      hasRole: (...roles: Role[]) => !!me && roles.some((role) => me.roles.includes(role)),
      hasPermission: (permission: Permission) => !!me && me.permissions.includes(permission),
    }
  }, [state, signIn, signOut, reload])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
