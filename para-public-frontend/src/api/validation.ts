/** DRF-style error payload parser for forms and query validation. */

export type FieldErrors = Record<string, string[]>

function normalizeMessages(value: unknown): string[] {
  if (typeof value === 'string') {
    return value.trim() ? [value] : []
  }
  if (Array.isArray(value)) {
    return value.flatMap((item) => normalizeMessages(item))
  }
  return []
}

export function parseFieldErrors(body: unknown): FieldErrors {
  if (!body || typeof body !== 'object') {
    return {}
  }
  const out: FieldErrors = {}
  for (const [key, value] of Object.entries(body as Record<string, unknown>)) {
    if (key === 'detail' || key === 'login_rate_limit' || key === 'retry_after_seconds' || key === 'rate_limited_by') {
      continue
    }
    const messages = normalizeMessages(value)
    if (messages.length > 0) {
      out[key] = messages
    }
  }
  return out
}

export function firstFieldError(errors: FieldErrors, field: string): string | null {
  return errors[field]?.[0] ?? null
}

export function hasFieldError(errors: FieldErrors, field: string): boolean {
  return Boolean(errors[field]?.length)
}

export function fieldInvalidAttr(errors: FieldErrors, field: string): true | undefined {
  return hasFieldError(errors, field) ? true : undefined
}

export function extractErrorDetail(body: unknown): string | null {
  if (!body || typeof body !== 'object') {
    return null
  }
  const record = body as Record<string, unknown>
  const fromDetail = normalizeMessages(record.detail)
  if (fromDetail.length > 0) {
    return fromDetail.join(' ')
  }
  const fromNonField = normalizeMessages(record.non_field_errors)
  if (fromNonField.length > 0) {
    return fromNonField.join(' ')
  }
  return null
}
