import { ApiError, errorMessage } from '../../../lib/api'

export interface ErrorView {
  title: string
  message: string
  requestId?: string
  forbidden: boolean
  status?: number
}

/** Plain-language description of any error, with a friendly message for 403. */
export function describeError(error: unknown, action = 'do this'): ErrorView {
  if (error instanceof ApiError) {
    if (error.status === 403) {
      return {
        title: 'You do not have access',
        message: `Your account is not allowed to ${action}. Ask your Facility Admin if you need access.`,
        requestId: error.requestId,
        forbidden: true,
        status: 403,
      }
    }
    if (error.status === 404) {
      return {
        title: 'Not found',
        message: 'This record was not found. It may have been removed, or the link is wrong.',
        requestId: error.requestId,
        forbidden: false,
        status: 404,
      }
    }
    const title =
      error.status === 409
        ? 'Could not complete this'
        : error.status === 422
          ? 'Please check the details'
          : 'Something went wrong'
    return {
      title,
      message: error.message,
      requestId: error.requestId,
      forbidden: false,
      status: error.status,
    }
  }
  return { title: 'Something went wrong', message: errorMessage(error), forbidden: false }
}

export function errorCode(error: unknown): string | undefined {
  return error instanceof ApiError ? error.code : undefined
}

export function errorStatus(error: unknown): number | undefined {
  return error instanceof ApiError ? error.status : undefined
}

/** 422 field errors keyed by the last part of the field path ("body.full_name" → "full_name"). */
export function fieldErrors(error: unknown): Record<string, string> {
  const result: Record<string, string> = {}
  if (!(error instanceof ApiError) || error.status !== 422 || !error.details) return result
  for (const detail of error.details) {
    if (typeof detail.field === 'string' && typeof detail.message === 'string') {
      const name = detail.field.split('.').pop() ?? detail.field
      result[name] ??= detail.message
    }
  }
  return result
}

/** Messages from error details (e.g. questionnaire validation problems). */
export function detailMessages(error: unknown): string[] {
  if (!(error instanceof ApiError) || !error.details) return []
  return error.details
    .map((detail) => (typeof detail.message === 'string' ? detail.message : null))
    .filter((message): message is string => !!message)
}
