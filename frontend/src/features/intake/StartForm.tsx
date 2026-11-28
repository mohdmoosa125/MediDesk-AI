import { useId, useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError } from '../../lib/api'
import { intakeApi } from './intakeApi'
import { PatientAlert, PatientButton, StepHeading } from './PatientUi'
import type { StartResponse } from './types'

/** Bilingual messages for the start screen (the patient has not chosen a language yet). */
// Hindi lines are SAMPLES pending fluent review.
const MSG = {
  title: ['Start your form', 'अपना फ़ॉर्म शुरू करें'],
  code: ['Intake code (6 letters or numbers)', 'इनटेक कोड (6 अक्षर या अंक)'],
  year: ['Year of birth (for example 1980)', 'जन्म का वर्ष (जैसे 1980)'],
  start: ['Start', 'शुरू करें'],
  demo: ['Try a demo visit', 'डेमो विज़िट आज़माएँ'],
  codeShown: ['Your code', 'आपका कोड'],
  badCodeFormat: ['Please enter the 6-character code from your slip.', 'कृपया अपनी पर्ची पर दिया 6 अक्षरों का कोड लिखें।'],
  badYear: ['Please enter your year of birth as 4 digits.', 'कृपया अपना जन्म वर्ष 4 अंकों में लिखें।'],
  invalid: ['This code is not valid. Please ask staff for help.', 'यह कोड मान्य नहीं है। कृपया स्टाफ़ से मदद माँगें।'],
  staffAssist: [
    'Please ask a staff member to help you with this form.',
    'कृपया इस फ़ॉर्म के लिए किसी स्टाफ़ सदस्य से मदद माँगें।',
  ],
  inUse: [
    'This code is already in use. Please ask staff for a new code.',
    'यह कोड पहले से उपयोग में है। कृपया स्टाफ़ से नया कोड माँगें।',
  ],
  generic: [
    'Something went wrong. Please try again, or ask staff for help.',
    'कुछ गड़बड़ हो गई। कृपया दोबारा कोशिश करें, या स्टाफ़ से मदद माँगें।',
  ],
} as const

type Pair = readonly [string, string]

function errorPair(error: unknown): Pair {
  if (error instanceof ApiError) {
    if (error.code === 'staff_assist_required') return MSG.staffAssist
    if (error.code === 'code_in_use') return MSG.inUse
    if (error.status === 400 || error.status === 404 || error.status === 422) return MSG.invalid
  }
  return MSG.generic
}

function Bilingual({ pair }: { pair: Pair }) {
  return (
    <>
      <span className="block">{pair[0]}</span>
      <span lang="hi" className="block text-[0.85em] font-normal">
        {pair[1]}
      </span>
    </>
  )
}

const inputClass =
  'block w-full rounded-lg border-2 border-border-strong bg-surface-raised px-4 py-3 text-ink focus:border-brand-600 aria-[invalid=true]:border-danger-fg'

/**
 * Code + year-of-birth entry. The patient's name is never shown before the server confirms
 * both. `fixedCode` is used on the phone (code comes from the QR link).
 */
export function StartForm({
  channel,
  fixedCode,
  demoVisit = false,
  onStarted,
}: {
  channel: 'kiosk' | 'patient_phone'
  fixedCode?: string
  /** Demo mode: offer a synthetic visit so the kiosk can be tried without a reception slip. */
  demoVisit?: boolean
  onStarted: (response: StartResponse) => void
}) {
  const codeId = useId()
  const yearId = useId()
  const errorId = useId()
  const [code, setCode] = useState(fixedCode ?? '')
  const [year, setYear] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Pair | null>(null)

  async function tryDemoVisit() {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const visit = await api.post<{ code: string; birth_year: number }>('/demo/kiosk-visit')
      onStarted(await intakeApi.start(visit.code, visit.birth_year, channel))
    } catch (err) {
      setError(errorPair(err))
      setBusy(false)
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const cleanCode = code.trim().toUpperCase()
    if (!/^[A-Z0-9]{6}$/.test(cleanCode)) {
      setError(MSG.badCodeFormat)
      return
    }
    const birthYear = Number(year)
    if (!/^\d{4}$/.test(year.trim()) || birthYear < 1900 || birthYear > new Date().getFullYear()) {
      setError(MSG.badYear)
      return
    }
    setBusy(true)
    setError(null)
    try {
      const response = await intakeApi.start(cleanCode, birthYear, channel)
      onStarted(response)
    } catch (err) {
      setError(errorPair(err))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
      <StepHeading>
        <Bilingual pair={MSG.title} />
      </StepHeading>
      {fixedCode ? (
        <p>
          {MSG.codeShown[0]} / <span lang="hi">{MSG.codeShown[1]}</span>:{' '}
          <strong className="font-mono tracking-widest">{fixedCode.toUpperCase()}</strong>
        </p>
      ) : (
        <div className="space-y-2">
          <label htmlFor={codeId} className="block font-medium">
            <Bilingual pair={MSG.code} />
          </label>
          <input
            id={codeId}
            value={code}
            onChange={(event) => setCode(event.target.value.toUpperCase().slice(0, 6))}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={6}
            aria-invalid={error === MSG.badCodeFormat || undefined}
            aria-describedby={error === MSG.badCodeFormat ? errorId : undefined}
            className={`${inputClass} font-mono tracking-[0.3em] uppercase`}
          />
        </div>
      )}
      <div className="space-y-2">
        <label htmlFor={yearId} className="block font-medium">
          <Bilingual pair={MSG.year} />
        </label>
        <input
          id={yearId}
          value={year}
          onChange={(event) => setYear(event.target.value.replace(/\D/g, '').slice(0, 4))}
          inputMode="numeric"
          autoComplete="off"
          maxLength={4}
          aria-invalid={error === MSG.badYear || undefined}
          aria-describedby={error === MSG.badYear ? errorId : undefined}
          className={`${inputClass} max-w-xs`}
        />
      </div>
      {error && (
        <div id={errorId}>
          <PatientAlert>
            <Bilingual pair={error} />
          </PatientAlert>
        </div>
      )}
      <PatientButton type="submit" busy={busy} className="w-full sm:w-auto sm:min-w-48">
        {MSG.start[0]} / <span lang="hi">{MSG.start[1]}</span>
      </PatientButton>
      {demoVisit && !fixedCode && (
        <div className="space-y-2 rounded-lg border-2 border-dashed border-warn-fg/50 bg-warn-bg p-4">
          <p className="text-[0.7em] text-ink-muted">
            Demo only: no reception slip needed. A synthetic visit is created for you.
          </p>
          <PatientButton
            type="button"
            tone="secondary"
            busy={busy}
            onClick={() => void tryDemoVisit()}
            className="w-full sm:w-auto"
          >
            {MSG.demo[0]} / <span lang="hi">{MSG.demo[1]}</span>
          </PatientButton>
        </div>
      )}
    </form>
  )
}
