import type { AuthMeResponse, LoginResponse } from '../domain/types'
import { parseContentDispositionFilename, triggerBlobDownload } from '../utils/format'
import {
  cachedGet,
  clearApiCache,
  getCacheKey,
  getCacheTtlMs,
  shouldCacheResponse,
  type ApiCachePolicy,
} from './queryCache'
import { extractErrorDetail } from './validation'

export { clearApiCache, invalidateApiCacheByPrefix } from './queryCache'

const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '')
const CSRF_COOKIE_NAME = import.meta.env.VITE_CSRF_COOKIE_NAME ?? 'public_csrftoken'
const CSRF_HEADER_NAME = import.meta.env.VITE_CSRF_HEADER_NAME ?? 'X-CSRFToken'

export type ApiErrorKind =
  | 'network'
  | 'unauthorized'
  | 'forbidden'
  | 'csrf'
  | 'not_found'
  | 'rate_limit'
  | 'http'

export class ApiError extends Error {
  kind: ApiErrorKind
  status: number
  body: unknown

  constructor(kind: ApiErrorKind, message: string, status = 0, body: unknown = null) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
    this.body = body
  }
}

function readCookie(name: string): string | null {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${escaped}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : null
}

export function joinApiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE}${normalized}`
}

export function apiFetchCredentials(): RequestCredentials {
  return API_BASE ? 'include' : 'same-origin'
}

let memoryCsrfToken: string | null = null

type SessionExpiredListener = () => void
const sessionExpiredListeners = new Set<SessionExpiredListener>()

export function subscribeSessionExpired(listener: SessionExpiredListener): () => void {
  sessionExpiredListeners.add(listener)
  return () => {
    sessionExpiredListeners.delete(listener)
  }
}

export function clearClientAuthState(): void {
  clearApiCache()
  memoryCsrfToken = null
}

function notifySessionExpired(): void {
  for (const listener of sessionExpiredListeners) {
    try {
      listener()
    } catch {
      // Do not suppress throwing ApiError
    }
  }
}

function resolveCsrfToken(): string | null {
  if (memoryCsrfToken) {
    return memoryCsrfToken
  }
  return readCookie(CSRF_COOKIE_NAME)
}

/**
 * DRF SessionAuthentication coerces unauthenticated 401 -> 403 Forbidden.
 * Inspect `detail` to reliably separate unauthenticated / expired session
 * from CSRF failure or genuine station permission denial.
 */
function classify403(body: unknown, contentType: string | null): ApiErrorKind {
  const detail = extractErrorDetail(body) ?? ''
  if (/csrf/i.test(detail)) {
    return 'csrf'
  }
  // Django middleware CSRF failure returns HTML 403
  if (!body && contentType?.includes('text/html')) {
    return 'csrf'
  }
  if (
    /authentication credentials were not provided|authentication is required/i.test(detail)
  ) {
    return 'unauthorized'
  }
  return 'forbidden'
}

export async function ensureCsrfCookie(): Promise<string> {
  let response: Response
  try {
    response = await fetch(joinApiUrl('/auth/csrf/'), {
      method: 'GET',
      credentials: apiFetchCredentials(),
      headers: { Accept: 'application/json' },
    })
  } catch {
    throw new ApiError('network', 'Network error while fetching CSRF token.')
  }

  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null
  }

  if (
    data &&
    typeof data === 'object' &&
    'csrfToken' in data &&
    typeof (data as { csrfToken: unknown }).csrfToken === 'string'
  ) {
    memoryCsrfToken = (data as { csrfToken: string }).csrfToken
  } else {
    const cookieVal = readCookie(CSRF_COOKIE_NAME)
    if (cookieVal) {
      memoryCsrfToken = cookieVal
    }
  }

  if (!response.ok || !memoryCsrfToken) {
    throw new ApiError(
      'http',
      'Failed to obtain CSRF token from public API.',
      response.status,
      data,
    )
  }

  return memoryCsrfToken
}

export type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  cache?: ApiCachePolicy
  signal?: AbortSignal
  /** Set true on endpoints where unauthenticated 403 should notify session expiry. */
  notifyOnUnauthorized?: boolean
}

async function performFetch<T>(
  path: string,
  method: string,
  headers: Record<string, string>,
  body: string | undefined,
  options: { signal?: AbortSignal; notifyOnUnauthorized?: boolean },
): Promise<T> {
  let response: Response
  try {
    response = await fetch(joinApiUrl(path), {
      method,
      headers,
      body,
      credentials: apiFetchCredentials(),
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiError('network', 'Unable to connect to the server.')
  }

  const contentType = response.headers.get('content-type')
  const isJson = contentType?.includes('application/json') ?? false

  let data: unknown = null
  if (isJson && response.status !== 204) {
    try {
      data = await response.json()
    } catch {
      data = null
    }
  }

  if (response.status === 401) {
    if (options.notifyOnUnauthorized !== false && !path.startsWith('/auth/login')) {
      notifySessionExpired()
    }
    throw new ApiError(
      'unauthorized',
      extractErrorDetail(data) ?? 'Authentication required.',
      401,
      data,
    )
  }

  if (response.status === 403) {
    const kind = classify403(data, contentType)
    if (kind === 'unauthorized' && options.notifyOnUnauthorized !== false) {
      notifySessionExpired()
    }
    throw new ApiError(
      kind,
      extractErrorDetail(data) ?? (kind === 'csrf' ? 'CSRF verification failed.' : 'Access denied.'),
      403,
      data,
    )
  }

  if (response.status === 404) {
    throw new ApiError('not_found', extractErrorDetail(data) ?? 'Not found.', 404, data)
  }

  if (response.status === 429) {
    throw new ApiError('rate_limit', extractErrorDetail(data) ?? 'Too many requests.', 429, data)
  }

  if (!response.ok) {
    throw new ApiError(
      'http',
      extractErrorDetail(data) ?? `Request failed (${response.status}).`,
      response.status,
      data,
    )
  }

  if (response.status === 204) {
    return undefined as T
  }

  return data as T
}

export async function apiRequest<T = unknown>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers: Record<string, string> = {
    Accept: 'application/json',
  }

  let serializedBody: string | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    serializedBody = JSON.stringify(options.body)
  }

  const isUnsafe = method === 'POST' || method === 'PUT' || method === 'DELETE'
  if (isUnsafe) {
    let token = resolveCsrfToken()
    if (!token) {
      token = await ensureCsrfCookie()
    }
    headers[CSRF_HEADER_NAME] = token
  }

  const cacheKey = getCacheKey(method, path)
  const cachePolicy = options.cache ?? 'default'

  if (cacheKey && !options.signal) {
    const ttlMs = cachePolicy === 'no-store' ? null : getCacheTtlMs(path)
    if (cachePolicy === 'default' && ttlMs == null) {
      return cachedGet(cacheKey, null, 'no-store', () =>
        performFetch<T>(path, method, headers, serializedBody, options),
      )
    }
    return cachedGet(
      cacheKey,
      ttlMs,
      cachePolicy,
      () => performFetch<T>(path, method, headers, serializedBody, options),
      (data) => shouldCacheResponse(path, data),
    )
  }

  return performFetch<T>(path, method, headers, serializedBody, options)
}

/**
 * Authenticated Excel export via FastXLSXRenderer.
 * CRITICAL: Must send `Accept: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, *\/*`
 * (sending `Accept: application/json` returns 406 Not Acceptable).
 */
