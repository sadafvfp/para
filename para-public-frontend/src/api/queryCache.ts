/**
 * In-memory GET cache with:
 * - In-flight deduplication (even for uncached/live queries)
 * - Bounded LRU eviction
 * - Response-aware caching so empty, all-null gap-filled, or active/recent history
 *   ranges are never cached stale.
 */

export type ApiCachePolicy = 'default' | 'reload' | 'no-store'

type CacheEntry = {
  expiresAt: number
  data: unknown
}

const MAX_CACHE_ENTRIES = 160

const cache = new Map<string, CacheEntry>()
const inflight = new Map<string, Promise<unknown>>()

const TTL_MS = {
  latest: 45 * 1000,
  categoryCounts: 60 * 1000,
  accessibleStations: 2 * 60 * 1000,
  stationDetail: 45 * 1000,
  historyCompleted: 3 * 60 * 1000,
} as const

const HISTORY_IMMUTABLE_BUFFER_MS = {
  online: 60 * 60 * 1000,
  hourly: 3 * 60 * 60 * 1000,
  daily: 26 * 60 * 60 * 1000,
} as const

const HISTORY_META_KEYS = new Set(['persian_datetime', 'main_pollutant'])

function normalizeGetPath(path: string): string {
  const withoutOrigin = path.replace(/^https?:\/\/[^/]+/i, '')
  return withoutOrigin.startsWith('/') ? withoutOrigin : `/${withoutOrigin}`
}

function parseQueryEndDateMs(normalizedPath: string): number | null {
  const qIndex = normalizedPath.indexOf('?')
  if (qIndex === -1) {
    return null
  }
  const params = new URLSearchParams(normalizedPath.slice(qIndex + 1))
  const raw = params.get('end_date')?.trim()
  if (!raw) {
    return null
  }
  const isoCandidate = raw.includes('T') ? raw : raw.replace(' ', 'T')
  const parsed = Date.parse(isoCandidate)
  return Number.isNaN(parsed) ? null : parsed
}

function historyImmutableBufferMs(normalizedPath: string): number {
  if (normalizedPath.includes('/online/')) {
    return HISTORY_IMMUTABLE_BUFFER_MS.online
  }
  if (
    normalizedPath.includes('/daily/') ||
    normalizedPath.includes('/daytime/') ||
    normalizedPath.includes('/nighttime/')
  ) {
    return HISTORY_IMMUTABLE_BUFFER_MS.daily
  }
  return HISTORY_IMMUTABLE_BUFFER_MS.hourly
}

function isRowNonEmpty(row: unknown): boolean {
  if (!row || typeof row !== 'object') {
    return false
  }
  for (const [key, value] of Object.entries(row as Record<string, unknown>)) {
    if (HISTORY_META_KEYS.has(key)) {
      continue
    }
    if (value !== null && value !== undefined && value !== '') {
      return true
    }
  }
  return false
}

export function shouldCacheResponse(path: string, data: unknown): boolean {
  const normalized = normalizeGetPath(path)
  if (normalized.startsWith('/kwz/history/')) {
    const rows =
      data && typeof data === 'object' && Array.isArray((data as { results?: unknown }).results)
        ? (data as { results: unknown[] }).results
        : null
    if (!rows || rows.length === 0) {
      return false
    }
    return rows.some(isRowNonEmpty)
  }
  return true
}

export function getCacheKey(method: string, path: string): string | null {
  if (method !== 'GET') {
    return null
  }
  return `GET ${normalizeGetPath(path)}`
}

export function getCacheTtlMs(path: string): number | null {
  const normalized = normalizeGetPath(path)
  if (normalized.startsWith('/kwz/stations/counts')) {
    return TTL_MS.categoryCounts
  }
  if (normalized.startsWith('/kwz/stations/accessible')) {
    return TTL_MS.accessibleStations
  }
  if (normalized.startsWith('/kwz/station/')) {
    return TTL_MS.stationDetail
  }
  if (
    normalized.startsWith('/kwz/air/') ||
    normalized.startsWith('/kwz/sound/') ||
    normalized.startsWith('/kwz/stack/') ||
    normalized.startsWith('/kwz/weather/') ||
    normalized.startsWith('/kwz/water/')
  ) {
    return TTL_MS.latest
  }
  if (normalized.startsWith('/kwz/history/')) {
    const endMs = parseQueryEndDateMs(normalized)
    if (endMs == null) {
      return null
    }
    const bufferMs = historyImmutableBufferMs(normalized)
    if (endMs > Date.now() - bufferMs) {
      return null
    }
    return TTL_MS.historyCompleted
  }
  return null
}

function setBoundedCacheEntry(cacheKey: string, entry: CacheEntry): void {
  if (cache.has(cacheKey)) {
    cache.delete(cacheKey)
  }
  const now = Date.now()
  if (cache.size >= MAX_CACHE_ENTRIES) {
    for (const [key, item] of cache.entries()) {
      if (item.expiresAt <= now) {
        cache.delete(key)
      }
    }
  }
  while (cache.size >= MAX_CACHE_ENTRIES) {
    const oldestKey = cache.keys().next().value
    if (oldestKey === undefined) {
      break
    }
    cache.delete(oldestKey)
  }
  cache.set(cacheKey, entry)
}

export function clearApiCache(): void {
  cache.clear()
  inflight.clear()
}

export function invalidateApiCacheByPrefix(pathPrefix: string): void {
  const normalizedPrefix = normalizeGetPath(pathPrefix)
  for (const key of cache.keys()) {
    if (key.slice(4).startsWith(normalizedPrefix)) {
      cache.delete(key)
    }
  }
  for (const key of inflight.keys()) {
    if (key.slice(4).startsWith(normalizedPrefix)) {
      inflight.delete(key)
    }
  }
}

export async function cachedGet<T>(
  cacheKey: string,
  ttlMs: number | null,
  policy: ApiCachePolicy,
  fetcher: () => Promise<T>,
  shouldStore?: (data: T) => boolean,
): Promise<T> {
  const useStore = policy !== 'no-store' && ttlMs != null && ttlMs > 0

  if (useStore && policy !== 'reload') {
    const hit = cache.get(cacheKey)
    if (hit && hit.expiresAt > Date.now()) {
      cache.delete(cacheKey)
      cache.set(cacheKey, hit)
      return hit.data as T
    }
    if (hit) {
      cache.delete(cacheKey)
    }
  }

  const pending = inflight.get(cacheKey)
  if (pending && policy !== 'reload') {
    return pending as Promise<T>
  }

  let request: Promise<T> | undefined
  request = (async () => {
    try {
      const data = await fetcher()
      if (useStore && (!shouldStore || shouldStore(data))) {
        setBoundedCacheEntry(cacheKey, { data, expiresAt: Date.now() + ttlMs })
      } else {
        cache.delete(cacheKey)
      }
      return data
    } finally {
      if (inflight.get(cacheKey) === request) {
        inflight.delete(cacheKey)
      }
    }
  })()

  inflight.set(cacheKey, request)
  return request
}
