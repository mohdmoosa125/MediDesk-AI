import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'
import { Button, Field, inputClass } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import type { Tone } from '../../components/StatusBadge'
import { formatDateTime, formatTime } from '../../lib/format'
import { LANGUAGE_NAMES } from '../admin/api'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction } from '../dashboard/shared/resource'
import { alertsApi } from './api'
import type { AlertItem } from './api'

const STATUS_STYLE: Record<string, { tone: Tone; icon: string; label: string }> = {
  open: { tone: 'danger', icon: '▲', label: 'Open — not yet acknowledged' },
  acknowledged: { tone: 'warn', icon: '●', label: 'Acknowledged' },
  attended: { tone: 'info', icon: '◆', label: 'Attended' },
  resolved: { tone: 'neutral', icon: '■', label: 'Resolved' },
}

function minutesSince(iso: string, now: number): number {
  return Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000))
}

export function AlertCard({
  alert,
  canAct,
  timeZone,
  large,
  now,
  onChanged,
  showVisitLink = true,
}: {
  alert: AlertItem
  canAct: boolean
  timeZone: string
  large: boolean
  now: number
  onChanged: () => void
  /** False on an Alert Station session, which cannot open visits. */
  showVisitLink?: boolean
}) {
  const style = STATUS_STYLE[alert.status] ?? STATUS_STYLE.open
  const active = alert.status !== 'resolved'
  const heading = alert.kind === 'manual' ? 'Manual alert' : (alert.rule?.name ?? 'Safety rule alert')
  return (
    <article
      aria-label={`Alert for token ${alert.token_number}`}
      className={`rounded-card border-2 bg-surface-raised p-4 shadow-card ${
        alert.status === 'open' ? 'border-danger-fg' : 'border-border'
      }`}
    >
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className={`font-bold ${large ? 'text-3xl' : 'text-2xl'}`}>Token {alert.token_number}</p>
          <p className={`${large ? 'text-lg' : 'text-base'} font-medium`}>{alert.patient_name}</p>
          <p className="text-sm text-ink-muted">
            {alert.department_name} · <span className="font-medium text-ink">Location: {alert.location}</span>
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <StatusBadge tone={style.tone}>
            <span aria-hidden="true">{style.icon}</span>
            {style.label}
          </StatusBadge>
          {active && alert.escalation_level > 0 && (
            <StatusBadge tone="danger">
              <span aria-hidden="true">⬆</span>
              Escalation level {alert.escalation_level}
            </StatusBadge>
          )}
        </div>
      </header>

      <div className="mt-3 space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-semibold">{heading}</p>
          {alert.rule?.is_placeholder && (
            <StatusBadge tone="warn">
              <span aria-hidden="true">⚠</span>
              PLACEHOLDER — not clinically validated
            </StatusBadge>
          )}
        </div>
        {alert.trigger && alert.trigger.source === 'followup' ? (
          <p>
            <span className="text-ink-muted">Trigger (kiosk follow-up, free-text rule): </span>
            <span lang={alert.trigger.language ?? undefined}>
              {alert.trigger.question_text ?? 'Follow-up question'} — <strong>{alert.trigger.answer_display}</strong>
            </span>
            {alert.trigger.superseded && <span className="text-ink-muted"> (answer changed later)</span>}
          </p>
        ) : (
          alert.trigger && (
            <p>
              <span className="text-ink-muted">Trigger: </span>
              {alert.trigger.question_text} — <strong>{alert.trigger.answer_display}</strong>
              {alert.trigger.superseded && <span className="text-ink-muted"> (answer changed later)</span>}
            </p>
          )
        )}
        {alert.trigger?.superseded && alert.trigger.current_match && (
          <p>
            <span className="text-ink-muted">
              Still matches now{alert.trigger.current_match.source === 'followup' ? ' (kiosk follow-up)' : ''}:{' '}
            </span>
            <span lang={alert.trigger.current_match.language ?? undefined}>
              {alert.trigger.current_match.question_text ?? 'Question'} —{' '}
              <strong>{alert.trigger.current_match.answer_display}</strong>
            </span>
          </p>
        )}
        {alert.reason && (
          <p>
            <span className="text-ink-muted">Reason: </span>
            {alert.reason}
          </p>
        )}
        {alert.staff_instruction && Object.keys(alert.staff_instruction).length > 0 && (
          <div className="rounded-md border border-warn-fg/30 bg-warn-bg p-3 text-warn-fg">
            <p className="font-semibold">Staff instruction</p>
            {Object.entries(alert.staff_instruction).map(([lang, text]) => (
              <p key={lang} lang={lang} className="mt-1">
                {Object.keys(alert.staff_instruction ?? {}).length > 1 && (
                  <span className="sr-only">{LANGUAGE_NAMES[lang] ?? lang}: </span>
                )}
                {text}
              </p>
            ))}
          </div>
        )}
        <AlertTimeline alert={alert} timeZone={timeZone} now={now} />
        {showVisitLink && (
          <Link to={`/encounters/${alert.encounter_id}`} className="inline-flex min-h-6 items-center font-medium text-brand-700 underline">
            Open visit {alert.token_number}
          </Link>
        )}
      </div>

      {canAct && active && <AlertActions alert={alert} onChanged={onChanged} />}
    </article>
  )
}

