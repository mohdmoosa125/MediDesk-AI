import { lazy, Suspense, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppShell } from '../components/AppShell'
import { RequireAuth } from '../components/RequireAuth'
import { AuthProvider } from '../features/auth/AuthContext'
import { useAuth } from '../features/auth/auth'
import type { Role } from '../features/auth/auth'
import { ChangePasswordPage } from '../features/auth/ChangePasswordPage'
import { LoginPage } from '../features/auth/LoginPage'
import { KioskPage } from '../features/intake/KioskPage'
import { PhoneIntakePage } from '../features/intake/PhoneIntakePage'
import { useDocumentTitle } from '../components/useDocumentTitle'
import { healthApi } from '../lib/api'

// Staff pages load on demand: patient screens (kiosk, phone) stay small and fast.
const FacilityPage = lazy(() => import('../features/admin/FacilityPage').then((m) => ({ default: m.FacilityPage })))
const QuestionnairesPage = lazy(() => import('../features/admin/QuestionnairesPage').then((m) => ({ default: m.QuestionnairesPage })))
const SafetyRulesPage = lazy(() => import('../features/admin/SafetyRulesPage').then((m) => ({ default: m.SafetyRulesPage })))
const TestCataloguePage = lazy(() => import('../features/admin/TestCataloguePage').then((m) => ({ default: m.TestCataloguePage })))
const UsersPage = lazy(() => import('../features/admin/UsersPage').then((m) => ({ default: m.UsersPage })))
const AlertsPage = lazy(() => import('../features/alerts/AlertsPage').then((m) => ({ default: m.AlertsPage })))
const AuditPage = lazy(() => import('../features/audit/AuditPage').then((m) => ({ default: m.AuditPage })))
const DashboardPage = lazy(() => import('../features/dashboard/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const EncounterPage = lazy(() => import('../features/encounters/EncounterPage').then((m) => ({ default: m.EncounterPage })))
const QueuePage = lazy(() => import('../features/encounters/QueuePage').then((m) => ({ default: m.QueuePage })))
const StaffIntakePage = lazy(() => import('../features/intake/StaffIntakePage').then((m) => ({ default: m.StaffIntakePage })))
const PatientProfilePage = lazy(() => import('../features/patients/PatientProfilePage').then((m) => ({ default: m.PatientProfilePage })))
const PatientsPage = lazy(() => import('../features/patients/PatientsPage').then((m) => ({ default: m.PatientsPage })))
const ReviewPage = lazy(() => import('../features/review/ReviewPage').then((m) => ({ default: m.ReviewPage })))
const ReviewQueuePage = lazy(() => import('../features/review/ReviewQueuePage').then((m) => ({ default: m.ReviewQueuePage })))
const MessagesPage = lazy(() => import('../features/messages/MessagesPage').then((m) => ({ default: m.MessagesPage })))
const SecurityPage = lazy(() => import('../features/auth/SecurityPage').then((m) => ({ default: m.SecurityPage })))
const StatusPage = lazy(() => import('../features/status/StatusPage').then((m) => ({ default: m.StatusPage })))

const STAFF: Role[] = ['facility_admin', 'registration_staff', 'clinician']

/**
 * Home: the dashboard for staff roles. A Technical Admin has no patient pages, so they go to
 * System status instead of a "no access" screen.
 */
function HomeRoute() {
  const { me } = useAuth()
  const roles = me?.roles ?? []
  if (me && roles.includes('technical_admin') && !roles.some((role) => STAFF.includes(role))) {
    return <Navigate to="/status" replace />
  }
  return guard(<DashboardPage />, STAFF)
}

function guard(element: ReactNode, roles?: Role[]) {
  return (
    <RequireAuth roles={roles}>
      <Suspense fallback={<p className="py-12 text-center text-ink-muted">Loading…</p>}>
        {element}
      </Suspense>
    </RequireAuth>
  )
}

export function App() {
  // Default to showing the banner: it only disappears once the API confirms demo mode is off.
  const [demoMode, setDemoMode] = useState(true)

  useEffect(() => {
    healthApi
      .liveness()
      .then((health) => setDemoMode(health.demo_mode))
      .catch(() => setDemoMode(true))
  }, [])

  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Patient-facing screens: no staff navigation, no staff session needed. */}
          <Route path="kiosk" element={<KioskPage />} />
          <Route path="i/:code" element={<PhoneIntakePage />} />

          <Route element={<AppShell demoMode={demoMode} />}>
            <Route path="login" element={<LoginPage />} />
            <Route path="change-password" element={guard(<ChangePasswordPage />)} />
            <Route index element={<HomeRoute />} />
            <Route path="patients" element={guard(<PatientsPage />, STAFF)} />
            <Route path="patients/:patientId" element={guard(<PatientProfilePage />, STAFF)} />
            <Route path="queue" element={guard(<QueuePage />, STAFF)} />
            <Route path="encounters/:encounterId" element={guard(<EncounterPage />, STAFF)} />
            <Route
              path="encounters/:encounterId/assist"
              element={guard(<StaffIntakePage />, ['registration_staff', 'clinician'])}
            />
            <Route path="review" element={guard(<ReviewQueuePage />, ['clinician'])} />
            <Route path="review/:encounterId" element={guard(<ReviewPage />, ['clinician'])} />
            <Route path="alerts" element={guard(<AlertsPage />, STAFF)} />
            <Route path="messages" element={guard(<MessagesPage />, STAFF)} />
            <Route path="account/security" element={guard(<SecurityPage />)} />
            <Route path="admin/users" element={guard(<UsersPage />, ['facility_admin'])} />
            <Route path="admin/facility" element={guard(<FacilityPage />, ['facility_admin'])} />
            <Route
              path="admin/questionnaires"
              element={guard(<QuestionnairesPage />, ['facility_admin', 'clinician'])}
            />
            <Route
              path="admin/safety-rules"
              element={guard(<SafetyRulesPage />, ['facility_admin', 'clinician'])}
            />
            <Route
              path="admin/test-catalogue"
              element={guard(<TestCataloguePage />, ['facility_admin', 'clinician'])}
            />
            <Route path="audit" element={guard(<AuditPage />, ['facility_admin', 'technical_admin'])} />
            <Route
              path="status"
              element={guard(<StatusPage />, ['facility_admin', 'technical_admin'])}
            />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}

function NotFound() {
  useDocumentTitle('Page not found')
  return (
    <div className="py-12 text-center">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <p className="mt-2 text-sm text-ink-muted">Check the address or use the navigation above.</p>
    </div>
  )
}
