import type { HistoryGranularityConfig } from '../../domain/categories'
import { snapDateToGranularity } from '../../domain/categories'
import { useI18n } from '../../i18n/LanguageContext'
import { interpolate } from '../../i18n/translations'
import { DateTimePicker } from './DateTimePicker'
import { FieldError } from './FormNotice'

type DateRangeFilterProps = {
  idPrefix: string
  startDate: Date
  endDate: Date
  granularityConfig: HistoryGranularityConfig
  onStartChange: (date: Date) => void
  onEndChange: (date: Date) => void
  onPresetSelect: (start: Date, end: Date) => void
}

const PRESET_DEFS = [
  { days: 1, key: 'preset24h' as const },
  { days: 3, key: 'preset3d' as const },
  { days: 7, key: 'preset7d' as const },
  { days: 30, key: 'preset30d' as const },
  { days: 90, key: 'preset90d' as const },
  { days: 365, key: 'preset1y' as const },
] as const

export function validateDateRange(
  start: Date,
  end: Date,
  maxDays: number,
  t: ReturnType<typeof useI18n>['t'],
): string | null {
  if (end.getTime() <= start.getTime()) {
    return t.history.invalidRangeOrder
  }
  const diffDays = (end.getTime() - start.getTime()) / (24 * 60 * 60 * 1000)
  if (diffDays > maxDays) {
    return interpolate(t.history.invalidRangeExceeds, { days: maxDays })
  }
  return null
}

export function DateRangeFilter({
  idPrefix,
  startDate,
  endDate,
  granularityConfig,
  onStartChange,
  onEndChange,
  onPresetSelect,
}: DateRangeFilterProps) {
  const { t } = useI18n()
  const rangeError = validateDateRange(startDate, endDate, granularityConfig.maxDays, t)

  const visiblePresets = PRESET_DEFS.filter((p) => p.days <= granularityConfig.maxDays)

  function applyPreset(days: number) {
    const end = snapDateToGranularity(new Date(), granularityConfig)
    const start = snapDateToGranularity(
      new Date(end.getTime() - days * 24 * 60 * 60 * 1000),
      granularityConfig,
    )
    onPresetSelect(start, end)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.7rem' }}>
      <div className="filter-panel__grid">
        <DateTimePicker
          id={`${idPrefix}-start`}
          label={t.history.startDate}
          value={startDate}
          timeRules={granularityConfig}
          onChange={onStartChange}
          rangeStart={startDate}
          rangeEnd={endDate}
          pickerRole="start"
        />
        <DateTimePicker
          id={`${idPrefix}-end`}
          label={t.history.endDate}
          value={endDate}
          timeRules={granularityConfig}
          onChange={onEndChange}
          rangeStart={startDate}
          rangeEnd={endDate}
          pickerRole="end"
        />
      </div>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.5rem',
        }}
      >
        <div className="presets-bar">
          <span className="presets-bar__label">{t.history.quickPresets}</span>
          {visiblePresets.map((preset) => (
            <button
              key={preset.key}
              type="button"
              className="preset-pill"
              onClick={() => applyPreset(preset.days)}
            >
              {t.history[preset.key]}
            </button>
          ))}
        </div>
        <span style={{ fontSize: '0.78rem', color: 'var(--color-text-subtle)' }}>
          {t.history.maxRangeHint}{' '}
          <strong className="ltr-num">{granularityConfig.maxDays.toLocaleString()}</strong>{' '}
          {t.history.daysUnit}
        </span>
      </div>

      <FieldError message={rangeError} />
    </div>
  )
}
