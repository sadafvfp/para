import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { fetchPublicStationSnapshot } from '../api/monitoring'
import logoWhite from '../assets/images/Para-Logo.png'
import { PollutantBarChart } from '../components/monitoring/PollutantBarChart'
import { EmptyState, LoadingState } from '../components/ui/StateViews'
import { AQI_BANDS, getAqiBand, getAqiLabel } from '../domain/aqi'
import { GRANULARITY, type DeviceSummary, type StationGranularityReading } from '../domain/types'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'
import {
  formatLocationLabel,
  formatNumber,
  formatStationTitle,
  safeDecodeSlug,
} from '../utils/format'
import { formatBackendTimestamp } from '../utils/jalaali'

const ROTATE_MS = 45_000
const REFRESH_MS = 5 * 60 * 1000

export function UrbanTvPage() {
  const { slug: rawSlug } = useParams<{ slug?: string }>()
  const slug = safeDecodeSlug(rawSlug)
  const { lang, t } = useI18n()

  const [device, setDevice] = useState<DeviceSummary | null>(null)
  const [readings, setReadings] = useState<StationGranularityReading[]>([])
  const [loading, setLoading] = useState(true)
  const [modeIndex, setModeIndex] = useState(0)
  const [paused, setPaused] = useState(false)

  const title = device ? formatStationTitle(device.station_name, lang) : slug
  useDocumentTitle(`${t.monitoring.urbanTv} — ${title}`)

  const load = useCallback(async () => {
    if (!slug) return
    try {
      const snap = await fetchPublicStationSnapshot('air', slug)
      if (snap) {
        setDevice(snap.device)
        setReadings(snap.granularities)
      }
    } finally {
      setLoading(false)
    }
  }, [slug])

  useEffect(() => {
    void load()
    const timer = window.setInterval(() => void load(), REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [load])

  const aqiModes = useMemo(() => {
    const order = [
      { code: GRANULARITY.TWELVE_HOURS, label: t.urbanTv.modeNowcast },
      { code: GRANULARITY.TWENTY_FOUR_HOURS, label: t.urbanTv.modeRolling24h },
      { code: GRANULARITY.DAILY, label: t.urbanTv.modeDaily },
    ]
    return order
      .map((item) => ({
        ...item,
        reading: readings.find((r) => r.granularity === item.code) ?? null,
      }))
      .filter((item) => item.reading !== null)
  }, [readings, t])

  const envReading = useMemo(
    () =>
      readings.find((r) => r.granularity === GRANULARITY.HOURLY) ??
      readings.find((r) => r.granularity === GRANULARITY.DAILY_TEMPERATURE) ??
      null,
    [readings],
  )

  useEffect(() => {
    if (paused || aqiModes.length <= 1) return
    const timer = window.setInterval(() => {
      setModeIndex((prev) => (prev + 1) % aqiModes.length)
    }, ROTATE_MS)
    return () => window.clearInterval(timer)
  }, [paused, aqiModes.length])

  if (loading) {
    return (
      <div className="urban-tv">
        <LoadingState />
      </div>
    )
  }

  if (!device || aqiModes.length === 0) {
    return (
      <div className="urban-tv">
        <EmptyState
          title={t.common.notFoundTitle}
          action={
            <Link to="/payesh" className="btn btn--primary">
              {t.auth.backToList}
            </Link>
          }
        />
      </div>
    )
  }

  const active = aqiModes[modeIndex % aqiModes.length]
  const aqiVal = active.reading?.data?.aqi
  const band = getAqiBand(aqiVal)
  const mainPollutant = active.reading?.data?.main_pollutant

  return (
    <div className="urban-tv">
      <header className="urban-tv__header">
        <div className="urban-tv__brand">
          <img src={logoWhite} alt={t.brand.shortName} className="urban-tv__logo" />
          <div>
            <h1 style={{ color: '#ffffff', fontSize: '1.45rem' }}>{title}</h1>
            <p style={{ color: '#94a3b8', fontSize: '0.9rem' }}>
              {formatLocationLabel(device.province, device.city)} • {active.label}
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          {aqiModes.length > 1 ? (
            <button
              type="button"
              className="btn btn--outline btn--sm"
              style={{ background: '#18202b', color: '#ffffff', borderColor: '#334155' }}
              onClick={() => setPaused((p) => !p)}
            >
              {paused ? t.urbanTv.resume : t.urbanTv.pause}
            </button>
          ) : null}
          <Link
            to="/payesh"
            className="btn btn--outline btn--sm"
            style={{ background: '#18202b', color: '#ffffff', borderColor: '#334155' }}
          >
            {t.auth.backToList}
          </Link>
        </div>
      </header>

      <div className="urban-tv__body">
        <aside className="urban-tv__panel">
          <h2 style={{ color: '#ffffff', fontSize: '1rem' }}>{t.aqi.legendTitle}</h2>
          {AQI_BANDS.map((b) => (
            <div key={b.key} className="urban-tv__legend-row">
              {b.squareIcon ? (
                <img src={b.squareIcon} alt={getAqiLabel(b, t)} />
              ) : (
                <span
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: 4,
                    background: b.color,
                    display: 'inline-block',
                  }}
                />
              )}
              <div>
                <div style={{ fontWeight: 700 }}>{getAqiLabel(b, t)}</div>
                <div style={{ fontSize: '0.78rem', color: '#94a3b8' }} className="ltr-num">
                  {b.rangeText}
                </div>
              </div>
            </div>
          ))}
        </aside>

        <section className="urban-tv__panel" style={{ justifyContent: 'center' }}>
          <h2 style={{ color: '#ffffff', fontSize: '1.1rem', textAlign: 'center' }}>
            {t.station.pollutantAqiChart} — {active.label}
          </h2>
          <PollutantBarChart data={active.reading?.data} dark height={380} />
        </section>

        <aside className="urban-tv__panel">
          <div
            className="urban-tv__big-aqi"
            style={{ backgroundColor: band.color, color: band.textColor }}
          >
            <span style={{ fontSize: '0.88rem', fontWeight: 700 }}>{t.urbanTv.aqiIndex}</span>
            <span className="urban-tv__big-aqi-num">
              {formatNumber(aqiVal, { decimals: 0 })}
            </span>
            <strong style={{ fontSize: '1rem' }}>{getAqiLabel(band, t)}</strong>
          </div>

          <div className="urban-tv__stat">
            <span style={{ color: '#94a3b8' }}>{t.urbanTv.mainPollutant}</span>
            <strong className="ltr-num">{mainPollutant ? String(mainPollutant) : '—'}</strong>
          </div>

          <div className="urban-tv__stat">
            <span style={{ color: '#94a3b8' }}>{t.urbanTv.temp}</span>
            <strong className="ltr-num">
              {formatNumber(envReading?.data?.temperature)} °C
            </strong>
          </div>

          <div className="urban-tv__stat">
            <span style={{ color: '#94a3b8' }}>{t.urbanTv.humidity}</span>
            <strong className="ltr-num">
              {formatNumber(envReading?.data?.humidity)} %
            </strong>
          </div>

          <div className="urban-tv__stat" style={{ borderBottom: 'none' }}>
            <span style={{ color: '#94a3b8' }}>{t.urbanTv.lastUpdate}</span>
            <strong className="ltr-num" style={{ fontSize: '0.85rem' }}>
              {formatBackendTimestamp(active.reading?.created_datetime, lang, {
                showSeconds: false,
              })}
            </strong>
          </div>
        </aside>
      </div>
    </div>
  )
}
