import { createContext, useContext } from 'react'

export type Role = 'facility_admin' | 'registration_staff' | 'clinician' | 'technical_admin'
export type Permission = 'clinician_approver' | 'alert_responder'

/** Second-factor methods a user can have (design contract v2, sections 5 and 8). */
export type MfaMethod = 'totp' | 'webauthn'

/** Two-step sign-in status from GET /auth/me (design contract v2, sections 5 and 8). */
export interface MfaStatus {
  /** The user has two-step sign-in: an authenticator app and/or a security key / passkey. */
  enabled: boolean
  /** Password accepted; the session still needs the 6-digit code (or a recovery code). */
  pending: boolean
  /** The Facility requires two-step sign-in for this user and it is not set up yet. */
  enrollment_required: boolean
  /** Which methods are set up. Absent (older API) = `['totp']` when enabled. */
  methods?: MfaMethod[]
}

export interface Me {
  id: string
  username: string
  full_name: string
  roles: Role[]
  permissions: Permission[]
  department_ids: string[]
  must_change_password: boolean
  clinic: {
    id: string
    name: string
    timezone: string
    supported_languages: string[]
    /** Facility offers voice input (patient answers, clinician dictation). */
    voice_enabled?: boolean
  }
  session: { alert_station: boolean; authenticated_at: string }
  /** Always sent by the v2 API; optional so older payloads and test stubs still type-check. */
  mfa?: MfaStatus
}

const NO_MFA: MfaStatus = { enabled: false, pending: false, enrollment_required: false }

/** MFA status of a user, defaulting to "off" when the API did not send it. */
export function mfaOf(me: Me | null | undefined): MfaStatus {
  return me?.mfa ?? NO_MFA
}

/** The user's second-factor methods; an older payload without `methods` means TOTP only. */
export function mfaMethodsOf(me: Me | null | undefined): MfaMethod[] {
  const mfa = mfaOf(me)
  if (Array.isArray(mfa.methods)) {
    return mfa.methods.filter(
      (method): method is MfaMethod => method === 'totp' || method === 'webauthn',
    )
  }
  return mfa.enabled ? ['totp'] : []
}

/** True when an API response is a user payload (auth endpoints return the current user). */
export function isMe(value: unknown): value is Me {
  return (
    !!value &&
    typeof value === 'object' &&
    'id' in value &&
    'roles' in value &&
    Array.isArray((value as { roles: unknown }).roles)
  )
}

/**
 * Fired when a request comes back 403 `mfa_enrollment_required`, so the app reloads the user
 * and sends them to set up two-step sign-in. Pages may dispatch it; the API client could too.
 */
export const MFA_ENROLLMENT_EVENT = 'medidesk:mfa-enrollment-required'

export type AuthState =
  | { status: 'loading' }
  | { status: 'signed_out' }
  | { status: 'signed_in'; me: Me }
  /** Password accepted, second step outstanding. `me` is NOT exposed as signed in. */
  | { status: 'mfa_pending'; me: Me }
  | { status: 'error'; message: string }

export interface AuthValue {
  state: AuthState
  /** The fully signed-in user; null while signed out or while the second step is pending. */
  me: Me | null
  /** Resolves with the user; check `mfa.pending` for the second step. */
  signIn: (username: string, password: string, alertStation?: boolean) => Promise<Me>
  signOut: () => Promise<void>
  setMe: (me: Me) => void
  reload: () => Promise<void>
  hasRole: (...roles: Role[]) => boolean
  hasPermission: (permission: Permission) => boolean
}

export const AuthContext = createContext<AuthValue | null>(null)

export function useAuth(): AuthValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>')
  return value
}

export const ROLE_LABELS: Record<Role, string> = {
  facility_admin: 'Facility Admin',
  registration_staff: 'Registration Staff',
  clinician: 'Clinician',
  technical_admin: 'Technical Admin',
}
