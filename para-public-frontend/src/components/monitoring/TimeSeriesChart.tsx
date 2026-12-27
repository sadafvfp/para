import { useMemo, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { getAqiBand, getSoundBand } from '../../domain/aqi'
import { getMetricLabelWithUnit, getMetricMeta } from '../../domain/metrics'
import type { DeviceCategory, HistoryGranularityKey, HistoryRow } from '../../domain/types'
import { useI18n } from '../../i18n/LanguageContext'
import { formatBackendTimestamp, parsePersianDateTime } from '../../utils/jalaali'
import { EmptyState } from '../ui/StateViews'

const SERIES_COLORS = [
  '#0f766e',
  '#2563eb',
  '#dc2626',
  '#d97706',
  '#7c3aed',
  '#0891b2',
  '#ea580c',
  '#db2777',
  '#4f46e5',
  '#16a34a',
]

const DEFAULT_MAX_VISIBLE = 60
const MIN_VISIBLE = 10
const MAX_VISIBLE = 500

export type ChartMode = 'line' | 'bar'

type ChartPoint = {
  __idx: number
  __label: string
  __sortMs: number
  [key: string]: number | string | null
}

/**
 * Unlike legacy reference chart which dropped negative readings (`num < 0`),
 * this accepts finite negative values (e.g. sub-zero °C temperatures).
 */
function parseNumeric(value: number | string | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null
  const n = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(n) ? n : null
}

function splitLabel(label: string): { date: string; time: string } {
  const idx = label.indexOf(' ')
  if (idx <= 0) return { date: label, time: '' }
  return { date: label.slice(0, idx), time: label.slice(idx + 1) }
}

function TwoLineTick({
  x,
  y,
  payload,
  points,
}: {
  x?: number | string
  y?: number | string
  payload?: { value?: number | string }
  points: ChartPoint[]
}) {
  const xPos = Number(x)
  const yPos = Number(y)
  const idx = Number(payload?.value)
  if (!Number.isFinite(xPos) || !Number.isFinite(yPos) || !Number.isFinite(idx)) return null
  const label = points[idx]?.__label ?? ''
  const { date, time } = splitLabel(label)
  return (
    <text
      x={xPos}
      y={yPos}
      textAnchor="middle"
      fill="var(--color-text-muted)"
      fontSize={10}
    >
      <tspan x={xPos} dy={12}>
        {date}
      </tspan>
      {time ? (
        <tspan x={xPos} dy={12}>
          {time}
        </tspan>
      ) : null}
    </text>
  )
}

function CustomTooltip({
  active,
  payload,
  labelResolver,
}: {
  active?: boolean
  payload?: { name?: string; dataKey?: string; value?: number | null; color?: string; payload?: ChartPoint }[]
  labelResolver: (key: string) => string
}) {
  if (!active || !payload || payload.length === 0) return null
  const row = payload[0]?.payload
  if (!row) return null

  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip__time">{row.__label}</div>
      <ul className="chart-tooltip__list">
        {payload.map((entry) => {
          const k = String(entry.dataKey ?? entry.name ?? '')
          const val = entry.value == null ? '—' : String(entry.value)
          return (
            <li key={k} className="chart-tooltip__item" style={{ color: entry.color }}>
              <span>{labelResolver(k)}</span>
              <strong className="ltr-num">{val}</strong>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

type TimeSeriesChartProps = {
  rows: readonly HistoryRow[]
  seriesKeys: readonly string[]
  category: DeviceCategory
  granularity: HistoryGranularityKey
  mode: ChartMode
}

export function TimeSeriesChart({
  rows,
  seriesKeys,
  category,
  granularity,
  mode,
}: TimeSeriesChartProps) {
  const { lang, t } = useI18n()
  const [maxVisible, setMaxVisible] = useState(DEFAULT_MAX_VISIBLE)
  const [draftMax, setDraftMax] = useState(String(DEFAULT_MAX_VISIBLE))

  const chartData = useMemo<ChartPoint[]>(() => {
    const mapped = rows
      .map((row) => {
        const dt = parsePersianDateTime(row.persian_datetime)
        const point: ChartPoint = {
          __idx: 0,
          __label: formatBackendTimestamp(row.persian_datetime, lang, { showSeconds: false }),
          __sortMs: dt ? dt.getTime() : 0,
        }
        for (const k of seriesKeys) {
          point[k] = parseNumeric(row[k])
        }
        return point
      })
      .sort((a, b) => a.__sortMs - b.__sortMs)

    // Trim leading/trailing all-null gap-filled rows
    let first = -1
    let last = -1
    for (let i = 0; i < mapped.length; i += 1) {
      if (seriesKeys.some((k) => mapped[i][k] !== null)) {
        if (first < 0) first = i
        last = i
      }
    }
    if (first < 0) return []
    return mapped.slice(first, last + 1).map((pt, idx) => ({ ...pt, __idx: idx }))
  }, [rows, seriesKeys, lang])

  const pointCount = chartData.length
  const needsScroll = pointCount > maxVisible
  const widthPercent = needsScroll ? Math.min(800, (pointCount / maxVisible) * 100) : 100

  const xTicks = useMemo(() => {
    if (pointCount <= 1) return pointCount === 1 ? [0] : []
    const desiredTicks = Math.max(4, Math.min(18, Math.floor(pointCount / 3) + 1))
    const step = Math.max(1, Math.floor((pointCount - 1) / desiredTicks))
    const ticks: number[] = []
    for (let i = 0; i < pointCount; i += step) {
      ticks.push(i)
    }
    if (ticks[ticks.length - 1] !== pointCount - 1) {
      ticks.push(pointCount - 1)
    }
    return ticks
  }, [pointCount])

  function applyDensity() {
    const n = Number(draftMax)
    const clamped = Number.isFinite(n)
      ? Math.min(MAX_VISIBLE, Math.max(MIN_VISIBLE, Math.round(n)))
      : DEFAULT_MAX_VISIBLE
    setMaxVisible(clamped)
    setDraftMax(String(clamped))
  }

  function barCellColor(seriesKey: string, val: number | null, fallback: string): string {
    if (val === null) return '#8f8f8f'
    if (category === 'air' && getMetricMeta(seriesKey).isAqi) {
      return getAqiBand(val).color
    }
    if (
      category === 'sound' &&
      (seriesKey === 'leq' || seriesKey === 'spl' || seriesKey === 'daytime_leq' || seriesKey === 'nighttime_leq')
    ) {
      const isNight = granularity === 'nighttime' || seriesKey === 'nighttime_leq'
      return getSoundBand(val, isNight).color
    }
    return fallback
  }

  if (seriesKeys.length === 0) {
    return <EmptyState title={t.history.noParamsSelected} />
  }

  if (chartData.length === 0) {
    return <EmptyState title={t.history.noDataInRange} />
  }

  const labelResolver = (key: string) => getMetricLabelWithUnit(key, t)

  return (
    <div className="chart-block">
      <div className="chart-toolbar">
        <span style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)' }}>
          {t.history.chartTooManyPointsNote}
        </span>

        <div className="chart-density">
          <label htmlFor="chart-max-points">{t.history.maxVisiblePoints}:</label>
          <input
            id="chart-max-points"
            type="number"
            min={MIN_VISIBLE}
            max={MAX_VISIBLE}
            className="form-input ltr-num"
            value={draftMax}
            onChange={(e) => setDraftMax(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') applyDensity()
            }}
          />
          <button type="button" className="btn btn--outline btn--sm" onClick={applyDensity}>
            {t.history.apply}
          </button>
        </div>
      </div>

      <div className="chart-legend">
        {seriesKeys.map((key, idx) => (
          <span key={key} className="chart-legend__item">
            <span
              className="chart-legend__swatch"
              style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
            />
            <span>{labelResolver(key)}</span>
          </span>
        ))}
      </div>

      <div className="chart-scroll">
        <div style={{ height: 420, width: `${widthPercent}%`, minWidth: '100%' }}>
          <ResponsiveContainer width="100%" height="100%">
            {mode === 'bar' ? (
              <BarChart data={chartData} margin={{ top: 12, right: 20, left: 10, bottom: 42 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" />
                <XAxis
                  dataKey="__idx"
                  ticks={xTicks}
                  interval={0}
                  height={48}
                  tick={(props) => (
                    <TwoLineTick
                      x={props.x}
                      y={props.y}
                      payload={props.payload}
                      points={chartData}
                    />
                  )}
                />
                <YAxis
                  width={58}
                  tick={{ fontSize: 11, fill: 'var(--color-text-muted)' }}
                />
                <Tooltip
                  content={(props) => (
                    <CustomTooltip
                      active={props.active}
                      payload={props.payload as never}
                      labelResolver={labelResolver}
                    />
                  )}
                />
                {seriesKeys.map((key, idx) => {
                  const baseColor = SERIES_COLORS[idx % SERIES_COLORS.length]
                  const useThresholdColors =
                    seriesKeys.length === 1 &&
                    ((category === 'air' && Boolean(getMetricMeta(key).isAqi)) ||
                      (category === 'sound' &&
                        (key === 'leq' ||
                          key === 'spl' ||
                          key === 'daytime_leq' ||
                          key === 'nighttime_leq')))
                  return (
                    <Bar
                      key={key}
                      dataKey={key}
                      name={key}
                      fill={baseColor}
                      radius={[4, 4, 0, 0]}
                      isAnimationActive={pointCount <= 150}
                    >
                      {useThresholdColors
                        ? chartData.map((pt, i) => (
                            <Cell
                              key={`${key}-${i}`}
                              fill={barCellColor(key, pt[key] as number | null, baseColor)}
                            />
                          ))
                        : null}
                    </Bar>
                  )
                })}
              </BarChart>
            ) : (
              <LineChart data={chartData} margin={{ top: 12, right: 20, left: 10, bottom: 42 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" />
                <XAxis
                  dataKey="__idx"
                  type="number"
                  domain={[0, Math.max(0, pointCount - 1)]}
                  ticks={xTicks}
                  interval={0}
                  height={48}
                  tick={(props) => (
                    <TwoLineTick
                      x={props.x}
                      y={props.y}
                      payload={props.payload}
                      points={chartData}
                    />
                  )}
                />
                <YAxis
                  width={58}
                  tick={{ fontSize: 11, fill: 'var(--color-text-muted)' }}
                />
                <Tooltip
                  content={(props) => (
                    <CustomTooltip
                      active={props.active}
                      payload={props.payload as never}
                      labelResolver={labelResolver}
                    />
                  )}
                />
                {seriesKeys.map((key, idx) => {
                  const stroke = SERIES_COLORS[idx % SERIES_COLORS.length]
                  return (
                    <Line
                      key={key}
                      type="monotone"
                      dataKey={key}
                      name={key}
                      stroke={stroke}
                      strokeWidth={2.2}
                      dot={pointCount <= 80 ? { r: 3, strokeWidth: 1, stroke, fill: '#ffffff' } : false}
                      activeDot={{ r: 5, fill: stroke }}
                      connectNulls={false}
                      isAnimationActive={pointCount <= 250}
                    />
                  )
                })}
              </LineChart>
            )}
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}
