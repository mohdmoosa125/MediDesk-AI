/** Test helpers for the FE-D screens: fake signed-in user, router wrapper and a fetch mock. */
import { render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { vi } from 'vitest'
import { AuthContext } from '../../auth/auth'
import type { AuthValue, Me, Permission, Role } from '../../auth/auth'
import { LocationProbe } from './LocationProbe'

export function makeMe(roles: Role[], permissions: Permission[] = [], overrides: Partial<Me> = {}): Me {
  return {
    id: 'user-me',
    username: 'tester',
    full_name: 'Test User',
    roles,
    permissions,
    department_ids: [],
    must_change_password: false,
    clinic: {
      id: 'clinic-1',
      name: 'Demo District Hospital',
      timezone: 'Asia/Kolkata',
      supported_languages: ['en', 'hi'],
    },
    session: { alert_station: false, authenticated_at: '2026-11-18T04:00:00Z' },
    ...overrides,
  }
}

export function fakeAuth(me: Me): AuthValue {
  return {
    state: { status: 'signed_in', me },
    me,
    signIn: async () => me,
    signOut: async () => undefined,
    setMe: () => undefined,
    reload: async () => undefined,
    hasRole: (...roles: Role[]) => roles.some((role) => me.roles.includes(role)),
    hasPermission: (permission: Permission) => me.permissions.includes(permission),
  }
}

/** Render `ui` at `route`; when `path` is given the element is mounted on that route pattern. */
export function renderWithAuth(
  ui: ReactElement,
  { me, route = '/', path }: { me: Me; route?: string; path?: string },
) {
  return render(
    <AuthContext.Provider value={fakeAuth(me)}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path ?? '*'} element={ui} />
          {path && <Route path="*" element={<LocationProbe />} />}
        </Routes>
        {!path && <LocationProbe />}
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

export function currentLocation(): string {
  return screen.getByTestId('location').textContent ?? ''
}

export function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'req-test' },
  })
}

export function apiError(
  status: number,
  code: string,
  message: string,
  details?: unknown[],
  requestId = 'req-abc123',
): Response {
  return json(status, { error: { code, message, request_id: requestId, details } })
}

export interface MockCall {
  method: string
  path: string
  query: URLSearchParams
  body: unknown
}

type Handler = unknown | ((call: MockCall) => unknown)

/**
 * Mock `fetch` for API calls. Keys are "METHOD /path" (without /api/v1 and query string).
 * A handler may return a Response, or any value which is sent as 200 JSON.
 */
export function mockApi(handlers: Record<string, Handler>) {
  const calls: MockCall[] = []
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://localhost')
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const method = init?.method ?? 'GET'
    const body = init?.body ? (JSON.parse(String(init.body)) as unknown) : undefined
    const call = { method, path, query: url.searchParams, body }
    calls.push(call)
    const handler = handlers[`${method} ${path}`]
    if (handler === undefined) {
      return apiError(404, 'not_found', `Not mocked: ${method} ${path}`)
    }
    const result = typeof handler === 'function' ? await (handler as (c: MockCall) => unknown)(call) : handler
    if (result instanceof Response) return result
    return json(200, structuredClone(result))
  })
  const callsTo = (method: string, path: string) =>
    calls.filter((call) => call.method === method && call.path === path)
  return { spy, calls, callsTo }
}

export function page<T>(items: T[]) {
  return { items, total: items.length, page: 1, page_size: 25 }
}
