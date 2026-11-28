import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext } from './auth'
import type { AuthValue, Me, MfaMethod } from './auth'
import { SecurityPage } from './SecurityPage'
import { apiError, fakeAuth, json, makeUser, mockFetch } from './testing/fakeAuth'
import {
  creationOptionsJSON,
  installFakeWebAuthn,
  REGISTRATION_JSON,
  textOf,
  uninstallFakeWebAuthn,
} from './testing/fakeWebAuthn'

afterEach(() => uninstallFakeWebAuthn())

const toString = vi.hoisted(() =>
  vi.fn(async (text: string) => `<svg xmlns="http://www.w3.org/2000/svg"><desc>${text.length}</desc></svg>`),
)
vi.mock('qrcode', () => ({ default: { toString } }))

// Synthetic secret (RFC 4648 example text), never a real account.
const SECRET = 'JBSWY3DPEHPK3PXP'
const URI = `otpauth://totp/MediDesk%20AI:lead.demo?secret=${SECRET}&issuer=MediDesk%20AI`
const CODES = [
  'AAAA-1111',
  'BBBB-2222',
  'CCCC-3333',
  'DDDD-4444',
  'EEEE-5555',
  'FFFF-6666',
  'GGGG-7777',
  'HHHH-8888',
]

type Key = { id: string; name: string; created_at: string; last_used_at: string | null }

function fakeServer(
  options: { requiredByFacility?: boolean; keys?: Key[]; totp?: boolean; staleStep?: boolean } = {},
) {
  const server = { enabled: options.totp ?? false, keys: [...(options.keys ?? [])] }
  const me = () => {
    const methods: MfaMethod[] = [
      ...(server.enabled ? (['totp'] as const) : []),
      ...(server.keys.length ? (['webauthn'] as const) : []),
    ]
    return makeUser({ enabled: methods.length > 0, methods })
  }
  const fetch = mockFetch((method, path, body) => {
    if (method === 'GET' && path === '/auth/me') {
      return json(200, me())
    }
    if (method === 'GET' && path === '/auth/webauthn/credentials') {
      return json(200, { items: server.keys })
    }
    if (method === 'POST' && path === '/auth/webauthn/register/options') {
      if (options.staleStep) {
        return apiError(403, 'mfa_step_up_required', 'For your safety, confirm it is you first.')
      }
      if ((body as { password: string }).password !== 'Demo-Password-2026') {
        return apiError(401, 'not_authenticated', 'Wrong password.')
      }
      return json(200, creationOptionsJSON(server.keys.map((key) => key.id)))
    }
    if (method === 'POST' && path === '/auth/webauthn/register/verify') {
      const { name } = body as { name: string }
      const key = { id: 'key-new', name, created_at: '2026-11-18T06:00:00Z', last_used_at: null }
      server.keys.push(key)
      return json(200, key)
    }
    const remove = path.match(/^\/auth\/webauthn\/credentials\/([^/]+)\/remove$/)
    if (method === 'POST' && remove) {
      if ((body as { password: string }).password !== 'Demo-Password-2026') {
        return apiError(401, 'not_authenticated', 'Wrong password.')
      }
      if (options.requiredByFacility && server.keys.length === 1 && !server.enabled) {
        return apiError(409, 'mfa_required_by_facility', 'Required by the Facility.')
      }
      server.keys = server.keys.filter((key) => key.id !== decodeURIComponent(remove[1]))
      return new Response(null, { status: 204 })
    }
    if (method === 'POST' && path === '/auth/mfa/setup') {
      if ((body as { password: string }).password !== 'Demo-Password-2026') {
        return apiError(401, 'not_authenticated', 'Wrong password.')
      }
      return json(200, { secret: SECRET, otpauth_uri: URI })
    }
    if (method === 'POST' && path === '/auth/mfa/enable') {
      if ((body as { code: string }).code !== '123456') {
        return apiError(400, 'mfa_invalid', 'Invalid code.')
      }
      server.enabled = true
      return json(200, { recovery_codes: CODES })
    }
    if (method === 'POST' && path === '/auth/mfa/disable') {
      if (options.requiredByFacility) {
        return apiError(409, 'mfa_required_by_facility', 'Required by the Facility.')
      }
      server.enabled = false
      return json(200, makeUser({ enabled: false }))
    }
    return apiError(404, 'not_found', `No fake route for ${method} ${path}`)
  })
  return { server, ...fetch }
}

function renderPage(me: Me): AuthValue {
  const auth = fakeAuth({ status: 'signed_in', me })
  render(
    <AuthContext.Provider value={auth}>
      <MemoryRouter initialEntries={['/account/security']}>
        <SecurityPage />
      </MemoryRouter>
    </AuthContext.Provider>,
  )
  return auth
}

