/** Accessibility regressions for shared staff components (A11Y work package, WCAG 2.2 AA). */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { PageHeader, TableScroll } from '../components/ui'
import { LanguageLabel } from '../features/admin/LanguageLabel'

describe('PageHeader', () => {
  it('sets a descriptive tab title (WCAG 2.4.2) and restores it afterwards', () => {
    document.title = 'MediDesk AI'
    const view = render(<PageHeader title="OPD Queue" />)
    expect(document.title).toBe('OPD Queue · MediDesk AI')
    view.unmount()
    expect(document.title).toBe('MediDesk AI')
  })

  it('uses documentTitle instead of a visible title with patient details', () => {
    render(<PageHeader title="Token GM-001 · Asha Verma" documentTitle="Visit GM-001" />)
    expect(document.title).toBe('Visit GM-001 · MediDesk AI')
    expect(document.title).not.toContain('Asha')
  })
})

describe('TableScroll', () => {
  it('is a named region that keyboard users can focus to scroll', async () => {
    const user = userEvent.setup()
    render(
      <TableScroll label="OPD visits">
        <table>
          <tbody>
            <tr>
              <td>GM-001</td>
            </tr>
          </tbody>
        </table>
      </TableScroll>,
    )
    const region = screen.getByRole('region', { name: 'OPD visits' })
    await user.tab()
    expect(region).toHaveFocus()
  })
})

describe('LanguageLabel', () => {
  it('marks a language name in its own script with its language (WCAG 3.1.2)', () => {
    render(
      <p>
        <LanguageLabel code="hi" />
      </p>,
    )
    expect(screen.getByText('हिन्दी')).toHaveAttribute('lang', 'hi')
    expect(screen.getByText(/\(Hindi\)/)).toBeInTheDocument()
  })

  it('leaves English as plain text', () => {
    const { container } = render(
      <p>
        <LanguageLabel code="en" />
      </p>,
    )
    expect(container.querySelector('[lang]')).toBeNull()
    expect(container).toHaveTextContent('English')
  })
})
