/** Typed API client. All backend calls go through here so errors look the same everywhere. */

export const API_PREFIX = '/api/v1'

/** Field errors (422) or structured details such as duplicate-patient candidates (409). */
export type ApiErrorDetail = { field?: string; message?: string } & Record<string, unknown>

export interface ApiErrorBody {
  error: {
    code: string
    message: string
    request_id: string
    details?: ApiErrorDetail[]
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: ApiErrorDetail[]

  constructor(
    status: number,
    code: string,
    message: string,
    requestId?: string,
    details?: ApiErrorDetail[],
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
  }
}

/** Thrown when the server could not be reached at all (offline, backend down). */
export class NetworkError extends Error {
  constructor() {
    super('Could not reach the server. Check your connection and try again.')
    this.name = 'NetworkError'
  }
}

/** Fired when a staff request comes back 401 so the app can return to sign-in. */
export const UNAUTHORIZED_EVENT = 'medidesk:unauthorized'

/** Fired when the server says the user must set up two-step sign-in first (403). The value
 * matches MFA_ENROLLMENT_EVENT in features/auth/auth.ts. */
export const MFA_ENROLLMENT_REQUIRED_EVENT = 'medidesk:mfa-enrollment-required'

/** CSRF defence: the API refuses unsafe requests without this header. */
const CSRF_HEADERS = { 'X-Requested-With': 'medidesk' }

export interface ApiOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  /** Do not broadcast a 401 (sign-in page, patient intake). */
  quietUnauthorized?: boolean
  /** Binary body (e.g. recorded audio) sent as-is instead of JSON; set its Content-Type. */
  rawBody?: Blob
  /** Automatic refresh (polling): must not count as user activity for the idle timeout. */
  background?: boolean
}

let backgroundDepth = 0

/** Run fn; API requests it starts synchronously are sent as background (non-activity)
 * requests, so badge/chat/status polling never keeps an unattended session alive. */
export function inBackground<T>(fn: () => T): T {
  backgroundDepth += 1
  try {
    return fn()
  } finally {
    backgroundDepth -= 1
  }
}

export async function apiFetch<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { method = 'GET', body, headers = {}, signal, quietUnauthorized, rawBody } = options
  const background: Record<string, string> =
    options.background || backgroundDepth > 0 ? { 'X-Background-Request': '1' } : {}
  const contentType: Record<string, string> =
    rawBody !== undefined
      ? { 'Content-Type': rawBody.type || 'application/octet-stream' }
      : body !== undefined
        ? { 'Content-Type': 'application/json' }
        : {}
  let response: Response
  try {
    response = await fetch(`${API_PREFIX}${path}`, {
      method,
      credentials: 'same-origin',
      signal,
      headers: {
        Accept: 'application/json',
        ...CSRF_HEADERS,
        ...contentType,
        ...background,
        ...headers,
      },
      body: rawBody ?? (body !== undefined ? JSON.stringify(body) : undefined),
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new NetworkError()
  }

  if (response.ok) {
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  }

  let errorBody: Partial<ApiErrorBody> | undefined
  try {
    errorBody = (await response.json()) as ApiErrorBody
  } catch {
    errorBody = undefined
  }
  if (response.status === 401 && !quietUnauthorized && typeof window !== 'undefined') {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
  }
  if (
    response.status === 403 &&
    errorBody?.error?.code === 'mfa_enrollment_required' &&
    typeof window !== 'undefined'
  ) {
    window.dispatchEvent(new Event(MFA_ENROLLMENT_REQUIRED_EVENT))
  }
  const requestId =
    errorBody?.error?.request_id ?? response.headers.get('X-Request-ID') ?? undefined
  throw new ApiError(
    response.status,
    errorBody?.error?.code ?? 'error',
    errorBody?.error?.message ?? 'The request failed. Please try again.',
    requestId,
    errorBody?.error?.details,
  )
}

export const api = {
  get: <T>(path: string, options: Omit<ApiOptions, 'method' | 'body'> = {}) =>
    apiFetch<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options: Omit<ApiOptions, 'method' | 'body'> = {}) =>
    apiFetch<T>(path, { ...options, method: 'POST', body: body ?? {} }),
  put: <T>(path: string, body?: unknown, options: Omit<ApiOptions, 'method' | 'body'> = {}) =>
    apiFetch<T>(path, { ...options, method: 'PUT', body: body ?? {} }),
  patch: <T>(path: string, body?: unknown, options: Omit<ApiOptions, 'method' | 'body'> = {}) =>
    apiFetch<T>(path, { ...options, method: 'PATCH', body: body ?? {} }),
  /** POST a binary body (audio). Query parameters carry the metadata. */
  upload: <T>(
    path: string,
    blob: Blob,
    options: Omit<ApiOptions, 'method' | 'body' | 'rawBody'> = {},
  ) => apiFetch<T>(path, { ...options, method: 'POST', rawBody: blob }),
}

/** Plain-language message for any error thrown by the client. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof NetworkError) return error.message
  return 'Something went wrong. Please try again.'
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface HealthResponse {
  status: 'ok'
  service: string
  version: string
  demo_mode: boolean
}

export interface ReadinessResponse {
  status: 'ready' | 'not_ready'
  checks: { database: 'ok' | 'unavailable' }
}

export const healthApi = {
  liveness: () => apiFetch<HealthResponse>('/health'),
  readiness: () => apiFetch<ReadinessResponse>('/health/ready'),
}