describe('SecurityPage — set up two-step sign-in', () => {
  it('walks through password, local QR, code and saved recovery codes', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const { callsTo } = fakeServer()
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enrollment_required: true }))

    expect(screen.getByText('Set up two-step sign-in to continue')).toBeInTheDocument()
    expect(screen.getByText('Off')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Set up two-step sign-in' }))
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    // QR drawn locally from the otpauth URI; the key is shown in groups for manual entry.
    const qr = await screen.findByRole('img', { name: /QR code to add MediDesk AI/ })
    expect(qr.getAttribute('src')).toMatch(/^data:image\/svg\+xml/)
    expect(toString).toHaveBeenCalledWith(URI, expect.objectContaining({ type: 'svg' }))
    expect(screen.getByLabelText('Set-up key')).toHaveTextContent('JBSW Y3DP EHPK 3PXP')
    expect(callsTo('/auth/mfa/setup')[0].body).toEqual({ password: 'Demo-Password-2026' })

    const code = screen.getByLabelText(/enter the 6-digit code your app now shows/)
    expect(code).toHaveAttribute('autocomplete', 'one-time-code')
    await user.type(code, '123456')
    await user.click(screen.getByRole('button', { name: 'Turn on two-step sign-in' }))

    // Recovery codes once; the secret is gone from the screen.
    const list = await screen.findByRole('list', { name: 'Recovery codes' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(8)
    expect(within(list).getByText('AAAA-1111')).toBeInTheDocument()
    expect(screen.queryByText('JBSW Y3DP EHPK 3PXP')).not.toBeInTheDocument()
    expect(callsTo('/auth/mfa/enable')[0].body).toEqual({ code: '123456' })

    await user.click(screen.getByRole('button', { name: 'Copy' }))
    expect(await navigator.clipboard.readText()).toBe(CODES.join('\n'))

    const finish = screen.getByRole('button', { name: 'Finish' })
    expect(finish).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: 'I have saved these codes' }))
    expect(finish).toBeEnabled()
    await user.click(finish)

    expect(await screen.findByText(/Two-step sign-in is on\. You will be asked/)).toBeInTheDocument()
    expect(screen.queryByText('AAAA-1111')).not.toBeInTheDocument()
    expect(auth.setMe).toHaveBeenCalledWith(
      expect.objectContaining({ mfa: expect.objectContaining({ enabled: true }) }),
    )
    // Nothing secret went to browser storage.
    expect(setItem).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('explains a wrong password and a wrong code plainly', async () => {
    fakeServer()
    const user = userEvent.setup()
    renderPage(makeUser())
    await user.click(screen.getByRole('button', { name: 'Set up two-step sign-in' }))
    await user.type(screen.getByLabelText(/Your password/), 'nope')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('Wrong password.')).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await user.type(
      await screen.findByLabelText(/enter the 6-digit code your app now shows/),
      '999999',
    )
    await user.click(screen.getByRole('button', { name: 'Turn on two-step sign-in' }))
    expect(await screen.findByText(/That code did not work/)).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Recovery codes' })).not.toBeInTheDocument()
  })

  it('cancelling clears the secret from the screen', async () => {
    fakeServer()
    const user = userEvent.setup()
    renderPage(makeUser())
    await user.click(screen.getByRole('button', { name: 'Set up two-step sign-in' }))
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByLabelText('Set-up key')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByLabelText('Set-up key')).not.toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /QR code/ })).not.toBeInTheDocument()
  })
})

describe('SecurityPage — turn off', () => {
  it('shows the Facility requirement plainly (409)', async () => {
    fakeServer({ requiredByFacility: true })
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enabled: true }))
    expect(screen.getByText('On')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Turn off two-step sign-in…' }))
    const submit = screen.getByRole('button', { name: 'Turn off two-step sign-in' })
    expect(submit).toBeDisabled()
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.type(screen.getByLabelText(/6-digit code/), '123456')
    await user.click(submit)
    expect(
      await screen.findByText(/Your Facility requires two-step sign-in for your role/),
    ).toBeInTheDocument()
    expect(auth.setMe).not.toHaveBeenCalled()
  })

  it('turns off with password and code', async () => {
    const { callsTo } = fakeServer()
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enabled: true }))
    await user.click(screen.getByRole('button', { name: 'Turn off two-step sign-in…' }))
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.type(screen.getByLabelText(/6-digit code/), '123456')
    await user.click(screen.getByRole('button', { name: 'Turn off two-step sign-in' }))
    expect(await screen.findByText('Two-step sign-in is off.')).toBeInTheDocument()
    expect(callsTo('/auth/mfa/disable')[0].body).toEqual({
      password: 'Demo-Password-2026',
      code: '123456',
    })
    expect(auth.setMe).toHaveBeenCalledWith(
      expect.objectContaining({ mfa: expect.objectContaining({ enabled: false }) }),
    )
  })
})

