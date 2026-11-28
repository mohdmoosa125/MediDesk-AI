import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import { RequireAuth } from '../../components/RequireAuth'
import { AuthProvider } from './AuthContext'
import { LoginPage } from './LoginPage'
import { apiError, json, makeUser, mockFetch } from './testing/fakeAuth'

const ACCOUNTS = {
  facility: 'Demo City Hospital (synthetic)',
  visit_birth_year: 1985,
  items: [
    { username: 'doctor.demo', full_name: 'Dr. Meera (demo)', roles: ['clinician'], permissions: [] },
  ],
}

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <AuthProvider>
        <Routes>
          <Route path="login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <p>Dashboard home</p>
              </RequireAuth>
            }
          />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Demo quick access on the sign-in page', () => {
  it('opens a demo account with one click, without a password', async () => {
    let signedIn = false
    const { callsTo } = mockFetch((method, path, body) => {
      if (method === 'GET' && path === '/auth/me')
        return signedIn ? json(200, makeUser()) : apiError(401, 'not_authenticated', 'Sign in.')
      if (method === 'GET' && path === '/demo/accounts') return json(200, ACCOUNTS)
      if (method === 'POST' && path === '/demo/sign-in') {
        expect(body).toEqual({ username: 'doctor.demo' })
        signedIn = true
        return json(200, makeUser())
      }
      if (method === 'GET' && path.startsWith('/alerts')) return json(200, { open: 0, responders_online: 1 })
      return apiError(404, 'not_found', 'Not found.')
    })
    const user = userEvent.setup()
    renderLogin()

    await user.click(await screen.findByRole('button', { name: /Dr\. Meera \(demo\)/ }))
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
    expect(callsTo('/demo/sign-in')).toHaveLength(1)
    expect(callsTo('/auth/login')).toHaveLength(0)
  })

  it('sends a Technical Admin to System status, not to a no-access dashboard', async () => {
    let signedIn = false
    const tech = makeUser({}, { username: 'tech.demo', roles: ['technical_admin'] })
    mockFetch((method, path) => {
      if (method === 'GET' && path === '/auth/me')
        return signedIn ? json(200, tech) : apiError(401, 'not_authenticated', 'Sign in.')
      if (method === 'GET' && path === '/demo/accounts')
        return json(200, {
          ...ACCOUNTS,
          items: [{ username: 'tech.demo', full_name: 'Tech Support (demo)', roles: ['technical_admin'], permissions: [] }],
        })
      if (method === 'POST' && path === '/demo/sign-in') {
        signedIn = true
        return json(200, tech)
      }
      return apiError(404, 'not_found', 'Not found.')
    })
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider>
          <Routes>
            <Route path="login" element={<LoginPage />} />
            <Route path="status" element={<p>System status page</p>} />
            <Route path="/" element={<p>Dashboard home</p>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    await user.click(await screen.findByRole('button', { name: /Tech Support \(demo\)/ }))
    expect(await screen.findByText('System status page')).toBeInTheDocument()
  })

  it('shows nothing when the server has no demo access (real installation)', async () => {
    mockFetch((method, path) => {
      if (method === 'GET' && path === '/auth/me') return apiError(401, 'not_authenticated', 'Sign in.')
      return apiError(404, 'not_found', 'Not found.')
    })
    renderLogin()
    expect(await screen.findByLabelText(/Username/)).toBeInTheDocument()
    expect(screen.queryByText(/open without a password/i)).not.toBeInTheDocument()
  })
})
