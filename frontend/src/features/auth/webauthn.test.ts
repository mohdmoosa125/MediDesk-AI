import { afterEach, describe, expect, it } from 'vitest'
import { ApiError } from '../../lib/api'
import {
  ASSERTION_JSON,
  b64u,
  bytes,
  creationOptionsJSON,
  installFakeWebAuthn,
  REGISTRATION_JSON,
  requestOptionsJSON,
  textOf,
  uninstallFakeWebAuthn,
} from './testing/fakeWebAuthn'
import {
  base64urlToBuffer,
  bufferToBase64url,
  decodeCreationOptions,
  decodeRequestOptions,
  encodeCredential,
  keyErrorMessage,
  nextKeyName,
  WEBAUTHN_COPY,
  WebAuthnError,
  webauthnSupport,
} from './webauthn'

afterEach(() => uninstallFakeWebAuthn())

describe('webauthn helpers', () => {
  it('round-trips base64url without padding and with - and _', () => {
    const raw = new Uint8Array([0xfb, 0xff, 0xfe, 0x00, 0x01])
    const encoded = bufferToBase64url(raw)
    expect(encoded).toBe('-__-AAE')
    expect(new Uint8Array(base64urlToBuffer(encoded))).toEqual(raw)
    expect(textOf(base64urlToBuffer(b64u('register-challenge')))).toBe('register-challenge')
  })

  it('detects support, an insecure page, and a browser without WebAuthn', () => {
    installFakeWebAuthn()
    expect(webauthnSupport()).toBe('supported')
    installFakeWebAuthn({ secure: false })
    expect(webauthnSupport()).toBe('insecure')
    installFakeWebAuthn({ supported: false })
    expect(webauthnSupport()).toBe('unsupported')
  })

  it('decodes py_webauthn options by hand when the browser has no JSON helpers', () => {
    installFakeWebAuthn()
    const creation = decodeCreationOptions(creationOptionsJSON(['cred-1']))
    expect(textOf(creation.challenge)).toBe('register-challenge')
    expect(textOf(creation.user.id)).toBe('user-9')
    expect(creation.user.name).toBe('lead.demo')
    expect(textOf(creation.excludeCredentials![0].id)).toBe('cred-1')
    expect(creation.pubKeyCredParams).toHaveLength(2)

    const request = decodeRequestOptions(requestOptionsJSON())
    expect(textOf(request.challenge)).toBe('sign-in-challenge')
    expect(textOf(request.allowCredentials![0].id)).toBe('cred-1')
    expect(request.allowCredentials![0].transports).toEqual(['usb'])
    expect(request.rpId).toBe('localhost')
  })

  it('prefers PublicKeyCredential.parse*FromJSON when available', () => {
    const fake = installFakeWebAuthn({ jsonHelpers: true })
    decodeCreationOptions(creationOptionsJSON())
    decodeRequestOptions(requestOptionsJSON())
    expect(fake.parseCreation).toHaveBeenCalledTimes(1)
    expect(fake.parseRequest).toHaveBeenCalledTimes(1)
  })

  it('encodes credentials to the standard toJSON shape (manual fallback and native)', async () => {
    const manual = installFakeWebAuthn()
    const created = await manual.create({})
    expect(encodeCredential(created!)).toEqual(REGISTRATION_JSON)
    const asserted = await manual.get({})
    expect(encodeCredential(asserted!)).toEqual(ASSERTION_JSON)

    const native = installFakeWebAuthn({ jsonHelpers: true })
    expect(encodeCredential((await native.get({}))!)).toEqual(ASSERTION_JSON)
    expect(bufferToBase64url(bytes('cred-1'))).toBe(ASSERTION_JSON.id)
  })

  it('explains failures in plain words', () => {
    const cancelled = new WebAuthnError('cancelled')
    expect(keyErrorMessage(cancelled, 'sign_in', true)).toBe(
      'No key was used. Try again or use your 6-digit code.',
    )
    expect(keyErrorMessage(cancelled, 'register')).toBe(WEBAUTHN_COPY.cancelledRegister)
    expect(keyErrorMessage(new WebAuthnError('insecure'), 'sign_in')).toMatch(/HTTPS/)
    expect(keyErrorMessage(new ApiError(409, 'too_many_keys', 'x'), 'register_save')).toBe(
      WEBAUTHN_COPY.tooManyKeys,
    )
    expect(keyErrorMessage(new ApiError(409, 'mfa_required_by_facility', 'x'), 'remove')).toBe(
      WEBAUTHN_COPY.requiredByFacility,
    )
    expect(keyErrorMessage(new ApiError(401, 'not_authenticated', 'x'), 'register')).toBe(
      'Wrong password.',
    )
    expect(keyErrorMessage(new ApiError(400, 'webauthn_invalid', 'x'), 'step_up')).toBe(
      WEBAUTHN_COPY.keyRejected,
    )
    expect(keyErrorMessage(new ApiError(400, 'challenge_expired', 'x'), 'sign_in')).toBe(
      WEBAUTHN_COPY.timedOut,
    )
    expect(keyErrorMessage(new ApiError(429, 'too_many_attempts', ''), 'sign_in')).toMatch(
      /wait 15 minutes/,
    )
  })

  it('suggests an unused default name', () => {
    expect(nextKeyName([])).toBe('Security key 1')
    expect(nextKeyName([{ name: 'Security key 2' }])).toBe('Security key 3')
    expect(nextKeyName([{ name: 'Phone' }, { name: 'Security key 3' }])).toBe('Security key 4')
  })
})
