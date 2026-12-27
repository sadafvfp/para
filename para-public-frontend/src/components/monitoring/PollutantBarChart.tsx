import { useMemo } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { getAqiBand, getAqiLabel } from '../../domain/aqi'
import type { MeasurementRecord } from '../../domain/types'
import { useI18n } from '../../i18n/LanguageContext'

const AQI_KEYS = [
  { key: 'aqi', label: 'AQI' },
  { key: 'pm25_aqi', label: 'PM2.5' },
  { key: 'pm10_aqi', label: 'PM10' },
  { key: 'o3_aqi', label: 'O₃' },
  { key: 'no2_aqi', label: 'NO₂' },
  { key: 'so2_aqi', label: 'SO₂' },
  { key: 'co_aqi', label: 'CO' },
] as const

export function PollutantBarChart({
  data,
  dark = false,
  height = 290,
}: {
  data: MeasurementRecord | null | undefined
  dark?: boolean
  height?: number
}) {
  const { t } = useI18n()

  const chartData = useMemo(() => {
    if (!data) return []
    return AQI_KEYS.filter(({ key }) => key in data)
      .map(({ key, label }) => {
        const raw = data[key]
        const value = typeof raw === 'number' ? raw : raw != null ? Number(raw) : null
        const valid = value !== null && Number.isFinite(value) ? Math.round(value) : null
        const band = getAqiBand(valid)
        return {
          key,
          label,
          value: valid ?? 0,
          hasValue: valid !== null,
          color: band.color,
          status: getAqiLabel(band, t),
        }
      })
      .filter((d) => d.hasValue)
  }, [data, t])

  if (chartData.length === 0) {
    return null
  }

  const axisColor = dark ? '#e2e8f0' : 'var(--color-text-muted)'
  const gridColor = dark ? 'rgba(255,255,255,0.14)' : 'var(--color-border)'

  return (
    <div style={{ width: '100%', height, direction: 'ltr' }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={chartData} margin={{ top: 24, right: 16, left: 4, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
          <XAxis dataKey="label" tick={{ fill: axisColor, fontSize: 12, fontWeight: 700 }} />
          <YAxis tick={{ fill: axisColor, fontSize: 11 }} />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const item = payload[0].payload as (typeof chartData)[number]
              return (
                <div className="chart-tooltip">
                  <strong>{item.label}</strong>: <span className="ltr-num">{item.value}</span>
                  <div style={{ color: 'var(--color-text-muted)', marginTop: 2 }}>{item.status}</div>
                </div>
              )
            }}
          />
          <Bar dataKey="value" radius={[6, 6, 0, 0]} maxBarSize={56}>
            {chartData.map((entry) => (
              <Cell key={entry.key} fill={entry.color} />
            ))}
            <LabelList
              dataKey="value"
              position="top"
              fill={dark ? '#ffffff' : 'var(--color-text)'}
              fontSize={dark ? 15 : 12}
              fontWeight={700}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
