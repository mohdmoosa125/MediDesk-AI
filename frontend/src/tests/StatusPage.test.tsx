import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { StatusPage } from '../features/status/StatusPage'

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'req-test-1234' },
  })
}

const healthy = { status: 'ok', service: 'MediDesk AI', version: '0.1.0', demo_mode: true }

describe('StatusPage', () => {
  it('shows API, database and demo-mode status when everything is up', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/health/ready')) {
        return jsonResponse(200, { status: 'ready', checks: { database: 'ok' } })
      }
      return jsonResponse(200, healthy)
    })

    render(<StatusPage />)

    expect(await screen.findByText('Running')).toBeInTheDocument()
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByText('Demo')).toBeInTheDocument()
  })

  it('reports an unavailable database without treating it as a page error', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/health/ready')) {
        return jsonResponse(503, { status: 'not_ready', checks: { database: 'unavailable' } })
      }
      return jsonResponse(200, healthy)
    })

    render(<StatusPage />)

    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows a retry button when the server cannot be reached, and retries', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockImplementation(async (input) => {
        const url = String(input)
        if (url.endsWith('/health/ready')) {
          return jsonResponse(200, { status: 'ready', checks: { database: 'ok' } })
        }
        return jsonResponse(200, healthy)
      })

    render(<StatusPage />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not reach the server')

    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByText('Running')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('shows the request reference for server-side errors', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(500, {
        error: { code: 'internal_error', message: 'Something went wrong.', request_id: 'abc12345' },
      }),
    )

    render(<StatusPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: abc12345')
  })
})
