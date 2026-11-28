import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import { RequireAuth } from '../../components/RequireAuth'
import { AuthContext } from './auth'
import type { AuthState } from './auth'
import { fakeAuth, makeUser } from './testing/fakeAuth'

function renderAt(path: string, state: AuthState) {
  return render(
    <AuthContext.Provider value={fakeAuth(state)}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="login" element={<p>Login page</p>} />
          <Route
            path="/"
            element={
              <RequireAuth roles={['clinician']}>
                <p>Dashboard home</p>
              </RequireAuth>
            }
          />
          <Route
            path="review"
            element={
              <RequireAuth roles={['clinician']}>
                <p>Review queue</p>
              </RequireAuth>
            }
          />
          <Route
            path="change-password"
            element={
              <RequireAuth>
                <p>Change password page</p>
              </RequireAuth>
            }
          />
          <Route
            path="account/security"
            element={
              <RequireAuth>
                <p>Security page</p>
              </RequireAuth>
            }
          />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('RequireAuth — two-step sign-in', () => {
  it('sends a session waiting for its code back to the code step', () => {
    renderAt('/review', { status: 'mfa_pending', me: makeUser({ enabled: true, pending: true }) })
    expect(screen.getByText('Login page')).toBeInTheDocument()
    expect(screen.queryByText('Review queue')).not.toBeInTheDocument()
  })

  it('sends users who must set up two-step sign-in to My security', () => {
    renderAt('/review', { status: 'signed_in', me: makeUser({ enrollment_required: true }) })
    expect(screen.getByText('Security page')).toBeInTheDocument()
    expect(screen.queryByText('Review queue')).not.toBeInTheDocument()
  })

  it('allows only the security page while set-up is required', () => {
    renderAt('/account/security', {
      status: 'signed_in',
      me: makeUser({ enrollment_required: true }),
    })
    expect(screen.getByText('Security page')).toBeInTheDocument()
  })

  it('a temporary password is changed first, then set-up follows', () => {
    renderAt('/', {
      status: 'signed_in',
      me: makeUser({ enrollment_required: true }, { must_change_password: true }),
    })
    expect(screen.getByText('Change password page')).toBeInTheDocument()
  })

  it('lets fully signed-in users through', () => {
    renderAt('/review', { status: 'signed_in', me: makeUser({ enabled: true }) })
    expect(screen.getByText('Review queue')).toBeInTheDocument()
  })

  it('treats a user without MFA fields (older API) as MFA off', () => {
    const me = makeUser()
    delete me.mfa
    renderAt('/review', { status: 'signed_in', me })
    expect(screen.getByText('Review queue')).toBeInTheDocument()
  })
})
