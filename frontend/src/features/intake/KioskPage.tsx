import { useState } from 'react'
import { useDocumentTitle } from '../../components/useDocumentTitle'
import { DoneStep } from './DoneStep'
import { HelpButton } from './HelpButton'
import { IntakeFlow } from './IntakeFlow'
import { PrintSheet } from './PrintSheet'
import { DemoBanner, InfoStrip } from './PatientUi'
import { StartForm } from './StartForm'
import { EN, HI, INTAKE_PAGE_TITLE } from './strings'
import type { FlowOutcome, IntakeSessionView } from './types'
import { useDemoMode } from './useDemoMode'

/** Seconds the thank-you screen stays before the kiosk is ready for the next patient. */
export const KIOSK_DONE_RESET_SECONDS = 15

type KioskState =
  | { kind: 'start'; notice: 'expired' | null }
  | { kind: 'flow'; token: string; session: IntakeSessionView }
  | {
      kind: 'finished'
      outcome: FlowOutcome
      language: string
      demo: boolean
      sheetToken: string | null
    }

/**
 * Waiting-hall kiosk (/kiosk). Every patient's token and answers are held only in this
 * component's state and are dropped on submit, decline, timeout or expiry, so the next
 * patient (or the browser Back button) never sees the previous patient's form.
 */
export function KioskPage() {
  const [state, setState] = useState<KioskState>({ kind: 'start', notice: null })
  const [round, setRound] = useState(0)
  // The kiosk resets 15 s after printing is over, however long the server waited for the AI.
  const [printing, setPrinting] = useState(false)
  const demo = useDemoMode()
  useDocumentTitle(INTAKE_PAGE_TITLE)

  function reset(notice: 'expired' | null = null) {
    setState({ kind: 'start', notice })
    setRound((value) => value + 1)
  }

  if (state.kind === 'flow') {
    return (
      <div className="min-h-screen bg-surface text-ink">
        <IntakeFlow
          key={state.token}
          token={state.token}
          initialSession={state.session}
          variant="kiosk"
          onFinished={(outcome, language, sheetToken) => {
            setPrinting(Boolean(sheetToken))
            setState({
              kind: 'finished',
              outcome,
              language,
              demo: state.session.demo_mode,
              sheetToken: sheetToken ?? null,
            })
          }}
          onExpired={() => reset('expired')}
          onInactive={() => reset(null)}
        />
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-surface text-2xl text-ink">
      <header>
        {(state.kind === 'finished' ? state.demo : demo) && (
          <DemoBanner>{EN.demoBanner}</DemoBanner>
        )}
        {state.kind !== 'finished' && (
          <div className="mx-auto flex max-w-3xl flex-wrap items-start justify-between gap-3 px-4 pt-6">
            <p className="text-[0.8em] font-semibold text-ink-muted">MediDesk — OPD intake</p>
            <HelpButton token={null} t={EN} secondary={HI} />
          </div>
        )}
      </header>
      <main className="mx-auto max-w-3xl space-y-6 px-4 py-6">
        {state.kind === 'finished' ? (
          <DoneStep
            outcome={state.outcome}
            language={state.language}
            autoResetSeconds={KIOSK_DONE_RESET_SECONDS}
            holdReset={printing}
            onReset={() => reset(null)}
          >
            {state.sheetToken && (
              <PrintSheet
                sheetToken={state.sheetToken}
                language={state.language}
                onSettled={() => setPrinting(false)}
              />
            )}
          </DoneStep>
        ) : (
          <>
            {state.notice === 'expired' && (
              <InfoStrip tone="warn">
                {EN.expired} <span lang="hi">{HI.expired}</span>
              </InfoStrip>
            )}
            <StartForm
              key={round}
              channel="kiosk"
              demoVisit={demo}
              onStarted={(response) =>
                setState({ kind: 'flow', token: response.intake_token, session: response.session })
              }
            />
          </>
        )}
      </main>
    </div>
  )
}
