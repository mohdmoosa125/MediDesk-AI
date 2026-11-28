/** Two-step sign-in (TOTP) API calls and code helpers. Codes and secrets live in React state only. */
import { api, ApiError } from '../../lib/api'
import { isMe } from './auth'
import type { Me } from './auth'

/** Keep digits only, at most 6 (authenticator app codes). */
export function normalizeTotp(input: string): string {
  return input.replace(/\D/g, '').slice(0, 6)
}

/** Recovery codes look like ABCD-EF12; accept lower case and a missing dash. */
export function normalizeRecovery(input: string): string {
  return input
    .toUpperCase()
    .replace(/[^A-Z0-9-]/g, '')
    .slice(0, 9)
}

export const isTotp = (code: string) => /^\d{6}$/.test(code)
export const isRecoveryCode = (code: string) => /^[A-Z0-9]{4}-?[A-Z0-9]{4}$/.test(code)

/** "JBSWY3DPEHPK3PXP" → "JBSW Y3DP EHPK 3PXP" for typing into an app by hand. */
export function groupSecret(secret: string): string {
  return (secret.replace(/\s+/g, '').match(/.{1,4}/g) ?? []).join(' ')
}

export interface MfaSetup {
  secret: string
  otpauth_uri: string
}

/** The current user, or null when the session is gone (401). */
export async function currentUser(): Promise<Me | null> {
  try {
    return await api.get<Me>('/auth/me', { quietUnauthorized: true })
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

/** Auth endpoints usually answer with the user; fall back to GET /auth/me when they do not. */
async function userFrom(response: unknown): Promise<Me | null> {
  return isMe(response) ? response : currentUser()
}

export const mfaApi = {
  /** Second sign-in step: TOTP or recovery code. Returns the now signed-in user. */
  verify: async (code: string) =>
    userFrom(await api.post<unknown>('/auth/mfa/verify', { code }, { quietUnauthorized: true })),
  setup: (password: string) =>
    api.post<MfaSetup>('/auth/mfa/setup', { password }, { quietUnauthorized: true }),
  enable: (code: string) =>
    api.post<{ recovery_codes: string[] }>('/auth/mfa/enable', { code }, { quietUnauthorized: true }),
  disable: async (password: string, code: string) =>
    userFrom(
      await api.post<unknown>('/auth/mfa/disable', { password, code }, { quietUnauthorized: true }),
    ),
}

export const MFA_COPY = {
  wrongCode:
    'That code did not work. Enter the newest 6-digit code from your authenticator app — check that the time on your phone is correct.',
  wrongRecovery:
    'That recovery code did not work. Check it and try again — each recovery code works only once.',
  sessionExpired: 'Your sign-in has expired. Please sign in again with your password.',
  tooMany: 'Too many wrong attempts. Please wait 15 minutes or ask your Facility Admin for help.',
  requiredByFacility:
    'Your Facility requires two-step sign-in for your role, so it cannot be turned off. If you have lost your phone, ask your Facility Admin to reset it.',
} as const
