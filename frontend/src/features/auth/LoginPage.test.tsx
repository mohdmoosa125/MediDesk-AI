import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RequireAuth } from '../../components/RequireAuth'
import { UNAUTHORIZED_EVENT } from '../../lib/api'
import type { MfaMethod } from './auth'
import { AuthProvider } from './AuthContext'
import { LoginPage } from './LoginPage'
import { apiError, json, makeUser, mockFetch } from './testing/fakeAuth'
import {
  ASSERTION_JSON,
  installFakeWebAuthn,
  requestOptionsJSON,
  textOf,
  uninstallFakeWebAuthn,
} from './testing/fakeWebAuthn'

afterEach(() => uninstallFakeWebAuthn())

type Session = 'none' | 'pending' | 'full'

/**
 * Fake auth API: the user has two-step sign-in; code 123456 or recovery ABCD-EFGH works, and
 * (when `methods` lists webauthn) the fake key "cred-1" works.
 */
function fakeServer(initial: Session = 'none', methods?: MfaMethod[]) {
  const server = { session: initial, recoveryUsed: false, keyRejected: false }
  const user = (pending: boolean) => makeUser({ enabled: true, pending, methods })
  const fetch = mockFetch((method, path, body) => {
    if (method === 'GET' && path === '/auth/me') {
      if (server.session === 'none') return apiError(401, 'not_authenticated', 'Please sign in.')
      return json(200, user(server.session === 'pending'))
    }
    if (method === 'POST' && path === '/auth/login') {
      server.session = 'pending'
      return json(200, user(true))
    }
    if (method === 'POST' && path === '/auth/webauthn/authenticate/options') {
      if (server.session === 'none') return apiError(401, 'not_authenticated', 'Please sign in.')
      return json(200, requestOptionsJSON())
    }
    if (method === 'POST' && path === '/auth/webauthn/authenticate/verify') {
      if (server.session === 'none') return apiError(401, 'not_authenticated', 'Please sign in.')
      if (server.keyRejected) return apiError(400, 'webauthn_invalid', 'Key not accepted.')
      server.session = 'full'
      return json(200, user(false))
    }
    if (method === 'POST' && path === '/auth/logout') {
      server.session = 'none'
      return json(200, { status: 'signed_out' })
    }
    if (method === 'POST' && path === '/auth/mfa/verify') {
      if (server.session !== 'pending') return apiError(401, 'not_authenticated', 'Please sign in.')
      const { code } = body as { code: string }
      const recoveryOk = code === 'ABCD-EFGH' && !server.recoveryUsed
      if (code === '123456' || recoveryOk) {
        if (recoveryOk) server.recoveryUsed = true
        server.session = 'full'
        return json(200, makeUser({ enabled: true, pending: false }))
      }
      return apiError(401, 'mfa_invalid', 'Invalid code.')
    }
    if (method === 'GET' && path.startsWith('/alerts')) {
      return server.session === 'full'
        ? json(200, { open: 0, responders_online: 1 })
        : apiError(401, 'mfa_pending', 'Enter your code.')
    }
    return apiError(404, 'not_found', `No fake route for ${method} ${path}`)
  })
  return { server, ...fetch }
}

function renderApp(start = '/login') {
  return render(
    <MemoryRouter initialEntries={[start]}>
      <AuthProvider>
        <Routes>
          <Route path="login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <p>Dashboard home</p>
              </RequireAuth>
            }
          />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}

async function signInWithPassword(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/Username/), 'lead.demo')
  await user.type(screen.getByLabelText(/Password/), 'Demo-Password-2026')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  return screen.findByLabelText(/Enter the 6-digit code from your authenticator app/)
}

describe('LoginPage — two-step sign-in', () => {
  it('asks for the 6-digit code after the password, then signs in', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const { callsTo } = fakeServer()
    const user = userEvent.setup()
    renderApp()

    const code = await signInWithPassword(user)
    expect(screen.getByRole('heading', { name: 'Two-step sign-in' })).toBeInTheDocument()
    expect(code).toHaveAttribute('autocomplete', 'one-time-code')
    expect(code).toHaveAttribute('inputmode', 'numeric')
    expect(code).toHaveFocus()
    // Not signed in yet: the password form and staff pages stay closed.
    expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument()

    await user.type(code, '12 34-56')
    expect(code).toHaveValue('123456')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))

    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
    expect(callsTo('/auth/mfa/verify')[0].body).toEqual({ code: '123456' })
    expect(setItem).not.toHaveBeenCalled()
  })

  it('explains a wrong code in plain words and lets the user try again', async () => {
    fakeServer()
    const user = userEvent.setup()
    renderApp()
    const code = await signInWithPassword(user)

    await user.type(code, '000000')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))
    expect(await screen.findByText(/That code did not work/)).toBeInTheDocument()
    expect(code).toHaveValue('')

    await user.type(code, '123456')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
  })

  it('accepts a recovery code instead', async () => {
    const { callsTo } = fakeServer()
    const user = userEvent.setup()
    renderApp()
    await signInWithPassword(user)

    await user.click(screen.getByRole('button', { name: 'Use a recovery code instead' }))
    const recovery = screen.getByLabelText(/Enter one of your recovery codes/)
    expect(recovery).toHaveAttribute('autocomplete', 'off')
    await user.type(recovery, 'abcd-efgh')
    expect(recovery).toHaveValue('ABCD-EFGH')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))

    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
    expect(callsTo('/auth/mfa/verify')[0].body).toEqual({ code: 'ABCD-EFGH' })
  })

  it('a wrong recovery code says each code works once', async () => {
    const { server } = fakeServer()
    server.recoveryUsed = true
    const user = userEvent.setup()
    renderApp()
    await signInWithPassword(user)
    await user.click(screen.getByRole('button', { name: 'Use a recovery code instead' }))
    await user.type(screen.getByLabelText(/Enter one of your recovery codes/), 'ABCDEFGH')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))
    expect(await screen.findByText(/each recovery code works only once/)).toBeInTheDocument()
  })

  it('returns to the password form when the pending sign-in has expired', async () => {
    const { server } = fakeServer()
    const user = userEvent.setup()
    renderApp()
    const code = await signInWithPassword(user)
    server.session = 'none'
    await user.type(code, '123456')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))
    expect(await screen.findByText(/Your sign-in has expired/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('can cancel the second step and sign out', async () => {
    const { callsTo } = fakeServer()
    const user = userEvent.setup()
    renderApp()
    await signInWithPassword(user)
    await user.click(screen.getByRole('button', { name: 'Cancel and sign out' }))
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(callsTo('/auth/logout')).toHaveLength(1)
  })

  it('a pending session opening a staff page goes back to the code step', async () => {
    fakeServer('pending')
    renderApp('/')
    expect(
      await screen.findByLabelText(/Enter the 6-digit code from your authenticator app/),
    ).toBeInTheDocument()
    expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument()
  })

  it('a 401 mfa_pending during use re-checks the session instead of signing out', async () => {
    const { server } = fakeServer('full')
    renderApp('/')
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
    server.session = 'pending'
    act(() => {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    })
    expect(
      await screen.findByLabelText(/Enter the 6-digit code from your authenticator app/),
    ).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument())
  })
})

