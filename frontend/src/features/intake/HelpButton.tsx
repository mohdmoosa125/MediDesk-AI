import { useState } from 'react'
import { intakeApi, isExpired } from './intakeApi'
import { PatientButton } from './PatientUi'
import type { UiStrings } from './strings'

type HelpState = 'idle' | 'sending' | 'sent' | 'failed' | 'no_session'

/**
 * Always-visible "Ask staff for help". With a session it notifies staff (POST /intake/help);
 * without one (start screen) it tells the patient where to go. Never promises that staff
 * are coming — the patient is always asked to tell someone nearby as well.
 */
export function HelpButton({
  token,
  t,
  onExpired,
  secondary,
  secondaryLang = 'hi',
}: {
  token: string | null
  t: UiStrings
  onExpired?: () => void
  /** Second-language line shown under the message (start screens are bilingual). */
  secondary?: UiStrings | null
  /** Language of `secondary` (default Hindi, as on the start screens). */
  secondaryLang?: string
}) {
  const [state, setState] = useState<HelpState>('idle')

  async function ask() {
    if (!token) {
      setState('no_session')
      return
    }
    setState('sending')
    try {
      await intakeApi.help(token)
      setState('sent')
    } catch (error) {
      if (isExpired(error) && onExpired) {
        onExpired()
        return
      }
      setState('failed')
    }
  }

  const message = (s: UiStrings) =>
    state === 'sent'
      ? s.helpSent
      : state === 'failed'
        ? s.helpFailed
        : state === 'no_session'
          ? s.helpNoSession
          : null

  return (
    <div className="flex flex-col items-end gap-2">
      <PatientButton tone="secondary" busy={state === 'sending'} onClick={() => void ask()}>
        <span aria-hidden="true">✋</span>
        {t.askHelp}
        {secondary && (
          <span className="font-normal">
            {' '}
            / <span lang={secondaryLang}>{secondary.askHelp}</span>
          </span>
        )}
      </PatientButton>
      <div role="status" className="max-w-md text-right text-[0.8em]">
        {message(t) && <p className="font-medium">{message(t)}</p>}
        {secondary && message(secondary) && <p lang={secondaryLang}>{message(secondary)}</p>}
      </div>
    </div>
  )
}
