/**
 * Security keys and passkeys (WebAuthn) as a second sign-in step (design contract v2, section 8).
 *
 * The server sends options as py_webauthn `options_to_json` output (base64url strings for the
 * challenge, user id and credential ids); we post the credential in the standard
 * `PublicKeyCredential.toJSON()` shape. Challenges and credentials live only in memory for the
 * moment of the call — never in browser storage, URLs or logs.
 */
import { api, ApiError, errorMessage } from '../../lib/api'
import { isMe } from './auth'
import type { Me } from './auth'
import { currentUser, MFA_COPY } from './mfa'

// ---------------------------------------------------------------------------------------------
// Support detection

export type WebAuthnSupport = 'supported' | 'insecure' | 'unsupported'

/** WebAuthn needs a secure context (HTTPS, or localhost in development) and browser support. */
export function webauthnSupport(): WebAuthnSupport {
  if (typeof window === 'undefined') return 'unsupported'
  if (window.isSecureContext === false) return 'insecure'
  const credentials = typeof navigator !== 'undefined' ? navigator.credentials : undefined
  if (
    typeof window.PublicKeyCredential !== 'function' ||
    !credentials ||
    typeof credentials.create !== 'function' ||
    typeof credentials.get !== 'function'
  ) {
    return 'unsupported'
  }
  return 'supported'
}

export const WEBAUTHN_COPY = {
  insecure:
    'Security keys only work on a secure (HTTPS) connection. Open MediDesk using the hospital’s https:// address, or ask your technical admin.',
  unsupported:
    'This browser cannot use security keys or passkeys. Use an up-to-date Chrome, Edge, Firefox or Safari.',
  cancelledWithCode: 'No key was used. Try again or use your 6-digit code.',
  cancelledNoCode:
    'No key was used. Try again. If you have lost your key, ask your Facility Admin to reset two-step sign-in.',
  cancelledRegister: 'No key was added. Try again when your key or phone is ready.',
  alreadyRegistered:
    'This security key or passkey is already added to your account. Use a different one.',
  security:
    'The browser refused to use the key for this address. Open MediDesk using the hospital’s proper https:// address, or ask your technical admin.',
  failed: 'The security key did not respond. Try again.',
  keyRejected:
    'That key was not accepted. Use a key that is added to your account, and try again.',
  timedOut: 'This took too long. Please try again.',
  noKeys: 'No security key is added to your account. Use your 6-digit code instead.',
  tooManyKeys: 'You already have 5 security keys. Remove one before adding another.',
  requiredByFacility:
    'Your Facility requires two-step sign-in for your role. Add another key or set up an authenticator app before removing this one.',
  wrongPassword: 'Wrong password.',
  notSaved: 'The key could not be added. Please start again.',
} as const

export type WebAuthnErrorKind =
  | 'cancelled'
  | 'insecure'
  | 'unsupported'
  | 'already_registered'
  | 'security'
  | 'failed'

/** A browser-side failure (the person cancelled, the key timed out, no support, …). */
export class WebAuthnError extends Error {
  readonly kind: WebAuthnErrorKind
  constructor(kind: WebAuthnErrorKind) {
    super(kind)
    this.name = 'WebAuthnError'
    this.kind = kind
  }
}

function assertSupported() {
  const support = webauthnSupport()
  if (support !== 'supported') throw new WebAuthnError(support)
}

/** Map a DOMException from navigator.credentials to a plain-language kind. */
function browserError(error: unknown, registering: boolean): WebAuthnError {
  if (error instanceof WebAuthnError) return error
  const name = error && typeof error === 'object' && 'name' in error ? String(error.name) : ''
  switch (name) {
    // Cancelled, timed out, or no matching key: browsers deliberately do not say which.
    case 'NotAllowedError':
    case 'AbortError':
      return new WebAuthnError('cancelled')
    case 'InvalidStateError':
      return new WebAuthnError(registering ? 'already_registered' : 'failed')
    case 'SecurityError':
      return new WebAuthnError(window.isSecureContext === false ? 'insecure' : 'security')
    case 'NotSupportedError':
      return new WebAuthnError('unsupported')
    default:
      return new WebAuthnError('failed')
  }
}

