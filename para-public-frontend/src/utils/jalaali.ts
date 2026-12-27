/** Gregorian <-> Jalali conversion (public-domain algorithm, jalaali-js compatible). */

export type JalaaliDateParts = { jy: number; jm: number; jd: number }
export type GregorianDateParts = { gy: number; gm: number; gd: number }

export function toJalaali(gy: number, gm: number, gd: number): JalaaliDateParts {
  const gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
  const gy2 = gy - 1600
  const gm2 = gm - 1
  const gd2 = gd - 1
  let gDayNo =
    365 * gy2 +
    Math.floor((gy2 + 3) / 4) -
    Math.floor((gy2 + 99) / 100) +
    Math.floor((gy2 + 399) / 400)
  gDayNo += gdm[gm2] + gd2
  if (gm2 > 1 && ((gy2 % 4 === 0 && gy2 % 100 !== 0) || gy2 % 400 === 0)) {
    gDayNo += 1
  }
  let jDayNo = gDayNo - 79
  const jNp = Math.floor(jDayNo / 12053)
  jDayNo %= 12053
  let jy = 979 + 33 * jNp + 4 * Math.floor(jDayNo / 1461)
  jDayNo %= 1461
  if (jDayNo >= 366) {
    jy += Math.floor((jDayNo - 1) / 365)
    jDayNo = (jDayNo - 1) % 365
  }
  let jm: number
  let jd: number
  if (jDayNo < 186) {
    jm = 1 + Math.floor(jDayNo / 31)
    jd = 1 + (jDayNo % 31)
  } else {
    jm = 7 + Math.floor((jDayNo - 186) / 30)
    jd = 1 + ((jDayNo - 186) % 30)
  }
  return { jy, jm, jd }
}

export function toGregorian(jy: number, jm: number, jd: number): GregorianDateParts {
  const jy2 = jy - 979
  const jm2 = jm - 1
  const jd2 = jd - 1
  let jDayNo =
    365 * jy2 + Math.floor(jy2 / 33) * 8 + Math.floor(((jy2 % 33) + 3) / 4)
  for (let i = 0; i < jm2; i += 1) {
    jDayNo += i < 6 ? 31 : 30
  }
  jDayNo += jd2
  let gDayNo = jDayNo + 79
  let gy = 1600 + 400 * Math.floor(gDayNo / 146097)
  gDayNo %= 146097
  let leap = true
  if (gDayNo >= 36525) {
    gDayNo -= 1
    gy += 100 * Math.floor(gDayNo / 36524)
    gDayNo %= 36524
    if (gDayNo >= 365) {
      gDayNo += 1
    } else {
      leap = false
    }
  }
  gy += 4 * Math.floor(gDayNo / 1461)
  gDayNo %= 1461
  if (gDayNo >= 366) {
    leap = false
    gDayNo -= 1
    gy += Math.floor(gDayNo / 365)
    gDayNo %= 365
  }
  let gd = gDayNo + 1
  const salA = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
  let gm = 0
  for (gm = 1; gm <= 12 && gd > salA[gm]; gm += 1) {
    gd -= salA[gm]
  }
  return { gy, gm, gd }
}

export function pad2(n: number): string {
  return String(Math.max(0, Math.floor(n))).padStart(2, '0')
}

export function dateToJalaali(date: Date): JalaaliDateParts {
  return toJalaali(date.getFullYear(), date.getMonth() + 1, date.getDate())
}

export function jalaaliToGregorianDate(
  jy: number,
  jm: number,
  jd: number,
  hour = 0,
  minute = 0,
  second = 0,
): Date {
  const { gy, gm, gd } = toGregorian(jy, jm, jd)
  return new Date(gy, gm - 1, gd, hour, minute, second, 0)
}

export function isLeapJalaaliYear(jy: number): boolean {
  return [1, 5, 9, 13, 17, 22, 26, 30].includes((jy + 38) % 33)
}

export function jalaaliMonthLength(jy: number, jm: number): number {
  if (jm <= 6) {
    return 31
  }
  if (jm <= 11) {
    return 30
  }
  return isLeapJalaaliYear(jy) ? 30 : 29
}

