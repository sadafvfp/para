import { useEffect, useMemo, useRef, useState } from 'react'

import type { HistoryGranularityConfig } from '../../domain/categories'
import { snapDateToGranularity } from '../../domain/categories'
import { useI18n } from '../../i18n/LanguageContext'
import { EN_MONTHS, EN_WEEKDAYS, FA_MONTHS, FA_WEEKDAYS } from '../../i18n/translations'
import {
  dateToJalaali,
  formatPickerDisplay,
  gregorianMonthLength,
  jalaaliMonthLength,
  jalaaliToGregorianDate,
  pad2,
  toGregorian,
} from '../../utils/jalaali'
import { IconCalendar } from './Icons'

export type TimeRules = Pick<
  HistoryGranularityConfig,
  'hourEditable' | 'minuteEditable' | 'minuteStep' | 'fixedHour' | 'fixedMinute'
>

export type DateTimePickerProps = {
  id: string
  label: string
  value: Date
  timeRules: TimeRules
  onChange: (date: Date) => void
  rangeStart?: Date | null
  rangeEnd?: Date | null
  pickerRole?: 'start' | 'end'
}

function dayKey(date: Date): string {
  return `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`
}

function clampInt(raw: string, max: number): number | null {
  if (!raw.trim()) return null
  const n = Number(raw)
  if (!Number.isInteger(n) || n < 0 || n > max) return null
  return n
}

function TimeSpin({
  id,
  label,
  value,
  editable,
  showSteppers,
  max,
  onCommit,
  onStep,
}: {
  id: string
  label: string
  value: number
  editable: boolean
  showSteppers: boolean
  max: number
  onCommit: (next: number) => void
  onStep: (delta: number) => void
}) {
  const formatted = pad2(value)
  const [editingDraft, setEditingDraft] = useState<string | null>(null)

  return (
    <div className="dtp__time-slot">
      <label className="dtp__time-label" htmlFor={id}>
        {label}
      </label>
      <div className="dtp__time-controls">
        {showSteppers ? (
          <button
            type="button"
            className="dtp__step"
            aria-label={`-${label}`}
            onClick={() => onStep(-1)}
          >
            −
          </button>
        ) : null}
        <input
          id={id}
          type="text"
          inputMode="numeric"
          dir="ltr"
          className={`dtp__time-input${editable ? '' : ' dtp__time-input--fixed'}`}
          value={editable ? (editingDraft ?? formatted) : formatted}
          readOnly={!editable}
          tabIndex={editable ? 0 : -1}
          onFocus={() => {
            if (editable) setEditingDraft(formatted)
          }}
          onChange={(e) => {
            if (!editable) return
            setEditingDraft(e.target.value.replace(/[^\d]/g, '').slice(0, 2))
          }}
          onBlur={() => {
            if (!editable) return
            const raw = editingDraft ?? formatted
            setEditingDraft(null)
            const parsed = clampInt(raw, max)
            if (parsed !== null) {
              onCommit(parsed)
            }
          }}
        />
        {showSteppers ? (
          <button
            type="button"
            className="dtp__step"
            aria-label={`+${label}`}
            onClick={() => onStep(1)}
          >
            +
          </button>
        ) : null}
      </div>
    </div>
  )
}