// ---------------------------------------------------------------------------------------------
// base64url helpers

export function base64urlToBuffer(value: string): ArrayBuffer {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/')
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
  const binary = atob(padded)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
  return bytes.buffer
}

/** True for an ArrayBuffer (also one from another realm, e.g. a browser extension or jsdom). */
function isBinary(value: unknown): value is ArrayBuffer | ArrayBufferView {
  return (
    ArrayBuffer.isView(value) ||
    value instanceof ArrayBuffer ||
    Object.prototype.toString.call(value) === '[object ArrayBuffer]'
  )
}

export function bufferToBase64url(value: ArrayBuffer | ArrayBufferView): string {
  const bytes = ArrayBuffer.isView(value)
    ? new Uint8Array(value.buffer, value.byteOffset, value.byteLength)
    : new Uint8Array(value)
  let binary = ''
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i])
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

// ---------------------------------------------------------------------------------------------
// Options (server JSON → browser objects)

interface DescriptorJSON {
  id: string
  type: string
  transports?: string[]
}

export interface CreationOptionsJSON {
  rp: { id?: string; name: string }
  user: { id: string; name: string; displayName: string }
  challenge: string
  pubKeyCredParams: { type: string; alg: number }[]
  timeout?: number
  excludeCredentials?: DescriptorJSON[]
  authenticatorSelection?: Record<string, unknown>
  attestation?: string
  hints?: string[]
  extensions?: Record<string, unknown>
}

export interface RequestOptionsJSON {
  challenge: string
  timeout?: number
  rpId?: string
  allowCredentials?: DescriptorJSON[]
  userVerification?: string
  hints?: string[]
  extensions?: Record<string, unknown>
}

/** Accept the bare options object, `{publicKey: {...}}`, or a JSON string of either. */
function unwrapOptions<T>(raw: unknown): T {
  let value = raw
  if (typeof value === 'string') value = JSON.parse(value) as unknown
  if (value && typeof value === 'object' && 'publicKey' in value) {
    value = (value as { publicKey: unknown }).publicKey
  }
  if (!value || typeof value !== 'object' || !('challenge' in value)) {
    throw new WebAuthnError('failed')
  }
  return value as T
}

function descriptors(list: DescriptorJSON[] | undefined): PublicKeyCredentialDescriptor[] | undefined {
  return list?.map((item) => ({
    id: base64urlToBuffer(item.id),
    type: item.type as PublicKeyCredentialType,
    ...(item.transports ? { transports: item.transports as AuthenticatorTransport[] } : {}),
  }))
}

type PkcStatic = {
  parseCreationOptionsFromJSON?: (options: unknown) => PublicKeyCredentialCreationOptions
  parseRequestOptionsFromJSON?: (options: unknown) => PublicKeyCredentialRequestOptions
}

function pkcStatic(): PkcStatic {
  return window.PublicKeyCredential as unknown as PkcStatic
}

export function decodeCreationOptions(json: CreationOptionsJSON): PublicKeyCredentialCreationOptions {
  const parse = pkcStatic().parseCreationOptionsFromJSON
  if (typeof parse === 'function') {
    try {
      return parse.call(window.PublicKeyCredential, json)
    } catch {
      // Fall through to the manual decoder (e.g. a field this browser does not know yet).
    }
  }
  const { excludeCredentials, ...rest } = json
  return {
    ...(rest as unknown as PublicKeyCredentialCreationOptions),
    challenge: base64urlToBuffer(json.challenge),
    user: { ...json.user, id: base64urlToBuffer(json.user.id) },
    ...(excludeCredentials ? { excludeCredentials: descriptors(excludeCredentials) } : {}),
  }
}

