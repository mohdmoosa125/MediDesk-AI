import { useState } from 'react'
import { Button, Card, EmptyState, LoadingState, TableScroll } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime } from '../../lib/format'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { useAction, useResource, useTimeZone } from '../dashboard/shared/resource'
import { aiQualityApi } from './api'
import type { AIQualityRun } from './api'

function newestFirst(runs: AIQualityRun[]): AIQualityRun[] {
  return [...runs].sort(
    (a, b) => new Date(b.finished_at).getTime() - new Date(a.finished_at).getTime(),
  )
}

/** AI quality suite (FR-33): synthetic test cases a hosted AI provider must pass before use. */
export function AiQualityCard() {
  const timeZone = useTimeZone()
  const runs = useResource((signal) => aiQualityApi.runs(signal), 'ai-quality-runs')
  const action = useAction()
  const [finished, setFinished] = useState<AIQualityRun | null>(null)

  const runSuite = async () => {
    setFinished(null)
    const result = await action.run(() => aiQualityApi.run())
    if (result.ok) {
      setFinished(result.value)
      if (runs.state.status === 'ready') {
        runs.setData(newestFirst([result.value, ...runs.state.data.filter((r) => r.id !== result.value.id)]))
      } else {
        void runs.refresh()
      }
    }
  }

  return (
    <Card
      title="AI quality suite"
      actions={
        <Button variant="secondary" loading={action.pending} onClick={() => void runSuite()}>
          Run quality suite
        </Button>
      }
    >
      <div className="space-y-4 text-sm">
        <p className="text-ink-muted">
          Runs about 30 synthetic intake cases (English and Hindi) against the configured AI
          provider and checks that drafts add no facts, copy medicines and allergies exactly, keep
          missing answers missing and ignore instructions hidden in answers. No patient data is
          used. A hosted AI provider can be enabled only after the latest run for that provider and
          model has passed.
        </p>
        {action.pending && (
          <p role="status" className="text-ink-muted">
            Running the quality suite… this can take a few minutes with a hosted provider.
          </p>
        )}
        <ActionError error={action.error} action="run the AI quality suite" />
        {finished && (
          <p role="status" className={finished.passed ? 'font-medium text-ok-fg' : 'font-medium text-danger-fg'}>
            Quality suite {finished.passed ? 'passed' : 'failed'}: {finished.cases_passed} of{' '}
            {finished.cases_total} cases passed.
          </p>
        )}

        {runs.state.status === 'loading' && <LoadingState label="Loading quality runs…" />}
        {runs.state.status === 'error' && (
          <LoadError error={runs.state.error} onRetry={runs.retry} action="view AI quality runs" />
        )}
        {runs.state.status === 'ready' &&
          (runs.state.data.length === 0 ? (
            <EmptyState title="No quality runs yet">
              Run the suite before enabling a hosted AI provider.
            </EmptyState>
          ) : (
            <TableScroll label="AI quality runs">
              <table className="w-full min-w-[28rem] text-left text-sm">
                <caption className="sr-only">AI quality runs, newest first</caption>
                <thead className="border-b border-border text-xs text-ink-muted uppercase">
                  <tr>
                    <th scope="col" className="py-2 pr-3">Date</th>
                    <th scope="col" className="py-2 pr-3">Provider</th>
                    <th scope="col" className="py-2 pr-3">Model</th>
                    <th scope="col" className="py-2">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {newestFirst(runs.state.data).map((run) => (
                    <tr key={run.id} className="border-b border-border last:border-0">
                      <td className="py-2 pr-3">{formatDateTime(run.finished_at, timeZone)}</td>
                      <td className="py-2 pr-3">{run.provider}</td>
                      <td className="py-2 pr-3">{run.model ?? '—'}</td>
                      <td className="py-2">
                        <span className="flex flex-wrap items-center gap-2">
                          {run.passed ? (
                            <StatusBadge tone="ok">
                              <span aria-hidden="true">✓</span>Passed
                            </StatusBadge>
                          ) : (
                            <StatusBadge tone="danger">
                              <span aria-hidden="true">✕</span>Failed
                            </StatusBadge>
                          )}
                          <span>
                            {run.cases_passed}/{run.cases_total}
                          </span>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ))}
      </div>
    </Card>
  )
}