export function DateTimePicker({
  id,
  label,
  value,
  timeRules,
  onChange,
  rangeStart,
  rangeEnd,
  pickerRole = 'start',
}: DateTimePickerProps) {
  const { lang, t } = useI18n()
  const isJalali = lang === 'fa'
  const snapped = snapDateToGranularity(value, timeRules)
  const displayHour = timeRules.hourEditable ? snapped.getHours() : timeRules.fixedHour
  const displayMinute = timeRules.minuteEditable ? snapped.getMinutes() : timeRules.fixedMinute

  const getViewFromDate = (d: Date) => {
    if (isJalali) {
      const { jy, jm } = dateToJalaali(d)
      return { year: jy, month: jm }
    }
    return { year: d.getFullYear(), month: d.getMonth() + 1 }
  }

  const initialView = getViewFromDate(snapped)
  const [viewYear, setViewYear] = useState(initialView.year)
  const [viewMonth, setViewMonth] = useState(initialView.month)
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    function onMouseDown(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onMouseDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onMouseDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const todayKey = useMemo(() => dayKey(new Date()), [])
  const selectedKey = dayKey(snapped)
  const rangeStartKey = rangeStart ? dayKey(rangeStart) : null
  const rangeEndKey = rangeEnd ? dayKey(rangeEnd) : null

  const rangeSet = useMemo(() => {
    const keys = new Set<string>()
    if (!rangeStart || !rangeEnd) return keys
    const s = new Date(rangeStart.getFullYear(), rangeStart.getMonth(), rangeStart.getDate(), 12)
    const e = new Date(rangeEnd.getFullYear(), rangeEnd.getMonth(), rangeEnd.getDate(), 12)
    if (e.getTime() < s.getTime()) return keys
    // Cap loop for huge multi-decade ranges; only visible month days matter
    const maxDays = 400
    let count = 0
    for (let ms = s.getTime(); ms <= e.getTime() && count <= maxDays; ms += 86_400_000, count += 1) {
      keys.add(dayKey(new Date(ms)))
    }
    return keys
  }, [rangeStart, rangeEnd])

  const monthNames = isJalali ? FA_MONTHS : EN_MONTHS
  const weekdays = isJalali ? FA_WEEKDAYS : EN_WEEKDAYS
  const monthLength = isJalali
    ? jalaaliMonthLength(viewYear, viewMonth)
    : gregorianMonthLength(viewYear, viewMonth)

  const leadingBlanks = useMemo(() => {
    if (isJalali) {
      const { gy, gm, gd } = toGregorian(viewYear, viewMonth, 1)
      const dow = new Date(gy, gm - 1, gd).getDay()
      return (dow + 1) % 7 // Saturday = 0
    }
    return new Date(viewYear, viewMonth - 1, 1).getDay() // Sunday = 0
  }, [isJalali, viewYear, viewMonth])

  const yearOptions = useMemo(() => {
    const currentViewYear = getViewFromDate(new Date()).year
    const startYear = currentViewYear - 15
    const endYear = currentViewYear + 1
    const list: number[] = []
    for (let y = endYear; y >= startYear; y -= 1) {
      list.push(y)
    }
    if (!list.includes(viewYear)) {
      list.push(viewYear)
      list.sort((a, b) => b - a)
    }
    return list
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isJalali, viewYear])

  function buildDayDate(day: number, hour: number, minute: number): Date {
    const raw = isJalali
      ? jalaaliToGregorianDate(viewYear, viewMonth, Math.min(day, monthLength), hour, minute)
      : new Date(viewYear, viewMonth - 1, Math.min(day, monthLength), hour, minute, 0, 0)
    return snapDateToGranularity(raw, timeRules)
  }

  function isDateWithinRange(dateObj: Date): boolean {
    const key = dayKey(dateObj)
    if (rangeSet.has(key)) return true
    if (!rangeStart || !rangeEnd) return false
    const d0 = new Date(dateObj.getFullYear(), dateObj.getMonth(), dateObj.getDate()).getTime()
    const s0 = new Date(rangeStart.getFullYear(), rangeStart.getMonth(), rangeStart.getDate()).getTime()
    const e0 = new Date(rangeEnd.getFullYear(), rangeEnd.getMonth(), rangeEnd.getDate()).getTime()
    return d0 >= s0 && d0 <= e0
  }

  function prevMonth() {
    if (viewMonth === 1) {
      setViewYear((y) => y - 1)
      setViewMonth(12)
    } else {
      setViewMonth((m) => m - 1)
    }
  }

  function nextMonth() {
    if (viewMonth === 12) {
      setViewYear((y) => y + 1)
      setViewMonth(1)
    } else {
      setViewMonth((m) => m + 1)
    }
  }

  function updateTime(nextHour: number, nextMinute: number) {
    const next = new Date(snapped.getTime())
    next.setHours(nextHour, nextMinute, 0, 0)
    onChange(snapDateToGranularity(next, timeRules))
  }

  function stepHour(delta: number) {
    if (!timeRules.hourEditable) return
    updateTime((displayHour + delta + 24) % 24, displayMinute)
  }

  function stepMinute(delta: number) {
    if (!timeRules.minuteEditable) return
    const next = new Date(snapped.getTime())
    next.setMinutes(next.getMinutes() + delta * timeRules.minuteStep, 0, 0)
    onChange(snapDateToGranularity(next, timeRules))
  }

  const cells: (number | null)[] = [
    ...Array.from({ length: leadingBlanks }, () => null),
    ...Array.from({ length: monthLength }, (_, i) => i + 1),
  ]

  const summary = formatPickerDisplay(snapped, lang, { includeTime: true })

  return (
    <div className={`dtp dtp--${pickerRole}`} ref={rootRef}>
      <label className="form-label" htmlFor={id}>
        {label}
      </label>
      <button
        type="button"
        id={id}
        className="dtp__trigger"
        aria-expanded={open}
        onClick={() => {
          if (!open) {
            const next = getViewFromDate(snapped)
            setViewYear(next.year)
            setViewMonth(next.month)
          }
          setOpen((o) => !o)
        }}
      >
        <span className="ltr-num">{summary}</span>
        <IconCalendar size={16} />
      </button>

      {open ? (
        <div className="dtp__popover" role="dialog" aria-label={label}>
          <div className="dtp__header">
            <button
              type="button"
              className="dtp__nav"
              onClick={prevMonth}
              aria-label={t.datePicker.prevMonth}
            >
              ‹
            </button>
            <div className="dtp__selectors">
              <select
                className="dtp__select"
                value={viewMonth}
                onChange={(e) => setViewMonth(Number(e.target.value))}
                aria-label="Month"
              >
                {monthNames.map((mName, idx) => (
                  <option key={mName} value={idx + 1}>
                    {mName}
                  </option>
                ))}
              </select>
              <select
                className="dtp__select ltr-num"
                value={viewYear}
                onChange={(e) => setViewYear(Number(e.target.value))}
                aria-label="Year"
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              className="dtp__nav"
              onClick={nextMonth}
              aria-label={t.datePicker.nextMonth}
            >
              ›
            </button>
          </div>

          <div className="dtp__weekdays">
            {weekdays.map((w) => (
              <span key={w}>{w}</span>
            ))}
          </div>

          <div className="dtp__days" role="grid">
            {cells.map((day, idx) => {
              if (day === null) {
                return <span key={`blank-${idx}`} />
              }
              const cellDate = buildDayDate(day, displayHour, displayMinute)
              const k = dayKey(cellDate)
              const isToday = k === todayKey
              const isStart = rangeStartKey === k
              const isEnd = rangeEndKey === k
              const isInRange = isDateWithinRange(cellDate)
              const isSelected = k === selectedKey

              const cls = [
                'dtp__day',
                isToday ? 'dtp__day--today' : '',
                isInRange ? 'dtp__day--in-range' : '',
                isStart ? 'dtp__day--range-start' : '',
                isEnd ? 'dtp__day--range-end' : '',
                isSelected && pickerRole === 'start' ? 'dtp__day--selected-start' : '',
                isSelected && pickerRole === 'end' ? 'dtp__day--selected-end' : '',
              ]
                .filter(Boolean)
                .join(' ')

              return (
                <button
                  key={k}
                  type="button"
                  className={cls}
                  onClick={() => onChange(cellDate)}
                >
                  {day}
                </button>
              )
            })}
          </div>

          <div className="dtp__time">
            <TimeSpin
              id={`${id}-hour`}
              label={t.datePicker.hour}
              value={displayHour}
              editable={timeRules.hourEditable}
              showSteppers={timeRules.hourEditable}
              max={23}
              onCommit={(h) => updateTime(h, displayMinute)}
              onStep={stepHour}
            />
            <span>:</span>
            <TimeSpin
              id={`${id}-minute`}
              label={t.datePicker.minute}
              value={displayMinute}
              editable={timeRules.minuteEditable}
              showSteppers={timeRules.minuteEditable}
              max={59}
              onCommit={(m) => updateTime(displayHour, m)}
              onStep={stepMinute}
            />
            <span>:</span>
            <TimeSpin
              id={`${id}-second`}
              label={t.datePicker.second}
              value={0}
              editable={false}
              showSteppers={false}
              max={59}
              onCommit={() => {}}
              onStep={() => {}}
            />
          </div>

          <div className="dtp__footer">
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              onClick={() => onChange(snapDateToGranularity(new Date(), timeRules))}
            >
              {t.datePicker.today}
            </button>
            <button
              type="button"
              className="btn btn--primary btn--sm"
              onClick={() => setOpen(false)}
            >
              {t.datePicker.close}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  )
}