export function decodeRequestOptions(json: RequestOptionsJSON): PublicKeyCredentialRequestOptions {
  const parse = pkcStatic().parseRequestOptionsFromJSON
  if (typeof parse === 'function') {
    try {
      return parse.call(window.PublicKeyCredential, json)
    } catch {
      // Fall through to the manual decoder.
    }
  }
  const { allowCredentials, ...rest } = json
  return {
    ...(rest as unknown as PublicKeyCredentialRequestOptions),
    challenge: base64urlToBuffer(json.challenge),
    ...(allowCredentials ? { allowCredentials: descriptors(allowCredentials) } : {}),
  }
}

// ---------------------------------------------------------------------------------------------
// Credential (browser object → server JSON)

export interface CredentialJSON {
  id: string
  rawId: string
  type: string
  response: Record<string, unknown>
  clientExtensionResults: Record<string, unknown>
  authenticatorAttachment: string | null
}

type CredentialLike = {
  id: string
  rawId: ArrayBuffer
  type: string
  authenticatorAttachment?: string | null
  response: Record<string, unknown> & { clientDataJSON: ArrayBuffer }
  getClientExtensionResults?: () => Record<string, unknown>
  toJSON?: () => unknown
}

function isCredentialJSON(value: unknown): value is CredentialJSON {
  return (
    !!value &&
    typeof value === 'object' &&
    typeof (value as CredentialJSON).id === 'string' &&
    typeof (value as CredentialJSON).rawId === 'string' &&
    !!(value as CredentialJSON).response &&
    typeof (value as CredentialJSON).response.clientDataJSON === 'string'
  )
}

export function encodeCredential(credential: Credential): CredentialJSON {
  const cred = credential as unknown as CredentialLike
  if (typeof cred.toJSON === 'function') {
    try {
      const json = cred.toJSON()
      if (isCredentialJSON(json)) return json
    } catch {
      // Some extensions replace toJSON badly; use the manual encoder.
    }
  }
  const response = cred.response
  const out: Record<string, unknown> = { clientDataJSON: bufferToBase64url(response.clientDataJSON) }
  if (isBinary(response.attestationObject)) {
    out.attestationObject = bufferToBase64url(response.attestationObject)
    const getTransports = response.getTransports
    if (typeof getTransports === 'function') {
      out.transports = (getTransports as () => string[]).call(response)
    }
  } else {
    if (isBinary(response.authenticatorData)) {
      out.authenticatorData = bufferToBase64url(response.authenticatorData)
    }
    if (isBinary(response.signature)) {
      out.signature = bufferToBase64url(response.signature)
    }
    out.userHandle =
      isBinary(response.userHandle) ? bufferToBase64url(response.userHandle) : null
  }
  return {
    id: cred.id,
    rawId: bufferToBase64url(cred.rawId),
    type: cred.type,
    response: out,
    clientExtensionResults: cred.getClientExtensionResults?.() ?? {},
    authenticatorAttachment: cred.authenticatorAttachment ?? null,
  }
}

// ---------------------------------------------------------------------------------------------
// API

export interface SecurityKey {
  id: string
  name: string
  created_at: string
  last_used_at: string | null
}

const QUIET = { quietUnauthorized: true } as const

export const webauthnApi = {
  registerOptions: (password: string) =>
    api.post<unknown>('/auth/webauthn/register/options', { password }, QUIET),
  registerVerify: (credential: CredentialJSON, name: string) =>
    api.post<SecurityKey>('/auth/webauthn/register/verify', { credential, name }, QUIET),
  list: () => api.get<{ items: SecurityKey[] }>('/auth/webauthn/credentials'),
  remove: (id: string, password: string) =>
    api.post<void>(`/auth/webauthn/credentials/${encodeURIComponent(id)}/remove`, { password }, QUIET),
  authenticateOptions: () => api.post<unknown>('/auth/webauthn/authenticate/options', {}, QUIET),
  authenticateVerify: (credential: CredentialJSON) =>
    api.post<unknown>('/auth/webauthn/authenticate/verify', { credential }, QUIET),
}

