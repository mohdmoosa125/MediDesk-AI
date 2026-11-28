/** Test-only helpers for the two-step sign-in screens. Synthetic users only. */
import { vi } from 'vitest'
import type { AuthState, AuthValue, Me, MfaStatus } from '../auth'

export function makeUser(mfa: Partial<MfaStatus> = {}, overrides: Partial<Me> = {}): Me {
  return {
    id: 'user-9',
    username: 'lead.demo',
    full_name: 'Dr. Lead Demo',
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
    mfa: { enabled: false, pending: false, enrollment_required: false, ...mfa },
    ...overrides,
  }
}

/** Fake AuthContext value for a given state (no network). */
export function fakeAuth(state: AuthState): AuthValue {
  const me = state.status === 'signed_in' ? state.me : null
  return {
    state,
    me,
    signIn: vi.fn(),
    signOut: vi.fn(async () => undefined),
    setMe: vi.fn(),
    reload: vi.fn(async () => undefined),
    hasRole: (...roles) => !!me && roles.some((role) => me.roles.includes(role)),
    hasPermission: (permission) => !!me && me.permissions.includes(permission),
  }
}

export function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export function apiError(status: number, code: string, message: string) {
  return json(status, { error: { code, message, request_id: 'req-test' } })
}

export type Call = { method: string; path: string; body: unknown }

/** Route fetch calls to `handler`; records every call. */
export function mockFetch(
  handler: (method: string, path: string, body: unknown) => Response | Promise<Response>,
) {
  const calls: Call[] = []
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://test.local')
    const path = url.pathname.replace(/^\/api\/v1/, '') + url.search
    const method = (init?.method ?? 'GET').toUpperCase()
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push({ method, path, body })
    return handler(method, path, body)
  })
  return {
    spy,
    calls,
    callsTo: (path: string, method = 'POST') =>
      calls.filter((call) => call.path === path && call.method === method),
  }
}