function AlertTimeline({ alert, timeZone, now }: { alert: AlertItem; timeZone: string; now: number }) {
  const waited = minutesSince(alert.created_at, now)
  const steps: [string, string | null, string | null][] = [
    ['Acknowledged', alert.acknowledged_by_name, alert.acknowledged_at],
    ['Attended', alert.attended_by_name, alert.attended_at],
    ['Resolved', alert.resolved_by_name, alert.resolved_at],
  ]
  return (
    <ul className="space-y-0.5 text-xs text-ink-muted">
      <li>
        Raised {formatDateTime(alert.created_at, timeZone)}
        {alert.raised_by_name ? ` by ${alert.raised_by_name}` : ''}
        {alert.status === 'open' && ` · waiting ${waited} min`}
      </li>
      {steps
        .filter(([, , at]) => at)
        .map(([label, by, at]) => (
          <li key={label}>
            {label} {formatTime(at, timeZone)}
            {by ? ` by ${by}` : ''}
          </li>
        ))}
      {alert.action_note && <li>Action taken: {alert.action_note}</li>}
    </ul>
  )
}

function AlertActions({ alert, onChanged }: { alert: AlertItem; onChanged: () => void }) {
  const action = useAction()
  const [resolving, setResolving] = useState(false)
  const [note, setNote] = useState('')
  const [noteError, setNoteError] = useState<string | null>(null)

  const step = async (fn: () => Promise<unknown>) => {
    const result = await action.run(fn)
    if (result.ok) {
      setResolving(false)
      setNote('')
      onChanged()
    }
  }

  const onResolve = async (event: FormEvent) => {
    event.preventDefault()
    const text = note.trim()
    if (text.length < 3) {
      setNoteError('Describe the action taken (at least 3 characters).')
      return
    }
    setNoteError(null)
    await step(() => alertsApi.resolve(alert.id, text))
  }

  return (
    <div className="mt-4 space-y-3 border-t border-border pt-3">
      <ActionError error={action.error} action="respond to alerts" />
      <div className="flex flex-wrap gap-2">
        {alert.status === 'open' && (
          <Button size="lg" loading={action.pending} onClick={() => void step(() => alertsApi.acknowledge(alert.id))}>
            Acknowledge
          </Button>
        )}
        {alert.status === 'acknowledged' && (
          <Button size="lg" loading={action.pending} onClick={() => void step(() => alertsApi.attend(alert.id))}>
            Mark attended
          </Button>
        )}
        {(alert.status === 'acknowledged' || alert.status === 'attended') && !resolving && (
          <Button
            size="lg"
            variant="secondary"
            disabled={action.pending}
            onClick={() => setResolving(true)}
          >
            Resolve…
          </Button>
        )}
      </div>
      {resolving && (
        <form noValidate onSubmit={(e) => void onResolve(e)} className="space-y-2" aria-label={`Resolve alert for token ${alert.token_number}`}>
          <Field label="Action taken" required error={noteError} hint="Required. What was done for the patient?">
            {(props) => (
              <textarea
                {...props}
                rows={3}
                maxLength={1000}
                className={inputClass}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={action.pending}>
              Resolve alert
            </Button>
            <Button variant="ghost" disabled={action.pending} onClick={() => setResolving(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}
