/** Focus moves to the main region after an in-app page change (WCAG 2.4.3). */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Link, Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import { useFocusMainOnNavigate } from '../components/useFocusMainOnNavigate'

function Shell({ autofocusSearch = false }: { autofocusSearch?: boolean }) {
  useFocusMainOnNavigate()
  return (
    <>
      <nav>
        <Link to="/queue">Queue</Link>
        <Link to="/patients?q=asha">Filter</Link>
      </nav>
      <main id="main-content" tabIndex={-1}>
        <Routes>
          <Route path="/patients" element={<h1>Patients</h1>} />
          <Route
            path="/queue"
            element={
              <>
                <h1>Queue</h1>
                {autofocusSearch && <input aria-label="Search" autoFocus />}
              </>
            }
          />
        </Routes>
      </main>
    </>
  )
}

describe('useFocusMainOnNavigate', () => {
  it('leaves focus alone on the first render', () => {
    render(
      <MemoryRouter initialEntries={['/patients']}>
        <Shell />
      </MemoryRouter>,
    )
    expect(document.getElementById('main-content')).not.toHaveFocus()
  })

  it("focuses the new page's heading after a page change, without making it a Tab stop", async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/patients']}>
        <Shell />
      </MemoryRouter>,
    )
    await user.click(screen.getByRole('link', { name: 'Queue' }))
    const heading = screen.getByRole('heading', { name: 'Queue' })
    expect(heading).toHaveFocus()
    expect(heading).toHaveAttribute('tabindex', '-1')
  })

  it('does not move focus when only the query string changes', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/patients']}>
        <Shell />
      </MemoryRouter>,
    )
    const link = screen.getByRole('link', { name: 'Filter' })
    await user.click(link)
    expect(link).toHaveFocus()
  })

  it('keeps focus that the new page already placed inside main', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/patients']}>
        <Shell autofocusSearch />
      </MemoryRouter>,
    )
    await user.click(screen.getByRole('link', { name: 'Queue' }))
    expect(screen.getByRole('textbox', { name: 'Search' })).toHaveFocus()
  })
})
