import { useState } from 'react'
import { useDocumentTitle } from '../../components/useDocumentTitle'
import { useParams } from 'react-router'
import { DoneStep } from './DoneStep'
import { HelpButton } from './HelpButton'
import { IntakeFlow } from './IntakeFlow'
import { DemoBanner, PatientAlert } from './PatientUi'
import { StartForm } from './StartForm'
import { EN, HI, INTAKE_PAGE_TITLE } from './strings'
import type { FlowOutcome, IntakeSessionView } from './types'
import { useDemoMode } from './useDemoMode'

type PhoneState =
  | { kind: 'start' }
  | { kind: 'flow'; token: string; session: IntakeSessionView }
  | { kind: 'finished'; outcome: FlowOutcome; language: string }
  | { kind: 'expired' }

/** Patient's own phone via the QR link (/i/:code). The server enforces the idle timeout. */
export function PhoneIntakePage() {
  const { code = '' } = useParams()
  const [state, setState] = useState<PhoneState>({ kind: 'start' })
  const demo = useDemoMode()
  useDocumentTitle(INTAKE_PAGE_TITLE)

  if (state.kind === 'flow') {
    return (
      <div className="min-h-screen bg-surface text-ink">
        <IntakeFlow
          key={state.token}
          token={state.token}
          initialSession={state.session}
          variant="phone"
          onFinished={(outcome, language) => setState({ kind: 'finished', outcome, language })}
          onExpired={() => setState({ kind: 'expired' })}
        />
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-surface text-lg text-ink">
      <header>
        {demo && <DemoBanner>{EN.demoBanner}</DemoBanner>}
        {state.kind !== 'finished' && (
          <div className="mx-auto flex max-w-2xl flex-wrap items-start justify-between gap-3 px-4 pt-6">
            <p className="text-[0.8em] font-semibold text-ink-muted">MediDesk — OPD intake</p>
            <HelpButton token={null} t={EN} secondary={HI} />
          </div>
        )}
      </header>
      <main className="mx-auto max-w-2xl space-y-6 px-4 py-6">
        {state.kind === 'finished' ? (
          <DoneStep outcome={state.outcome} language={state.language} />
        ) : (
          <>
            {state.kind === 'expired' ? (
              <PatientAlert>
                <span className="block">{EN.expired}</span>
                <span lang="hi" className="block">
                  {HI.expired}
                </span>
              </PatientAlert>
            ) : (
              <StartForm
                channel="patient_phone"
                fixedCode={code}
                onStarted={(response) =>
                  setState({ kind: 'flow', token: response.intake_token, session: response.session })
                }
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}
