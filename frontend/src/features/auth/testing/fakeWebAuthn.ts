/**
 * Test-only fake of the browser WebAuthn API: `window.PublicKeyCredential`, `isSecureContext`
 * and `navigator.credentials.create/get`. Synthetic bytes only — no real keys.
 */
import { vi } from 'vitest'

const encoder = new TextEncoder()

export function bytes(text: string): ArrayBuffer {
  const view = encoder.encode(text)
  return view.buffer.slice(view.byteOffset, view.byteOffset + view.byteLength) as ArrayBuffer
}

/** base64url of a UTF-8 string (what py_webauthn sends for ids and challenges). */
export function b64u(text: string): string {
  return btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

export function textOf(buffer: unknown): string {
  const view = ArrayBuffer.isView(buffer)
    ? new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength)
    : new Uint8Array(buffer as ArrayBuffer)
  return new TextDecoder().decode(view)
}

/** Creation options as py_webauthn `options_to_json` produces them. */
export function creationOptionsJSON(existingIds: string[] = []) {
  return {
    rp: { name: 'MediDesk AI', id: 'localhost' },
    user: { id: b64u('user-9'), name: 'lead.demo', displayName: 'Dr. Lead Demo' },
    challenge: b64u('register-challenge'),
    pubKeyCredParams: [
      { type: 'public-key', alg: -7 },
      { type: 'public-key', alg: -257 },
    ],
    timeout: 300000,
    excludeCredentials: existingIds.map((id) => ({ id: b64u(id), type: 'public-key' })),
    authenticatorSelection: { residentKey: 'preferred', userVerification: 'preferred' },
    attestation: 'none',
  }
}

export function requestOptionsJSON() {
  return {
    challenge: b64u('sign-in-challenge'),
    timeout: 300000,
    rpId: 'localhost',
    allowCredentials: [{ id: b64u('cred-1'), type: 'public-key', transports: ['usb'] }],
    userVerification: 'preferred',
  }
}

/** What the browser's credential.toJSON() would give for the fake credentials below. */
export const REGISTRATION_JSON = {
  id: b64u('new-cred'),
  rawId: b64u('new-cred'),
  type: 'public-key',
  response: {
    clientDataJSON: b64u('{"type":"webauthn.create"}'),
    attestationObject: b64u('attestation-object'),
    transports: ['usb', 'nfc'],
  },
  clientExtensionResults: {},
  authenticatorAttachment: 'cross-platform',
}

export const ASSERTION_JSON = {
  id: b64u('cred-1'),
  rawId: b64u('cred-1'),
  type: 'public-key',
  response: {
    clientDataJSON: b64u('{"type":"webauthn.get"}'),
    authenticatorData: b64u('authenticator-data'),
    signature: b64u('signature'),
    userHandle: b64u('user-9'),
  },
  clientExtensionResults: {},
  authenticatorAttachment: 'cross-platform',
}

function attestationCredential(withToJSON: boolean) {
  return {
    id: REGISTRATION_JSON.id,
    rawId: bytes('new-cred'),
    type: 'public-key',
    authenticatorAttachment: 'cross-platform',
    response: {
      clientDataJSON: bytes('{"type":"webauthn.create"}'),
      attestationObject: bytes('attestation-object'),
      getTransports: () => ['usb', 'nfc'],
    },
    getClientExtensionResults: () => ({}),
    ...(withToJSON ? { toJSON: () => structuredClone(REGISTRATION_JSON) } : {}),
  }
}

function assertionCredential(withToJSON: boolean) {
  return {
    id: ASSERTION_JSON.id,
    rawId: bytes('cred-1'),
    type: 'public-key',
    authenticatorAttachment: 'cross-platform',
    response: {
      clientDataJSON: bytes('{"type":"webauthn.get"}'),
      authenticatorData: bytes('authenticator-data'),
      signature: bytes('signature'),
      userHandle: bytes('user-9'),
    },
    getClientExtensionResults: () => ({}),
    ...(withToJSON ? { toJSON: () => structuredClone(ASSERTION_JSON) } : {}),
  }
}

export interface FakeWebAuthnOptions {
  /** window.isSecureContext (default true). */
  secure?: boolean
  /** PublicKeyCredential + navigator.credentials present (default true). */
  supported?: boolean
  /** Newer browsers: parse*FromJSON and credential.toJSON() (default false = manual path). */
  jsonHelpers?: boolean
}

export type FakeWebAuthn = ReturnType<typeof installFakeWebAuthn>

/** Install the fake; call `uninstall()` (or rely on `afterEach(uninstallAll)`). */
export function installFakeWebAuthn(options: FakeWebAuthnOptions = {}) {
  const { secure = true, supported = true, jsonHelpers = false } = options
  const state = {
    /** DOMException name to throw from the next create/get (e.g. 'NotAllowedError'). */
    createError: null as string | null,
    getError: null as string | null,
  }

  const create = vi.fn(async (_init: CredentialCreationOptions) => {
    if (state.createError) {
      const name = state.createError
      state.createError = null
      throw new DOMException('The operation either timed out or was not allowed.', name)
    }
    return attestationCredential(jsonHelpers) as unknown as Credential
  })
  const get = vi.fn(async (_init: CredentialRequestOptions) => {
    if (state.getError) {
      const name = state.getError
      state.getError = null
      throw new DOMException('The operation either timed out or was not allowed.', name)
    }
    return assertionCredential(jsonHelpers) as unknown as Credential
  })

  const parseCreation = vi.fn((json: ReturnType<typeof creationOptionsJSON>) => ({
    ...json,
    challenge: bytes('register-challenge'),
    user: { ...json.user, id: bytes('user-9') },
    excludeCredentials: [],
  }))
  const parseRequest = vi.fn((json: ReturnType<typeof requestOptionsJSON>) => ({
    ...json,
    challenge: bytes('sign-in-challenge'),
    allowCredentials: [],
  }))

  class FakePublicKeyCredential {}
  if (jsonHelpers) {
    Object.assign(FakePublicKeyCredential, {
      parseCreationOptionsFromJSON: parseCreation,
      parseRequestOptionsFromJSON: parseRequest,
    })
  }

  Object.defineProperty(window, 'isSecureContext', { configurable: true, value: secure })
  Object.defineProperty(window, 'PublicKeyCredential', {
    configurable: true,
    writable: true,
    value: supported ? FakePublicKeyCredential : undefined,
  })
  Object.defineProperty(window.navigator, 'credentials', {
    configurable: true,
    value: supported ? { create, get } : undefined,
  })

  return { state, create, get, parseCreation, parseRequest, uninstall: uninstallFakeWebAuthn }
}

/** Remove what installFakeWebAuthn added (jsdom has none of these by default). */
export function uninstallFakeWebAuthn() {
  const win = window as unknown as Record<string, unknown>
  delete win.isSecureContext
  delete win.PublicKeyCredential
  delete (window.navigator as unknown as Record<string, unknown>).credentials
}
