import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, inBackground } from '../lib/api'

function mockFetch() {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ total: 0 }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function headersOf(call: unknown[]): Record<string, string> {
  return (call[1] as RequestInit).headers as Record<string, string>
}

describe('background (polling) requests', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('marks requests started inside inBackground so they do not count as activity', async () => {
    const fetchMock = mockFetch()
    await inBackground(() => api.get('/messages/unread'))
    expect(headersOf(fetchMock.mock.calls[0])['X-Background-Request']).toBe('1')
  })

  it('leaves ordinary user requests unmarked', async () => {
    const fetchMock = mockFetch()
    await api.get('/messages/unread')
    expect(headersOf(fetchMock.mock.calls[0])['X-Background-Request']).toBeUndefined()
  })

  it('supports the explicit background option', async () => {
    const fetchMock = mockFetch()
    await api.post('/encounters/x/messages/read', undefined, { background: true })
    expect(headersOf(fetchMock.mock.calls[0])['X-Background-Request']).toBe('1')
  })
})
