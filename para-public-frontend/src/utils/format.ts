/** Utilities for formatting environmental readings, station titles, slugs, and downloads. */

export function formatNumber(
  value: number | string | null | undefined,
  options: { decimals?: number; fallback?: string } = {},
): string {
  const fallback = options.fallback ?? '—'
  if (value === null || value === undefined || value === '') {
    return fallback
  }
  const num = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(num)) {
    return fallback
  }
  if (options.decimals !== undefined) {
    return num.toFixed(options.decimals)
  }
  // Backend already rounds to 2 decimals; avoid trailing `.00` noise on integers
  return Number.isInteger(num) ? String(num) : String(Math.round(num * 100) / 100)
}

export function formatValueWithUnit(
  value: number | string | null | undefined,
  unit?: string,
  decimals?: number,
): string {
  const formatted = formatNumber(value, { decimals })
  if (formatted === '—' || !unit) {
    return formatted
  }
  return `${formatted} ${unit}`
}

export function formatStationTitle(
  stationName: string | null | undefined,
  lang: 'fa' | 'en',
): string {
  const name = (stationName ?? '').trim()
  if (!name) {
    return lang === 'fa' ? 'ایستگاه نامشخص' : 'Unnamed Station'
  }
  if (lang === 'fa') {
    return /^ایستگاه/.test(name) ? name : `ایستگاه ${name}`
  }
  return name
}

export function formatLocationLabel(
  province: string | null | undefined,
  city: string | null | undefined,
): string {
  const parts = [province?.trim(), city?.trim()].filter(Boolean)
  return parts.length > 0 ? parts.join(' / ') : '—'
}

export function compareStations(
  a: { province?: string | null; city?: string | null; station_name?: string | null },
  b: { province?: string | null; city?: string | null; station_name?: string | null },
  locale: 'fa' | 'en' = 'fa',
): number {
  const loc = locale === 'fa' ? 'fa-IR' : 'en-US'
  const byProvince = (a.province ?? '').localeCompare(b.province ?? '', loc)
  if (byProvince !== 0) {
    return byProvince
  }
  const byCity = (a.city ?? '').localeCompare(b.city ?? '', loc)
  if (byCity !== 0) {
    return byCity
  }
  return (a.station_name ?? '').localeCompare(b.station_name ?? '', loc)
}

export function safeDecodeSlug(raw: string | undefined): string {
  if (!raw) {
    return ''
  }
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

export function encodeSlugSegment(slug: string): string {
  return encodeURIComponent(slug)
}

/**
 * Extracts filename from RFC 5987 / RFC 6266 Content-Disposition header.
 */
export function parseContentDispositionFilename(
  header: string | null,
  fallback: string,
): string {
  if (!header) {
    return fallback
  }
  const utf8Match = header.match(/filename\*\s*=\s*UTF-8''([^;\r\n]+)/i)
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ''))
    } catch {
      return utf8Match[1].trim()
    }
  }
  const asciiMatch = header.match(/filename\s*=\s*"?([^";\r\n]+)"?/i)
  if (asciiMatch?.[1]) {
    return asciiMatch[1].trim()
  }
  return fallback
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