export function gregorianMonthLength(gy: number, gm: number): number {
  return new Date(gy, gm, 0).getDate()
}

export function formatJalaaliDateInput(jy: number, jm: number, jd: number): string {
  return `${String(jy).padStart(4, '0')}/${pad2(jm)}/${pad2(jd)}`
}

export function formatGregorianDateInput(gy: number, gm: number, gd: number): string {
  return `${String(gy).padStart(4, '0')}-${pad2(gm)}-${pad2(gd)}`
}

/**
 * Formats a JS Date for backend `start_date` / `end_date` query params.
 * Sends timezone-naive `YYYY-MM-DD HH:mm:ss` so Django interprets it directly
 * in `Asia/Tehran` (handling both modern +03:30 and historical DST dates).
 */
export function formatApiDateTime(date: Date): string {
  const y = String(date.getFullYear()).padStart(4, '0')
  const m = pad2(date.getMonth() + 1)
  const d = pad2(date.getDate())
  const h = pad2(date.getHours())
  const min = pad2(date.getMinutes())
  const sec = pad2(date.getSeconds())
  return `${y}-${m}-${d} ${h}:${min}:${sec}`
}

/**
 * Parses backend Persian datetime `YYYY/MM/DD HH:mm:ss` into a local JS Date.
 */
export function parsePersianDateTime(value: string | null | undefined): Date | null {
  if (!value) {
    return null
  }
  const match = value.trim().match(/^(\d{4})\/(\d{2})\/(\d{2})\s(\d{2}):(\d{2}):(\d{2})$/)
  if (!match) {
    return null
  }
  const jy = Number(match[1])
  const jm = Number(match[2])
  const jd = Number(match[3])
  const h = Number(match[4])
  const min = Number(match[5])
  const sec = Number(match[6])
  const { gy, gm, gd } = toGregorian(jy, jm, jd)
  const date = new Date(gy, gm - 1, gd, h, min, sec)
  return Number.isNaN(date.getTime()) ? null : date
}

/**
 * Formats a backend Jalali timestamp (`YYYY/MM/DD HH:mm:ss`) according to active locale:
 * - `fa`: keeps canonical Jalali `YYYY/MM/DD HH:mm:ss` (or `YYYY/MM/DD HH:mm` when compact)
 * - `en`: converts Jalali -> Gregorian `YYYY-MM-DD HH:mm:ss` (or `YYYY-MM-DD HH:mm`)
 */
export function formatBackendTimestamp(
  value: string | null | undefined,
  lang: 'fa' | 'en',
  options: { showSeconds?: boolean } = {},
): string {
  if (!value) {
    return '—'
  }
  const trimmed = value.trim()
  const showSeconds = options.showSeconds ?? true
  if (lang === 'fa') {
    return showSeconds ? trimmed : trimmed.replace(/:\d{2}$/, '')
  }
  const parsed = parsePersianDateTime(trimmed)
  if (!parsed) {
    return trimmed
  }
  const datePart = formatGregorianDateInput(
    parsed.getFullYear(),
    parsed.getMonth() + 1,
    parsed.getDate(),
  )
  const timePart = showSeconds
    ? `${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}:${pad2(parsed.getSeconds())}`
    : `${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}`
  return `${datePart} ${timePart}`
}

export function formatPickerDisplay(
  date: Date,
  lang: 'fa' | 'en',
  options: { includeTime?: boolean } = {},
): string {
  const includeTime = options.includeTime ?? true
  const timePart = `${pad2(date.getHours())}:${pad2(date.getMinutes())}:00`
  if (lang === 'en') {
    const g = formatGregorianDateInput(date.getFullYear(), date.getMonth() + 1, date.getDate())
    return includeTime ? `${g}  ${timePart}` : g
  }
  const { jy, jm, jd } = dateToJalaali(date)
  const j = formatJalaaliDateInput(jy, jm, jd)
  return includeTime ? `${j}  ${timePart}` : j
}
