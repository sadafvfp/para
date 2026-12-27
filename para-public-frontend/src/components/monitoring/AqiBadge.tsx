import { AQI_BANDS, getAqiBand, getAqiLabel, getSoundBand } from '../../domain/aqi'
import { useI18n } from '../../i18n/LanguageContext'
import { formatNumber } from '../../utils/format'

export function AqiBadge({
  value,
  showLabel = false,
  large = false,
}: {
  value: number | string | null | undefined
  showLabel?: boolean
  large?: boolean
}) {
  const { t } = useI18n()
  const band = getAqiBand(value)
  const label = getAqiLabel(band, t)
  const formatted = formatNumber(value, { decimals: 0 })

  return (
    <span
      className={`aqi-badge${large ? ' aqi-badge--lg' : ''}`}
      style={{ backgroundColor: band.color, color: band.textColor }}
      title={`${label} (${formatted})`}
    >
      <span className="ltr-num">{formatted}</span>
      {showLabel ? <span>{label}</span> : null}
    </span>
  )
}

export function SoundLeqBadge({
  value,
  isNighttime = false,
  unit = 'dB',
}: {
  value: number | string | null | undefined
  isNighttime?: boolean
  unit?: string
}) {
  const { t } = useI18n()
  const band = getSoundBand(value, isNighttime)
  const formatted = formatNumber(value)
  const label = t.soundBands[band.key]

  return (
    <span
      className="aqi-badge"
      style={{ backgroundColor: band.color, color: band.textColor }}
      title={label}
    >
      <span className="ltr-num">
        {formatted}
        {formatted !== '—' && unit ? ` ${unit}` : ''}
      </span>
    </span>
  )
}

export function AqiLegend() {
  const { t } = useI18n()

  return (
    <div className="card" style={{ padding: '0.8rem 1rem' }}>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.6rem',
        }}
      >
        <strong style={{ fontSize: '0.84rem' }}>{t.aqi.legendTitle}</strong>
        <div className="aqi-legend">
          {AQI_BANDS.map((band) => (
            <span key={band.key} className="aqi-legend__item">
              <span
                className="aqi-legend__swatch"
                style={{ backgroundColor: band.color }}
                aria-hidden="true"
              />
              <span className="aqi-legend__range">{band.rangeText}</span>
              <span>{getAqiLabel(band, t)}</span>
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
