import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { StepHeading } from './PatientUi'
import { stringsFor } from './strings'
import type { FlowOutcome } from './types'

/**
 * Final screen after submit or decline. The intake token has already been dropped by the
 * parent when this renders. On the kiosk it returns to the start screen after `autoResetSeconds`.
 */
export function DoneStep({
  outcome,
  language,
  autoResetSeconds,
  holdReset = false,
  onReset,
  children,
}: {
  outcome: FlowOutcome
  language: string
  autoResetSeconds?: number
  /** Keep the countdown from starting (the kiosk is still printing the patient's sheet). */
  holdReset?: boolean
  onReset?: () => void
  children?: ReactNode
}) {
  const t = stringsFor(language)
  const [secondsLeft, setSecondsLeft] = useState(autoResetSeconds ?? 0)
  const onResetRef = useRef(onReset)
  useEffect(() => {
    onResetRef.current = onReset
  })

  useEffect(() => {
    if (!autoResetSeconds || holdReset) return
    const startedAt = Date.now()
    const timer = window.setInterval(() => {
      const left = autoResetSeconds - Math.floor((Date.now() - startedAt) / 1000)
      setSecondsLeft(Math.max(left, 0))
      if (left <= 0) {
        window.clearInterval(timer)
        onResetRef.current?.()
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [autoResetSeconds, holdReset])

  return (
    <div lang={language} className="space-y-5 text-center">
      <StepHeading>{t.doneTitle}</StepHeading>
      <p className="text-[1.1em]">{outcome === 'submitted' ? t.doneMessage : t.declinedMessage}</p>
      {autoResetSeconds && !holdReset ? (
        <p role="timer" className="text-[0.8em] text-ink-muted">
          {t.returningIn(secondsLeft)}
        </p>
      ) : null}
      {children}
    </div>
  )
}