export async function downloadExcelFile(
  path: string,
  fallbackFilename: string,
): Promise<{ empty: boolean; filename: string }> {
  let response: Response
  try {
    response = await fetch(joinApiUrl(path), {
      method: 'GET',
      credentials: apiFetchCredentials(),
      headers: {
        Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, */*',
      },
    })
  } catch {
    throw new ApiError('network', 'Unable to connect to the server.')
  }

  const contentType = response.headers.get('content-type')

  if (!response.ok) {
    let data: unknown = null
    if (contentType?.includes('application/json')) {
      try {
        data = await response.json()
      } catch {
        data = null
      }
    }
    if (response.status === 401) {
      notifySessionExpired()
      throw new ApiError('unauthorized', extractErrorDetail(data) ?? 'Authentication required.', 401, data)
    }
    if (response.status === 403) {
      const kind = classify403(data, contentType)
      if (kind === 'unauthorized') {
        notifySessionExpired()
      }
      throw new ApiError(kind, extractErrorDetail(data) ?? 'Access denied.', 403, data)
    }
    if (response.status === 404) {
      throw new ApiError('not_found', extractErrorDetail(data) ?? 'Not found.', 404, data)
    }
    throw new ApiError(
      'http',
      extractErrorDetail(data) ?? `Excel export failed (${response.status}).`,
      response.status,
      data,
    )
  }

  const blob = await response.blob()
  const filename = parseContentDispositionFilename(
    response.headers.get('content-disposition'),
    fallbackFilename,
  )

  if (blob.size === 0) {
    return { empty: true, filename }
  }

  triggerBlobDownload(blob, filename)
  return { empty: false, filename }
}

export async function fetchAuthSession(): Promise<AuthMeResponse> {
  return apiRequest<AuthMeResponse>('/auth/me/', {
    cache: 'no-store',
    notifyOnUnauthorized: false,
  })
}

export async function loginWithCredentials(
  username: string,
  password: string,
): Promise<LoginResponse> {
  await ensureCsrfCookie()
  const payload = username.includes('@')
    ? { email: username.trim(), password }
    : { username: username.trim(), password }
  return apiRequest<LoginResponse>('/auth/login/', {
    method: 'POST',
    body: payload,
    notifyOnUnauthorized: false,
  })
}

export async function logoutSession(): Promise<void> {
  try {
    await ensureCsrfCookie()
  } catch {
    // Proceed best-effort even if csrf endpoint had an issue
  }
  await apiRequest('/auth/logout/', {
    method: 'POST',
    notifyOnUnauthorized: false,
  })
}
