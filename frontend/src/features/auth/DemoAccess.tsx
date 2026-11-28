import { useEffect, useState } from 'react'
import { Button, ErrorBanner } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import type { Me } from './auth'

export interface DemoAccount {
  username: string
  full_name: string
  roles: string[]
  permissions: string[]
}

interface DemoAccounts {
  facility: string
  visit_birth_year: number
  items: DemoAccount[]
}

const demoApi = {
  accounts: () => api.get<DemoAccounts>('/demo/accounts'),
  signIn: (username: string) => api.post<Me>('/demo/sign-in', { username }),
}

/** What each demo account is for, in plain words. */
const ROLE_HINT: Record<string, string> = {
  facility_admin: 'Settings, users, test list, safety rules',
  registration_staff: 'Register patients, give visit codes',
  clinician: 'Review intake reports',
  technical_admin: 'System status and audit log',
}

function hint(account: DemoAccount): string {
  if (account.permissions.includes('clinician_approver')) return 'Approve reports, test list and rules'
  if (account.permissions.includes('alert_responder') && account.roles.includes('registration_staff'))
    return 'Nurse: safety alerts and registration'
  return account.roles.map((role) => ROLE_HINT[role] ?? role).join(' · ')
}

/**
 * Demo only: one click opens a demo account without a password. The server answers 404 unless
 * DEMO_MODE and DEMO_QUICK_ACCESS are on (never in production), and then nothing is shown.
 */
export function DemoAccess({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [data, setData] = useState<DemoAccounts | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    demoApi
      .accounts()
      .then((result) => active && setData(result))
      .catch(() => active && setData(null))
    return () => {
      active = false
    }
  }, [])

  if (!data || data.items.length === 0) return null

  async function open(username: string) {
    if (busy) return
    setBusy(username)
    setError(null)
    try {
      onSignedIn(await demoApi.signIn(username))
    } catch (err) {
      setError(errorMessage(err))
      setBusy(null)
    }
  }

  return (
    <section
      aria-labelledby="demo-access-title"
      className="mb-6 space-y-3 rounded-card border-2 border-warn-fg/40 bg-warn-bg p-5"
    >
      <div>
        <h2 id="demo-access-title" className="text-base font-semibold">
          Demo — open without a password
        </h2>
        <p className="mt-1 text-xs text-ink-muted">
          {data.facility}. Synthetic data only. This panel never appears on a real installation.
        </p>
      </div>
      {error && <ErrorBanner title="Could not open the demo account" message={error} />}
      <ul className="grid gap-2">
        {data.items.map((account) => (
          <li key={account.username}>
            <Button
              variant="secondary"
              className="w-full justify-start text-left"
              loading={busy === account.username}
              disabled={busy !== null && busy !== account.username}
              onClick={() => void open(account.username)}
            >
              <span className="block">
                <span className="block font-semibold">{account.full_name}</span>
                <span className="block text-xs font-normal text-ink-muted">{hint(account)}</span>
              </span>
            </Button>
          </li>
        ))}
      </ul>
      <a
        href="/kiosk"
        className="block rounded-lg bg-brand-600 px-4 py-3 text-center font-semibold text-white hover:bg-brand-700"
      >
        Open the patient kiosk →
      </a>
    </section>
  )
}
