import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { Button, Card, ErrorBanner, Notice, PageHeader } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { DoneStep } from './DoneStep'
import { intakeApi } from './intakeApi'
import { IntakeFlow } from './IntakeFlow'
import { StepHeadingLevel } from './PatientUi'
import { EN } from './strings'
import type { FlowOutcome, IntakeSessionView, Respondent } from './types'

interface EncounterSummary {
  id: string
  token_number: string
  patient: { full_name: string; birth_year: number; patient_number: string }
  department: { name: string }
}

type StaffState =
  | { kind: 'choose' }
  | { kind: 'flow'; token: string; session: IntakeSessionView }
  | { kind: 'finished'; outcome: FlowOutcome; language: string }
  | { kind: 'expired' }

const RESPONDENTS: { value: Respondent; label: string; hint: string }[] = [
  { value: 'patient', label: 'Patient', hint: 'The patient answers; you read and enter.' },
  { value: 'guardian', label: 'Guardian', hint: 'Required for patients under 18.' },
  { value: 'companion', label: 'Companion', hint: 'A relative or companion answers for the patient.' },
]

async function loadEncounter(id: string): Promise<EncounterSummary | null> {
  try {
    return await api.get<EncounterSummary>(`/encounters/${encodeURIComponent(id)}`)
  } catch {
    return null
  }
}

/** Staff-assisted intake (/encounters/:encounterId/assist). */
/** Same conservative rule as the server: the borderline year counts as under 18. */
function possiblyMinor(birthYear: number): boolean {
  return new Date().getFullYear() - birthYear - 1 < 18
}

export function StaffIntakePage() {
  const { encounterId = '' } = useParams()
  const navigate = useNavigate()
  const [encounter, setEncounter] = useState<EncounterSummary | null>(null)
  const [respondent, setRespondent] = useState<Respondent | null>(null)
  const [state, setState] = useState<StaffState>({ kind: 'choose' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const visitPath = `/encounters/${encounterId}`

  useEffect(() => {
    let active = true
    void loadEncounter(encounterId).then((result) => {
      if (active) setEncounter(result)
    })
    return () => {
      active = false
    }
  }, [encounterId])

  const minor = encounter ? possiblyMinor(encounter.patient.birth_year) : false
  const chosen = respondent ?? (minor ? 'guardian' : null)

  async function start() {
    if (!chosen) {
      setError('Choose who is answering the questions.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const response = await intakeApi.staffStart(encounterId, chosen)
      setState({ kind: 'flow', token: response.intake_token, session: response.session })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function endSession(token: string) {
    try {
      await intakeApi.end(token)
    } catch {
      // The session times out on its own; nothing else to do.
    }
    setState({ kind: 'choose' })
    navigate(visitPath)
  }

  const header = (
    <PageHeader
      title="Staff-assisted intake"
      description={
        encounter
          ? `${encounter.patient.full_name} · ${encounter.patient.patient_number} · Token ${encounter.token_number} · ${encounter.department.name}`
          : undefined
      }
      actions={
        state.kind === 'flow' ? (
          <Button variant="secondary" onClick={() => void endSession(state.token)}>
            End session and return to visit
          </Button>
        ) : (
          <Link to={visitPath} className="inline-flex min-h-6 items-center text-sm font-medium text-brand-700 underline">
            Back to visit
          </Link>
        )
      }
    />
  )

  if (state.kind === 'flow') {
    return (
      <div>
        {header}
        <div className="overflow-hidden rounded-card border border-border bg-surface-raised">
          {/* Step headings sit under this page's h1. */}
          <StepHeadingLevel value={2}>
            <IntakeFlow
              key={state.token}
              token={state.token}
              initialSession={state.session}
              variant="staff"
              onFinished={(outcome, language) => setState({ kind: 'finished', outcome, language })}
              onExpired={() => setState({ kind: 'expired' })}
            />
          </StepHeadingLevel>
        </div>
      </div>
    )
  }

  if (state.kind === 'finished' || state.kind === 'expired') {
    return (
      <div>
        {header}
        <Card>
          {state.kind === 'finished' ? (
            <div className="text-lg">
              <StepHeadingLevel value={2}>
                <DoneStep outcome={state.outcome} language={state.language} />
              </StepHeadingLevel>
            </div>
          ) : (
            <ErrorBanner title="Session ended" message={EN.expired} />
          )}
        </Card>
      </div>
    )
  }

  return (
    <div>
      {header}
      <Card title="Who is answering?" className="max-w-2xl">
        <fieldset className="space-y-3">
          <legend className="sr-only">Respondent</legend>
          {minor && (
            <Notice tone="warn">
              This patient is under 18. A guardian must answer, with staff help.
            </Notice>
          )}
          {RESPONDENTS.map((option) => (
            <label
              key={option.value}
              className="flex min-h-12 cursor-pointer items-start gap-3 rounded-md border border-border p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50"
            >
              <input
                type="radio"
                name="respondent"
                value={option.value}
                checked={chosen === option.value}
                disabled={minor && option.value !== 'guardian'}
                onChange={() => setRespondent(option.value)}
                className="mt-1 h-5 w-5 accent-brand-600"
              />
              <span>
                <span className="block font-medium">{option.label}</span>
                <span className="block text-sm text-ink-muted">{option.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <p className="mt-4 text-sm text-ink-muted">
          Read each question to the patient exactly as written and enter their own words. Do not
          interpret or add to their answers.
        </p>
        {error && (
          <div className="mt-4">
            <ErrorBanner message={error} />
          </div>
        )}
        <div className="mt-4">
          <Button size="lg" loading={busy} onClick={() => void start()}>
            Start intake
          </Button>
        </div>
      </Card>
    </div>
  )
}
