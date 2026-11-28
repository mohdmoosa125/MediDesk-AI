import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'
import { Button, Card, EmptyState, Field, inputClass, LoadingState, TableScroll } from '../../components/ui'
import type { Page } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { LoadError } from '../dashboard/shared/ErrorView'
import { Pager } from '../dashboard/shared/Pager'
import { SEX_LABELS, patientsApi } from './api'
import type { PatientSearchRequest, PatientSearchResult } from './api'

type SearchBy = 'query' | 'uhid' | 'patient_number' | 'mobile'

const SEARCH_BY: Record<SearchBy, { label: string; hint: string }> = {
  query: { label: 'Name', hint: 'At least 3 letters of the name' },
  uhid: { label: 'UHID', hint: 'Exact hospital ID' },
  patient_number: { label: 'Patient number', hint: 'For example P000123' },
  mobile: { label: 'Mobile', hint: '10-digit mobile number' },
}

function validate(by: SearchBy, term: string): string | null {
  const value = term.trim()
  if (by === 'query' && value.replace(/\s+/g, ' ').length < 3)
    return 'Enter at least 3 letters of the name.'
  if (by === 'mobile' && !/^\d{10}$/.test(value)) return 'Enter the full 10-digit mobile number.'
  if (!value) return 'Enter something to search for.'
  return null
}

type Results =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'error'; error: unknown }
  | { kind: 'ready'; page: Page<PatientSearchResult> }

/** Search patients. The search term is sent in a POST body and kept in memory only. */
export function PatientSearch() {
  const [by, setBy] = useState<SearchBy>('query')
  const [term, setTerm] = useState('')
  const [inputError, setInputError] = useState<string | null>(null)
  const [request, setRequest] = useState<PatientSearchRequest | null>(null)
  const [results, setResults] = useState<Results>({ kind: 'idle' })

  const run = (next: PatientSearchRequest) => {
    setRequest(next)
    setResults({ kind: 'loading' })
    patientsApi.search(next).then(
      (page) => setResults({ kind: 'ready', page }),
      (error: unknown) => setResults({ kind: 'error', error }),
    )
  }

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const problem = validate(by, term)
    setInputError(problem)
    if (problem) return
    const value = by === 'query' ? term.trim().replace(/\s+/g, ' ') : term.trim()
    run({ [by]: value, page: 1, page_size: 25 })
  }

  const loading = results.kind === 'loading'

  return (
    <Card title="Find a patient">
      <form
        role="search"
        aria-label="Patient search"
        noValidate
        onSubmit={onSubmit}
        className="grid gap-3 sm:grid-cols-[12rem_1fr_auto] sm:items-start"
      >
        <Field label="Search by">
          {(props) => (
            <select
              {...props}
              className={inputClass}
              value={by}
              onChange={(e) => {
                setBy(e.target.value as SearchBy)
                setInputError(null)
              }}
            >
              {Object.entries(SEARCH_BY).map(([value, option]) => (
                <option key={value} value={value}>
                  {option.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={SEARCH_BY[by].label} hint={SEARCH_BY[by].hint} error={inputError}>
          {(props) => (
            <input
              {...props}
              type="search"
              className={inputClass}
              autoComplete="off"
              value={term}
              onChange={(e) => setTerm(e.target.value)}
            />
          )}
        </Field>
        <div className="sm:pt-6">
          <Button type="submit" loading={loading} className="w-full sm:w-auto">
            Search
          </Button>
        </div>
      </form>

      <div className="mt-4">
        {results.kind === 'loading' && <LoadingState label="Searching…" />}
        {results.kind === 'error' && (
          <LoadError
            error={results.error}
            action="search patients"
            onRetry={request ? () => run(request) : undefined}
          />
        )}
        {results.kind === 'ready' && results.page.items.length === 0 && (
          <EmptyState title="No matching patients">
            Check the spelling or try another detail (UHID, patient number or mobile). If the
            patient is new, register them.
          </EmptyState>
        )}
        {results.kind === 'ready' && results.page.items.length > 0 && (
          <>
            <ResultsTable items={results.page.items} />
            <Pager
              page={results.page.page}
              pageSize={results.page.page_size}
              total={results.page.total}
              label="Search result pages"
              onPage={(page) => request && run({ ...request, page })}
            />
          </>
        )}
      </div>
    </Card>
  )
}

function ResultsTable({ items }: { items: PatientSearchResult[] }) {
  return (
    <TableScroll label="Matching patients">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">Matching patients</caption>
        <thead className="border-b border-border text-xs text-ink-muted uppercase">
          <tr>
            <th scope="col" className="py-2 pr-3">Patient</th>
            <th scope="col" className="py-2 pr-3">Number</th>
            <th scope="col" className="py-2 pr-3">Born</th>
            <th scope="col" className="py-2 pr-3">Sex</th>
            <th scope="col" className="py-2 pr-3">UHID</th>
            <th scope="col" className="py-2 pr-3">Mobile</th>
            <th scope="col" className="py-2">Last visit</th>
          </tr>
        </thead>
        <tbody>
          {items.map((patient) => (
            <tr key={patient.id} className="border-b border-border last:border-0">
              <td className="py-2 pr-3">
                <Link to={`/patients/${patient.id}`} className="font-medium text-brand-700 underline">
                  {patient.full_name}
                </Link>
              </td>
              <td className="py-2 pr-3">{patient.patient_number}</td>
              <td className="py-2 pr-3">{patient.birth_year}</td>
              <td className="py-2 pr-3">{SEX_LABELS[patient.sex] ?? patient.sex}</td>
              <td className="py-2 pr-3">{patient.uhid ?? '—'}</td>
              <td className="py-2 pr-3">
                {patient.mobile_last4 ? (
                  <span>
                    <span aria-hidden="true">••••••</span>
                    <span className="sr-only">ending in </span>
                    {patient.mobile_last4}
                  </span>
                ) : (
                  '—'
                )}
              </td>
              <td className="py-2">{formatDate(patient.last_visit_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}
