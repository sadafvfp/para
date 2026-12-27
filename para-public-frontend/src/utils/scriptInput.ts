/** Detects Persian/Arabic Unicode script in credential inputs. */

const PERSIAN_ARABIC_RE = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/
const PERSIAN_ARABIC_GLOBAL_RE =
  /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]+/g

export function containsPersianScript(value: string): boolean {
  return PERSIAN_ARABIC_RE.test(value)
}

export function stripPersianScript(value: string): string {
  return value.replace(PERSIAN_ARABIC_GLOBAL_RE, '')
}

export function sanitizeUsernameInput(value: string): string {
  return stripPersianScript(value).replace(/[^A-Za-z0-9.@_+-]/g, '').slice(0, 150)
}
