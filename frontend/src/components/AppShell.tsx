import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { mfaOf, useAuth } from '../features/auth/auth'
import type { Permission, Role } from '../features/auth/auth'
import { api, inBackground } from '../lib/api'
import { useFocusMainOnNavigate } from './useFocusMainOnNavigate'

interface NavItem {
  to: string
  label: string
  roles: Role[]
  permission?: Permission
  badge?: 'alerts' | 'messages'
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', roles: ['facility_admin', 'registration_staff', 'clinician'] },
  { to: '/patients', label: 'Patients', roles: ['facility_admin', 'registration_staff', 'clinician'] },
  { to: '/queue', label: 'OPD Queue', roles: ['facility_admin', 'registration_staff', 'clinician'] },
  { to: '/review', label: 'Review', roles: ['clinician'] },
  {
    to: '/messages',
    label: 'Messages',
    roles: ['facility_admin', 'registration_staff', 'clinician'],
    badge: 'messages',
  },
  {
    to: '/alerts',
    label: 'Alerts',
    roles: ['facility_admin', 'registration_staff', 'clinician'],
    badge: 'alerts',
  },
  { to: '/admin/users', label: 'Users', roles: ['facility_admin'] },
  { to: '/admin/facility', label: 'Facility', roles: ['facility_admin'] },
  { to: '/admin/questionnaires', label: 'Questionnaires', roles: ['facility_admin', 'clinician'] },
  { to: '/admin/safety-rules', label: 'Safety rules', roles: ['facility_admin', 'clinician'] },
  { to: '/admin/test-catalogue', label: 'Test catalogue', roles: ['facility_admin', 'clinician'] },
  { to: '/audit', label: 'Audit log', roles: ['facility_admin', 'technical_admin'] },
  { to: '/status', label: 'System status', roles: ['facility_admin', 'technical_admin'] },
  {
    to: '/account/security',
    label: 'My security',
    roles: ['facility_admin', 'registration_staff', 'clinician', 'technical_admin'],
  },
]

interface AlertSummary {
  open: number
  responders_online: number
}

/** Unread care-team messages across visits (GET /messages/unread). */
function useUnreadMessages(enabled: boolean): number {
  const [total, setTotal] = useState(0)
  useEffect(() => {
    if (!enabled) return
    let active = true
    const load = () =>
      api
        .get<{ total: number }>('/messages/unread')
        .then((next) => active && setTotal(next.total))
        .catch(() => undefined)
    void load()
    const timer = window.setInterval(() => inBackground(load), 15000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [enabled])
  return total
}

function useAlertSummary(enabled: boolean): AlertSummary | null {
  const [summary, setSummary] = useState<AlertSummary | null>(null)
  useEffect(() => {
    if (!enabled) return
    let active = true
    const load = () =>
      api
        .get<AlertSummary>('/alerts/summary')
        .then((next) => active && setSummary(next))
        .catch(() => undefined)
    void load()
    const timer = window.setInterval(() => inBackground(load), 15000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [enabled])
  return summary
}

export function AppShell({ demoMode }: { demoMode: boolean }) {
  const { me, signOut, hasRole } = useAuth()
  const navigate = useNavigate()
  useFocusMainOnNavigate()
  // Until required two-step sign-in is set up, only "My security" is usable.
  const enrolling = mfaOf(me).enrollment_required
  // An Alert Station session may only use the alerts screen (the API refuses everything else).
  const station = !!me?.session.alert_station
  const items = NAV_ITEMS.filter(
    (item) =>
      hasRole(...item.roles) &&
      (!enrolling || item.to === '/account/security') &&
      (!station || item.to === '/alerts'),
  )
  const seesAlerts = !enrolling && hasRole('facility_admin', 'registration_staff', 'clinician')
  const alerts = useAlertSummary(seesAlerts)
  const unreadMessages = useUnreadMessages(seesAlerts && !station)

  const onSignOut = async () => {
    await signOut()
    navigate('/login', { replace: true })
  }

  return (
    <div className="flex min-h-screen flex-col">
      {/* WCAG 2.4.1: first Tab stop jumps over the banners and navigation. */}
      <a
        href="#main-content"
        data-app-chrome=""
        onClick={(event) => {
          event.preventDefault()
          document.getElementById('main-content')?.focus()
        }}
        className="sr-only z-50 rounded-md bg-surface-raised px-4 py-2 font-semibold text-brand-700 shadow-card focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to main content
      </a>
      {demoMode && (
        <div
          role="status"
          data-app-chrome=""
          className="bg-warn-bg px-4 py-1.5 text-center text-sm font-semibold text-warn-fg"
        >
          DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE
        </div>
      )}
      {alerts && alerts.responders_online === 0 && (
        <div role="alert" data-app-chrome="" className="bg-danger-bg px-4 py-1.5 text-center text-sm text-danger-fg">
          <strong>No Alert Responder is signed in.</strong> Safety alerts will not reach anyone
          on duty. Follow the hospital's manual escalation procedure.
        </div>
      )}
      <header data-app-chrome="" className="border-b border-border bg-surface-raised">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <NavLink to="/" className="flex items-center gap-2 text-ink">
            <span
              aria-hidden="true"
              className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-sm font-bold text-white"
            >
              M
            </span>
            <span className="text-base font-semibold tracking-tight">MediDesk AI</span>
            {me && (
              <span className="hidden text-sm text-ink-muted sm:inline">· {me.clinic.name}</span>
            )}
          </NavLink>
          {me && (
            <div className="flex items-center gap-3 text-sm">
              <span className="text-ink-muted">
                {me.full_name}
                <span className="sr-only"> is signed in</span>
              </span>
              <button
                type="button"
                onClick={() => void onSignOut()}
                className="rounded-md border border-border px-3 py-1.5 font-medium hover:bg-surface"
              >
                Sign out
              </button>
            </div>
          )}
        </div>
        {/* `relative` keeps the badges' screen-reader text inside the scroll area (no page-wide
            horizontal scroll on phones, WCAG 1.4.10). */}
        <nav aria-label="Main" className="relative mx-auto max-w-7xl overflow-x-auto px-2 pb-2">
          <ul className="flex min-w-max items-center gap-1">
            {items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.to === '/'}
                  className={({ isActive }) =>
                    `inline-flex min-h-8 items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium ${
                      isActive
                        ? 'bg-brand-50 text-brand-700 underline decoration-2 underline-offset-4'
                        : 'text-ink-muted hover:text-ink'
                    }`
                  }
                >
                  {item.label}
                  {item.badge === 'messages' && unreadMessages > 0 && (
                    <span className="rounded-full bg-brand-600 px-1.5 text-xs font-semibold text-white">
                      {unreadMessages}
                      <span className="sr-only"> unread messages</span>
                    </span>
                  )}
                  {item.badge === 'alerts' && alerts && alerts.open > 0 && (
                    <span className="rounded-full bg-danger-fg px-1.5 text-xs font-semibold text-white">
                      {alerts.open}
                      <span className="sr-only"> open alerts</span>
                    </span>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 outline-none"
      >
        <Outlet />
      </main>
      <footer data-app-chrome="" className="border-t border-border px-4 py-4 text-center text-xs text-ink-muted">
        MediDesk AI is an intake and documentation assistant. It does not diagnose, prescribe or
        decide treatment; a qualified clinician makes all clinical decisions.
      </footer>
    </div>
  )
}
