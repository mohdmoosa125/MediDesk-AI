import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { mfaOf, useAuth } from '../features/auth/auth'
import type { Role } from '../features/auth/auth'
import { ErrorBanner, LoadingState } from './ui'

const SECURITY_PATH = '/account/security'

/** UX guard only: the API enforces every permission on its own. */
export function RequireAuth({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { state, me, hasRole, reload } = useAuth()
  const location = useLocation()

  if (state.status === 'loading') return <LoadingState label="Checking your sign-in…" />
  if (state.status === 'error') {
    return <ErrorBanner message={state.message} onRetry={() => void reload()} />
  }
  // Password accepted but the 6-digit code is still outstanding: back to the code step.
  if (state.status === 'mfa_pending') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (me.must_change_password && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />
  }
  // The Facility requires two-step sign-in for this user: only the set-up page is open.
  if (
    !me.must_change_password &&
    mfaOf(me).enrollment_required &&
    location.pathname !== SECURITY_PATH
  ) {
    return <Navigate to={SECURITY_PATH} replace state={{ mfaEnrollment: true }} />
  }
  if (me.session.alert_station && location.pathname !== '/alerts') {
    return <Navigate to="/alerts" replace />
  }
  if (roles && !hasRole(...roles)) {
    return (
      <div className="py-12 text-center" role="alert">
        <h1 className="text-xl font-semibold">You do not have access to this page</h1>
        <p className="mt-2 text-sm text-ink-muted">
          Ask your Facility Admin if you need this permission.
        </p>
      </div>
    )
  }
  return <>{children}</>
}
