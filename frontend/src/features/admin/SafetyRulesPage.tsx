import { useState } from 'react'
import { Button, Card, EmptyState, LoadingState, Notice, PageHeader } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime } from '../../lib/format'
import { useAuth } from '../auth/auth'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { useAction, useResource, useTimeZone } from '../dashboard/shared/resource'
import { LANGUAGE_NAMES, safetyRulesApi } from './api'
import type { I18nText, RuleCondition, SafetyRule } from './api'
import { SafetyRuleForm } from './SafetyRuleForm'

function describeCondition(condition: RuleCondition): string {
  if (condition.op === 'is_yes') return `${condition.question_id} is answered Yes`
  if (condition.op === 'mentions_any') {
    const where =
      condition.question_id === 'free_text' ? 'Any free-text answer (incl. kiosk follow-ups)' : condition.question_id
    const phrases = Array.isArray(condition.value) ? condition.value.join(', ') : ''
    return `${where} mentions any of: ${phrases}`
  }
  const value = typeof condition.value === 'string' ? condition.value : JSON.stringify(condition.value)
  return `${condition.question_id} ${condition.op === 'includes' ? 'includes' : 'equals'} ${value}`
}

export function SafetyRulesPage() {
  const { hasRole, hasPermission } = useAuth()
  const isAdmin = hasRole('facility_admin')
  const canApprove = hasRole('clinician') && hasPermission('clinician_approver')
  const rules = useResource((signal) => safetyRulesApi.list(signal), 'safety-rules')
  const [creating, setCreating] = useState(false)
  const [showRetired, setShowRetired] = useState(false)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Safety rules"
        description="Deterministic rules on saved answers that raise staff alerts and show the patient an instruction. Never evaluated by the AI."
        actions={isAdmin && !creating ? <Button onClick={() => setCreating(true)}>New rule</Button> : undefined}
      />
      <Notice tone="warn">
        <span aria-hidden="true">⚠ </span>
        Rules marked PLACEHOLDER are not clinically validated. They run only in demo mode until a
        Clinician Approver approves them.
      </Notice>
      {creating && (
        <SafetyRuleForm
          onCancel={() => setCreating(false)}
          onCreated={() => {
            setCreating(false)
            void rules.refresh()
          }}
        />
      )}
      <label className="flex min-h-6 items-center gap-2 text-sm">
        <input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} />
        Show retired rules
      </label>
      {rules.state.status === 'loading' && <LoadingState label="Loading safety rules…" />}
      {rules.state.status === 'error' && (
        <LoadError error={rules.state.error} onRetry={rules.retry} action="view safety rules" />
      )}
      {rules.state.status === 'ready' && (() => {
        const shown = rules.state.data.items.filter((r) => showRetired || r.status !== 'retired')
        if (shown.length === 0)
          return (
            <EmptyState title="No safety rules to show">
              {isAdmin ? 'Create a rule; it starts as a placeholder.' : 'A Facility Admin has not created any yet.'}
            </EmptyState>
          )
        return (
          <ul className="space-y-4">
            {shown.map((rule) => (
              <li key={rule.id}>
                <RuleCard rule={rule} isAdmin={isAdmin} canApprove={canApprove} onChanged={() => void rules.refresh()} />
              </li>
            ))}
          </ul>
        )
      })()}
    </div>
  )
}

function RuleStatus({ rule }: { rule: SafetyRule }) {
  if (rule.status === 'placeholder' || rule.is_placeholder)
    return (
      <StatusBadge tone="warn">
        <span aria-hidden="true">⚠</span>PLACEHOLDER — not clinically validated
      </StatusBadge>
    )
  if (rule.status === 'approved')
    return (
      <StatusBadge tone="ok">
        <span aria-hidden="true">✓</span>Approved
      </StatusBadge>
    )
  return (
    <StatusBadge tone="neutral">
      <span aria-hidden="true">▪</span>Retired
    </StatusBadge>
  )
}

function Instructions({ title, text }: { title: string; text: I18nText }) {
  return (
    <div>
      <p className="text-xs font-semibold text-ink-muted uppercase">{title}</p>
      <dl className="mt-1 space-y-1">
        {Object.entries(text).map(([lang, value]) => (
          <div key={lang} className="flex gap-2">
            <dt lang={lang} className="w-16 shrink-0 text-xs text-ink-muted">
              {(LANGUAGE_NAMES[lang] ?? lang).split(' ')[0]}
            </dt>
            <dd lang={lang}>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function RuleCard({
  rule,
  isAdmin,
  canApprove,
  onChanged,
}: {
  rule: SafetyRule
  isAdmin: boolean
  canApprove: boolean
  onChanged: () => void
}) {
  const timeZone = useTimeZone()
  const action = useAction()
  const [confirmRetire, setConfirmRetire] = useState(false)
  const run = async (fn: () => Promise<unknown>) => {
    const result = await action.run(fn)
    if (result.ok) {
      setConfirmRetire(false)
      onChanged()
    }
  }

  return (
    <Card
      title={
        <span>
          {rule.name} <span className="text-sm font-normal text-ink-muted">· {rule.rule_key} v{rule.version_no}</span>
        </span>
      }
      actions={<RuleStatus rule={rule} />}
    >
      <div className="space-y-3 text-sm">
        <p>
          <span className="text-ink-muted">When </span>
          <code className="rounded bg-surface px-1">{describeCondition(rule.condition)}</code>
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          <Instructions title="Patient instruction" text={rule.patient_instruction} />
          <Instructions title="Staff instruction" text={rule.staff_instruction} />
        </div>
        {rule.approved_by_name && (
          <p className="text-xs text-ink-muted">
            Approved by {rule.approved_by_name}, {formatDateTime(rule.approved_at, timeZone)}
          </p>
        )}
        <ActionError error={action.error} action="change safety rules" />
        <div className="flex flex-wrap gap-2">
          {canApprove && rule.status === 'placeholder' && (
            <Button loading={action.pending} onClick={() => void run(() => safetyRulesApi.approve(rule.id))} aria-label={`Approve rule ${rule.name}`}>
              Approve
            </Button>
          )}
          {isAdmin && rule.status !== 'retired' && !confirmRetire && (
            <Button variant="secondary" disabled={action.pending} onClick={() => setConfirmRetire(true)} aria-label={`Retire rule ${rule.name}`}>
              Retire
            </Button>
          )}
          {confirmRetire && (
            <>
              <span className="self-center">Retired rules stop raising alerts.</span>
              <Button variant="danger" loading={action.pending} onClick={() => void run(() => safetyRulesApi.retire(rule.id))}>
                Confirm retire
              </Button>
              <Button variant="secondary" disabled={action.pending} onClick={() => setConfirmRetire(false)}>
                Cancel
              </Button>
            </>
          )}
        </div>
      </div>
    </Card>
  )
}