const KEY_1: Key = {
  id: 'key-1',
  name: 'Security key 1',
  created_at: '2026-11-10T04:30:00Z',
  last_used_at: '2026-11-17T09:15:00Z',
}
const PHONE: Key = {
  id: 'key-2',
  name: 'My phone',
  created_at: '2026-11-12T05:00:00Z',
  last_used_at: null,
}

describe('SecurityPage — security keys and passkeys', () => {
  it('lists keys and shows which methods are on', async () => {
    installFakeWebAuthn()
    fakeServer({ keys: [KEY_1, PHONE], totp: true })
    renderPage(makeUser({ enabled: true, methods: ['totp', 'webauthn'] }))

    const list = await screen.findByRole('list', { name: 'Your security keys' })
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(within(items[0]).getByText('Security key 1')).toBeInTheDocument()
    expect(within(items[0]).getByText(/Added .*Last used/)).toBeInTheDocument()
    expect(within(items[1]).getByText(/Not used yet/)).toBeInTheDocument()
    expect(screen.getByText('2 keys')).toBeInTheDocument()
    expect(screen.getByTestId('mfa-status-line')).toHaveTextContent(
      'Two-step sign-in is on with an authenticator app (6-digit code) and a security key or passkey.',
    )
    // The authenticator-app section is kept; turning it off keeps the keys.
    expect(screen.getByRole('button', { name: 'Turn off the authenticator app…' })).toBeInTheDocument()
  })

  it('adds a key: password and name, browser prompt, then saved', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const webauthn = installFakeWebAuthn()
    const { callsTo } = fakeServer({ keys: [KEY_1] })
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    expect(screen.getByTestId('mfa-status-line')).toHaveTextContent(
      'Two-step sign-in is on with a security key or passkey.',
    )

    await user.click(screen.getByRole('button', { name: 'Add a security key or passkey' }))
    const password = screen.getByLabelText(/Your password/)
    expect(password).toHaveFocus()
    const name = screen.getByLabelText(/Name for this key/)
    expect(name).toHaveValue('Security key 2')
    await user.type(password, 'Demo-Password-2026')
    await user.clear(name)
    await user.type(name, 'Blue USB key')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    expect(await screen.findByText(/“Blue USB key” was added/)).toBeInTheDocument()
    expect(callsTo('/auth/webauthn/register/options')[0].body).toEqual({
      password: 'Demo-Password-2026',
    })
    // Options decoded from base64url; the existing key is excluded.
    const publicKey = webauthn.create.mock.calls[0][0].publicKey!
    expect(textOf(publicKey.challenge)).toBe('register-challenge')
    expect(textOf(publicKey.user.id)).toBe('user-9')
    expect(textOf(publicKey.excludeCredentials![0].id)).toBe('key-1')
    expect(callsTo('/auth/webauthn/register/verify')[0].body).toEqual({
      credential: REGISTRATION_JSON,
      name: 'Blue USB key',
    })
    // List and user refreshed.
    const list = await screen.findByRole('list', { name: 'Your security keys' })
    expect(await within(list).findByText('Blue USB key')).toBeInTheDocument()
    expect(auth.setMe).toHaveBeenCalledWith(
      expect.objectContaining({ mfa: expect.objectContaining({ methods: ['webauthn'] }) }),
    )
    expect(screen.queryByLabelText(/Your password/)).not.toBeInTheDocument()
    expect(setItem).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('first key for a user who must set up two-step sign-in', async () => {
    installFakeWebAuthn({ jsonHelpers: true })
    const { callsTo } = fakeServer({ keys: [] })
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enrollment_required: true, methods: [] }))
    expect(await screen.findByText('None added')).toBeInTheDocument()
    expect(screen.getByTestId('mfa-status-line')).toHaveTextContent('Two-step sign-in is off.')
    await user.click(screen.getByRole('button', { name: 'Add a security key or passkey' }))
    expect(screen.getByLabelText(/Name for this key/)).toHaveValue('Security key 1')
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText(/“Security key 1” was added/)).toBeInTheDocument()
    expect(callsTo('/auth/webauthn/register/verify')[0].body).toEqual({
      credential: REGISTRATION_JSON,
      name: 'Security key 1',
    })
    expect(auth.setMe).toHaveBeenCalledWith(
      expect.objectContaining({ mfa: expect.objectContaining({ enabled: true }) }),
    )
  })

  it('explains a wrong password and a cancelled browser prompt', async () => {
    const webauthn = installFakeWebAuthn()
    const { callsTo } = fakeServer({ keys: [] })
    const user = userEvent.setup()
    renderPage(makeUser())
    await screen.findByText('None added')
    await user.click(screen.getByRole('button', { name: 'Add a security key or passkey' }))
    await user.type(screen.getByLabelText(/Your password/), 'nope')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('Wrong password.')).toBeInTheDocument()
    expect(webauthn.create).not.toHaveBeenCalled()

    webauthn.state.createError = 'NotAllowedError'
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(
      await screen.findByText('No key was added. Try again when your key or phone is ready.'),
    ).toBeInTheDocument()
    expect(callsTo('/auth/webauthn/register/verify')).toHaveLength(0)
    // The password was cleared; the form stays open to try again.
    expect(screen.getByLabelText(/Your password/)).toHaveValue('')
  })

  it('explains that adding another method needs a fresh second step', async () => {
    installFakeWebAuthn()
    fakeServer({ keys: [KEY_1], staleStep: true })
    const user = userEvent.setup()
    renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    await user.click(screen.getByRole('button', { name: 'Add a security key or passkey' }))
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('For your safety, confirm it is you first.')).toBeInTheDocument()
    expect(screen.queryByText('Wrong password.')).not.toBeInTheDocument()
  })

  it('a key that is already added is explained', async () => {
    const webauthn = installFakeWebAuthn()
    fakeServer({ keys: [KEY_1] })
    const user = userEvent.setup()
    renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    await user.click(screen.getByRole('button', { name: 'Add a security key or passkey' }))
    webauthn.state.createError = 'InvalidStateError'
    await user.type(screen.getByLabelText(/Your password/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText(/already added to your account/)).toBeInTheDocument()
  })

  it('cannot add a key on an insecure page, but keys can still be removed', async () => {
    installFakeWebAuthn({ secure: false })
    fakeServer({ keys: [KEY_1] })
    renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    expect(screen.getByRole('button', { name: 'Add a security key or passkey' })).toBeDisabled()
    expect(screen.getByText(/only work on a secure \(HTTPS\) connection/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Remove Security key 1/ })).toBeEnabled()
  })

  it('cannot add a key in a browser without WebAuthn', async () => {
    installFakeWebAuthn({ supported: false })
    fakeServer({ keys: [] })
    renderPage(makeUser())
    await screen.findByText('None added')
    expect(screen.getByRole('button', { name: 'Add a security key or passkey' })).toBeDisabled()
    expect(screen.getByText(/This browser cannot use security keys/)).toBeInTheDocument()
  })

  it('removes a key with the password', async () => {
    installFakeWebAuthn()
    const { callsTo } = fakeServer({ keys: [KEY_1, PHONE] })
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    await user.click(screen.getByRole('button', { name: /Remove My phone/ }))
    const password = screen.getByLabelText(/Your password, to remove “My phone”/)
    expect(password).toHaveFocus()
    const submit = screen.getByRole('button', { name: 'Remove key' })
    expect(submit).toBeDisabled()
    await user.type(password, 'Demo-Password-2026')
    await user.click(submit)
    expect(await screen.findByText(/“My phone” was removed/)).toBeInTheDocument()
    expect(callsTo('/auth/webauthn/credentials/key-2/remove')[0].body).toEqual({
      password: 'Demo-Password-2026',
    })
    await waitFor(() => expect(screen.getByText('1 key')).toBeInTheDocument())
    expect(screen.queryByRole('button', { name: /Remove My phone/ })).not.toBeInTheDocument()
    expect(auth.setMe).toHaveBeenCalled()
  })

  it('shows the Facility requirement plainly when removing the last key (409)', async () => {
    installFakeWebAuthn()
    fakeServer({ keys: [KEY_1], requiredByFacility: true })
    const user = userEvent.setup()
    const auth = renderPage(makeUser({ enabled: true, methods: ['webauthn'] }))
    await screen.findByRole('list', { name: 'Your security keys' })
    await user.click(screen.getByRole('button', { name: /Remove Security key 1/ }))
    await user.type(screen.getByLabelText(/Your password, to remove/), 'Demo-Password-2026')
    await user.click(screen.getByRole('button', { name: 'Remove key' }))
    expect(
      await screen.findByText(
        /Your Facility requires two-step sign-in for your role\. Add another key/,
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('Security key 1')).toBeInTheDocument()
    expect(auth.setMe).not.toHaveBeenCalled()
  })
})