/** Password → server options → browser prompt. Returns the new credential (not yet saved). */
export async function createKeyCredential(password: string): Promise<CredentialJSON> {
  assertSupported()
  const options = decodeCreationOptions(
    unwrapOptions<CreationOptionsJSON>(await webauthnApi.registerOptions(password)),
  )
  let credential: Credential | null
  try {
    credential = await navigator.credentials.create({ publicKey: options })
  } catch (error) {
    throw browserError(error, true)
  }
  if (!credential) throw new WebAuthnError('cancelled')
  return encodeCredential(credential)
}

/** Add a security key or passkey: password, browser prompt, then save it under `name`. */
export async function registerKey(password: string, name: string): Promise<SecurityKey> {
  const credential = await createKeyCredential(password)
  return webauthnApi.registerVerify(credential, name.trim())
}

/** Ask the server for a challenge and let the person use one of their keys. */
async function verifyWithKey(): Promise<Me | null> {
  assertSupported()
  const options = decodeRequestOptions(
    unwrapOptions<RequestOptionsJSON>(await webauthnApi.authenticateOptions()),
  )
  let credential: Credential | null
  try {
    credential = await navigator.credentials.get({ publicKey: options })
  } catch (error) {
    throw browserError(error, false)
  }
  if (!credential) throw new WebAuthnError('cancelled')
  const response = await webauthnApi.authenticateVerify(encodeCredential(credential))
  return isMe(response) ? response : currentUser()
}

/** Second sign-in step with a key. Resolves with the signed-in user (null = session gone). */
export const signInWithKey = verifyWithKey

/** Fresh two-step check before approving a report (also refreshes the recent sign-in). */
export const stepUpWithKey = verifyWithKey

/** Default name for the next key: "Security key 1", "Security key 2", … not already in use. */
export function nextKeyName(existing: { name: string }[]): string {
  const names = new Set(existing.map((key) => key.name.trim().toLowerCase()))
  for (let n = existing.length + 1; ; n += 1) {
    const name = `Security key ${n}`
    if (!names.has(name.toLowerCase())) return name
  }
}

/**
 * Where the error happened: `register` = password + browser prompt, `register_save` = saving the
 * new key, `remove` = password to remove a key.
 */
export type KeyContext = 'sign_in' | 'step_up' | 'register' | 'register_save' | 'remove'

/**
 * Plain-language message for anything thrown while using a key. `hasCode` = the person also has
 * an authenticator app, so we can point them to their 6-digit code.
 */
export function keyErrorMessage(error: unknown, context: KeyContext, hasCode = false): string {
  if (error instanceof WebAuthnError) {
    switch (error.kind) {
      case 'cancelled':
        if (context === 'register' || context === 'register_save') {
          return WEBAUTHN_COPY.cancelledRegister
        }
        return hasCode ? WEBAUTHN_COPY.cancelledWithCode : WEBAUTHN_COPY.cancelledNoCode
      case 'insecure':
        return WEBAUTHN_COPY.insecure
      case 'unsupported':
        return WEBAUTHN_COPY.unsupported
      case 'already_registered':
        return WEBAUTHN_COPY.alreadyRegistered
      case 'security':
        return WEBAUTHN_COPY.security
      default:
        return WEBAUTHN_COPY.failed
    }
  }
  if (error instanceof ApiError) {
    if (error.status === 429) return error.message || MFA_COPY.tooMany
    if (error.status === 409 && error.code === 'too_many_keys') return WEBAUTHN_COPY.tooManyKeys
    if (error.status === 409 && error.code === 'mfa_required_by_facility') {
      return WEBAUTHN_COPY.requiredByFacility
    }
    if (error.status === 404 && error.code === 'no_keys') return WEBAUTHN_COPY.noKeys
    if (/expired|challenge/i.test(error.code)) return WEBAUTHN_COPY.timedOut
    // Adding a method needs a fresh second step: the server explains what to do.
    if (error.status === 403 && error.code === 'mfa_step_up_required') return error.message
    if ([400, 401, 403, 422].includes(error.status)) {
      if (context === 'register' || context === 'remove') return WEBAUTHN_COPY.wrongPassword
      if (context === 'register_save') return WEBAUTHN_COPY.notSaved
      return WEBAUTHN_COPY.keyRejected
    }
  }
  return errorMessage(error)
}
