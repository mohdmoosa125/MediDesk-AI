/** Test-only fake signed-in clinician for AuthContext.Provider. */
import { vi } from 'vitest'
import type { AuthValue, Me } from '../../auth/auth'

export const clinicianMe: Me = {
  id: 'user-1',
  username: 'drmehta',
  full_name: 'Dr. Mehta',
  roles: ['clinician'],
  permissions: ['clinician_approver'],
  department_ids: [],
  must_change_password: false,
  clinic: {
    id: 'clinic-1',
    name: 'Demo District Hospital',
    timezone: 'Asia/Kolkata',
    supported_languages: ['en', 'hi'],
  },
  session: { alert_station: false, authenticated_at: '2026-11-18T03:00:00Z' },
  mfa: { enabled: false, pending: false, enrollment_required: false },
}

/** Fake auth for a clinician; `overrides` change the user (e.g. two-step sign-in on). */
export function clinicianAuth(overrides: Partial<Me> = {}): AuthValue {
  const me: Me = { ...clinicianMe, ...overrides }
  return {
    state: { status: 'signed_in', me },
    me,
    signIn: vi.fn(),
    signOut: vi.fn(),
    setMe: vi.fn(),
    reload: vi.fn(),
    hasRole: (...roles) => roles.some((role) => me.roles.includes(role)),
    hasPermission: (permission) => me.permissions.includes(permission),
  }
}

export const mfaClinicianAuth = () =>
  clinicianAuth({ mfa: { enabled: true, pending: false, enrollment_required: false } })

/** Approver whose only second step is a security key / passkey. */
export const keyClinicianAuth = () =>
  clinicianAuth({
    mfa: { enabled: true, pending: false, enrollment_required: false, methods: ['webauthn'] },
  })

/** Approver with both an authenticator app and a security key. */
export const bothMethodsClinicianAuth = () =>
  clinicianAuth({
    mfa: { enabled: true, pending: false, enrollment_required: false, methods: ['totp', 'webauthn'] },
  })