async function passwordStep(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/Username/), 'lead.demo')
  await user.type(screen.getByLabelText(/Password/), 'Demo-Password-2026')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  return screen.findByRole('button', { name: 'Use security key or passkey' })
}

describe('LoginPage — security key or passkey', () => {
  it('signs in with a key when it is the only method (primary button, no code field)', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const webauthn = installFakeWebAuthn()
    const { callsTo } = fakeServer('none', ['webauthn'])
    const user = userEvent.setup()
    renderApp()

    const keyButton = await passwordStep(user)
    expect(keyButton).toHaveFocus()
    expect(
      screen.queryByLabelText(/Enter the 6-digit code from your authenticator app/),
    ).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Use a recovery code instead' })).not.toBeInTheDocument()
    expect(screen.getByText(/Lost your key\? Ask your Facility Admin/)).toBeInTheDocument()

    await user.click(keyButton)
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()

    // Options decoded from base64url before calling the browser.
    const publicKey = webauthn.get.mock.calls[0][0].publicKey!
    expect(textOf(publicKey.challenge)).toBe('sign-in-challenge')
    expect(textOf(publicKey.allowCredentials![0].id)).toBe('cred-1')
    // The credential is posted in the standard toJSON shape.
    expect(callsTo('/auth/webauthn/authenticate/verify')[0].body).toEqual({
      credential: ASSERTION_JSON,
    })
    expect(callsTo('/auth/mfa/verify')).toHaveLength(0)
    expect(setItem).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('offers the key next to the 6-digit code; a cancelled prompt is explained', async () => {
    const webauthn = installFakeWebAuthn()
    const { callsTo } = fakeServer('none', ['totp', 'webauthn'])
    const user = userEvent.setup()
    renderApp()

    const keyButton = await passwordStep(user)
    const code = screen.getByLabelText(/Enter the 6-digit code from your authenticator app/)
    expect(code).toHaveFocus()
    expect(screen.getByRole('button', { name: 'Use a recovery code instead' })).toBeInTheDocument()

    webauthn.state.getError = 'NotAllowedError'
    await user.click(keyButton)
    expect(
      await screen.findByText('No key was used. Try again or use your 6-digit code.'),
    ).toBeInTheDocument()
    expect(callsTo('/auth/webauthn/authenticate/verify')).toHaveLength(0)
    expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument()

    // The code still works.
    await user.type(code, '123456')
    await user.click(screen.getByRole('button', { name: 'Verify and continue' }))
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
  })

  it('a key the server refuses is explained and can be retried', async () => {
    installFakeWebAuthn({ jsonHelpers: true })
    const { server } = fakeServer('none', ['webauthn'])
    server.keyRejected = true
    const user = userEvent.setup()
    renderApp()
    const keyButton = await passwordStep(user)
    await user.click(keyButton)
    expect(await screen.findByText(/That key was not accepted/)).toBeInTheDocument()

    server.keyRejected = false
    await user.click(screen.getByRole('button', { name: 'Use security key or passkey' }))
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
  })

  it('explains that HTTPS is needed on an insecure page', async () => {
    installFakeWebAuthn({ secure: false })
    fakeServer('none', ['webauthn'])
    const user = userEvent.setup()
    renderApp()
    const keyButton = await passwordStep(user)
    expect(keyButton).toBeDisabled()
    expect(screen.getByText(/only work on a secure \(HTTPS\) connection/)).toBeInTheDocument()
  })

  it('explains when the browser cannot use keys', async () => {
    installFakeWebAuthn({ supported: false })
    fakeServer('none', ['totp', 'webauthn'])
    const user = userEvent.setup()
    renderApp()
    const keyButton = await passwordStep(user)
    expect(keyButton).toBeDisabled()
    expect(screen.getByText(/This browser cannot use security keys/)).toBeInTheDocument()
    // The code remains available.
    expect(
      screen.getByLabelText(/Enter the 6-digit code from your authenticator app/),
    ).toBeInTheDocument()
  })
})
