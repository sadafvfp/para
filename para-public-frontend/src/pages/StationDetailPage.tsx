import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { fetchPublicStationSnapshot, fetchStationDetail } from '../api/monitoring'
import { useAuth } from '../auth/AuthContext'
import { AqiBadge, AqiLegend } from '../components/monitoring/AqiBadge'
import { GranularityTabs } from '../components/monitoring/GranularityTabs'
import { MonitoringMap } from '../components/monitoring/MonitoringMap'
import { PollutantBarChart } from '../components/monitoring/PollutantBarChart'
import { StationSelector } from '../components/monitoring/StationSelector'
import { Breadcrumbs } from '../components/ui/Breadcrumbs'
import { FormNotice } from '../components/ui/FormNotice'
import { IconChart, IconRefresh, IconTable, IconTv } from '../components/ui/Icons'
import {
  AccessDeniedState,
  AuthRequiredState,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components/ui/StateViews'
import { getAqiBand, getAqiLabel } from '../domain/aqi'
import {
  AIR_AQI_GRANULARITY_CODES,
  CATEGORY_CONFIGS,
  getGranularityLabelByCode,
  isDeviceCategory,
} from '../domain/categories'
import { getMetricLabel, getMetricMeta, sortMetricKeys } from '../domain/metrics'
import type {
  DeviceCategory,
  DeviceSummary,
  GranularityCode,
  LatestItem,
  StationDetailResponse,
  StationGranularityReading,
  StationSubDevice,
} from '../domain/types'
import { useAccessibleStations } from '../hooks/useAccessibleStations'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'
import {
  encodeSlugSegment,
  formatLocationLabel,
  formatNumber,
  formatStationTitle,
  safeDecodeSlug,
} from '../utils/format'
import { formatBackendTimestamp } from '../utils/jalaali'

type LoadedStation = {
  mode: 'private' | 'public'
  device: DeviceSummary & { device_type?: string }
  granularities: StationGranularityReading[]
  subDevices: StationSubDevice[]
  deniedPrivate: boolean
}

export function StationDetailPage({ forcedCategory }: { forcedCategory?: DeviceCategory }) {
  const params = useParams<{ category?: string; slug?: string }>()
  const navigate = useNavigate()
  const { isAuthenticated, status: authStatus } = useAuth()
  const { lang, t } = useI18n()

  const rawCategory = forcedCategory ?? params.category
  const category: DeviceCategory = isDeviceCategory(rawCategory) ? rawCategory : 'air'
  const slug = safeDecodeSlug(params.slug)

  const [station, setStation] = useState<LoadedStation | null>(null)
  const [selectedGranularity, setSelectedGranularity] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)

  const { stations: accessibleStations } = useAccessibleStations()

  const stationTitle = station
    ? formatStationTitle(station.device.station_name, lang)
    : slug
  useDocumentTitle(stationTitle)

  const loadStation = useCallback(
    async (reload = false) => {
      if (authStatus === 'loading' || !slug) return
      setLoading(true)
      setError(null)

      if (isAuthenticated) {
        try {
          const detail: StationDetailResponse = await fetchStationDetail(category, slug, {
            cache: reload ? 'reload' : 'default',
            notifyOnUnauthorized: false,
          })
          setStation({
            mode: 'private',
            device: detail.device,
            granularities: detail.granularities,
            subDevices: detail.sub_devices,
            deniedPrivate: false,
          })
          setLoading(false)
          return
        } catch (err) {
          // If forbidden on a public category (air/sound), gracefully fall back to public snapshot
          if (
            err instanceof ApiError &&
            (err.kind === 'forbidden' || err.kind === 'unauthorized') &&
            (category === 'air' || category === 'sound')
          ) {
            const pub = await fetchPublicStationSnapshot(category, slug).catch(() => null)
            if (pub) {
              setStation({
                mode: 'public',
                device: pub.device,
                granularities: pub.granularities,
                subDevices: [],
                deniedPrivate: true,
              })
              setLoading(false)
              return
            }
          }
          setError(err)
          setStation(null)
          setLoading(false)
          return
        }
      }

      // Unauthenticated visitor
      if (category === 'air' || category === 'sound') {
        try {
          const pub = await fetchPublicStationSnapshot(category, slug)
          if (!pub) {
            setError(new ApiError('not_found', t.common.notFoundTitle, 404))
            setStation(null)
          } else {
            setStation({
              mode: 'public',
              device: pub.device,
              granularities: pub.granularities,
              subDevices: [],
              deniedPrivate: false,
            })
          }
        } catch (err) {
          setError(err)
          setStation(null)
        } finally {
          setLoading(false)
        }
      } else {
        setError(new ApiError('unauthorized', t.auth.authRequiredCategoryDesc, 403))
        setStation(null)
        setLoading(false)
      }
    },
    [authStatus, isAuthenticated, category, slug, t.common.notFoundTitle, t.auth.authRequiredCategoryDesc],
  )

  useEffect(() => {
    void loadStation(false)
  }, [loadStation])

  useEffect(() => {
    if (!station || station.granularities.length === 0) {
      setSelectedGranularity(null)
      return
    }
    const defaultCode = CATEGORY_CONFIGS[category].defaultLatestGranularity
    const preferred =
      station.granularities.find((g) => g.granularity === defaultCode) ??
      station.granularities[0]
    setSelectedGranularity(preferred.granularity)
  }, [station, category])

  const activeReading = useMemo(() => {
    if (!station) return null
    return (
      station.granularities.find((g) => g.granularity === selectedGranularity) ??
      station.granularities[0] ??
      null
    )
  }, [station, selectedGranularity])

  const mapItem = useMemo<LatestItem[]>(() => {
    if (!station || !activeReading) return []
    return [
      {
        device: station.device,
        data: activeReading.data,
        sub_device_type: null,
        granularity: activeReading.granularity,
        created_datetime: activeReading.created_datetime,
        status: 0,
      },
    ]
  }, [station, activeReading])

  const sortedMetricKeys = useMemo(() => {
    if (!activeReading?.data) return []
    return sortMetricKeys(
      Object.keys(activeReading.data).filter(
        (k) => activeReading.data?.[k] !== undefined,
      ),
    )
  }, [activeReading])

  const isAirAqi =
    category === 'air' &&
    activeReading !== null &&
    AIR_AQI_GRANULARITY_CODES.has(activeReading.granularity)

  const encodedSlug = encodeSlugSegment(slug)
  const catConfig = CATEGORY_CONFIGS[category]

  if (loading || authStatus === 'loading') {
    return (
      <div className="container page-section">
        <LoadingState />
      </div>
    )
  }

  if (error) {
    return (
      <div className="container page-section">
        <Breadcrumbs
          items={[
            { label: t.nav.home, to: '/' },
            { label: t.categories[category].title, to: catConfig.routePath },
            { label: slug },
          ]}
        />
        {error instanceof ApiError && error.kind === 'unauthorized' ? (
          <AuthRequiredState description={t.auth.authRequiredCategoryDesc} />
        ) : error instanceof ApiError && error.kind === 'forbidden' ? (
          <AccessDeniedState backTo={catConfig.routePath} backLabel={t.auth.backToList} />
        ) : (
          <ErrorState error={error} onRetry={() => void loadStation(true)} />
        )}
      </div>
    )
  }

  if (!station) {
    return (
      <div className="container page-section">
        <EmptyState title={t.common.notFoundTitle} />
      </div>
    )
  }

  const aqiBand = isAirAqi ? getAqiBand(activeReading?.data?.aqi) : null

  return (
    <div className="container page-section">
      <Breadcrumbs
        items={[
          { label: t.nav.home, to: '/' },
          { label: t.categories[category].title, to: catConfig.routePath },
          { label: stationTitle },
        ]}
      />

      <div className="page-header">
        <div className="page-header__main">
          <h1 className="page-header__title">
            <span>{stationTitle}</span>
            <span className="badge badge--primary">{t.categories[category].short}</span>
            {station.device.device_type ? (
              <span className="badge badge--neutral ltr-num">
                {station.device.device_type}
              </span>
            ) : null}
          </h1>
          <p className="page-header__subtitle">
            {formatLocationLabel(station.device.province, station.device.city)}
            {activeReading?.created_datetime ? (
              <>
                {' • '}
                {t.monitoring.lastUpdate}:{' '}
                <span className="ltr-num">
                  {formatBackendTimestamp(activeReading.created_datetime, lang)}
                </span>
              </>
            ) : null}
          </p>
        </div>

        <div className="page-header__actions">
          {station.mode === 'private' ? (
            <>
              <Link
                to={`/history/${category}/${encodedSlug}`}
                className="btn btn--dark"
              >
                <IconTable size={16} />
                <span>{t.monitoring.history}</span>
              </Link>
              <Link
                to={`/charts/${category}/${encodedSlug}`}
                className="btn btn--accent"
              >
                <IconChart size={16} />
                <span>{t.monitoring.charts}</span>
              </Link>
            </>
          ) : null}
          {category === 'air' ? (
            <Link to={`/Urban-TV/${encodedSlug}`} className="btn btn--outline">
              <IconTv size={16} />
              <span>{t.monitoring.urbanTv}</span>
            </Link>
          ) : null}
          <button
            type="button"
            className="btn btn--outline"
            onClick={() => void loadStation(true)}
          >
            <IconRefresh size={16} />
            <span>{t.monitoring.refresh}</span>
          </button>
        </div>
      </div>

      {isAuthenticated && accessibleStations.length > 1 ? (
        <div style={{ maxWidth: 380, marginBottom: '1rem' }}>
          <StationSelector
            stations={accessibleStations}
            selectedSlug={slug}
            onSelect={(next) =>
              navigate(`/station/${next.category}/${encodeSlugSegment(next.slug)}`)
            }
          />
        </div>
      ) : null}

      {station.mode === 'public' ? (
        <div style={{ marginBottom: '1rem' }}>
          <FormNotice
            variant="info"
            message={
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.65rem' }}>
                <span>
                  {station.deniedPrivate
                    ? t.monitoring.noPrivateHistoryNote
                    : t.monitoring.publicSnapshotNote}
                </span>
                {!isAuthenticated ? (
                  <Link to="/login" className="btn btn--primary btn--sm">
                    {t.auth.signInNow}
                  </Link>
                ) : null}
              </div>
            }
          />
        </div>
      ) : null}

      {station.granularities.length > 0 ? (
        <div style={{ marginBottom: '1rem' }}>
          <GranularityTabs
            ariaLabel={t.station.granularityLabel}
            value={activeReading?.granularity ?? station.granularities[0].granularity}
            onChange={(next) => setSelectedGranularity(next)}
            options={station.granularities.map((g) => ({
              value: g.granularity,
              label: getGranularityLabelByCode(g.granularity, t),
            }))}
          />
        </div>
      ) : null}

      {isAirAqi && aqiBand && activeReading ? (
        <div
          className="station-summary-banner"
          style={{ backgroundColor: aqiBand.softBg, borderColor: `${aqiBand.color}55` }}
        >
          <div className="station-summary-banner__left">
            <img
              src={aqiBand.faceIcon}
              alt={getAqiLabel(aqiBand, t)}
              className="station-summary-banner__face"
            />
            <div>
              <div style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)' }}>
                {getGranularityLabelByCode(activeReading.granularity, t)}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginTop: 4 }}>
                <AqiBadge value={activeReading.data?.aqi} showLabel large />
              </div>
            </div>
          </div>

          {activeReading.data?.main_pollutant ? (
            <div style={{ textAlign: 'end' }}>
              <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
                {t.metrics.main_pollutant}
              </div>
              <strong className="ltr-num" style={{ fontSize: '1.2rem' }}>
                {String(activeReading.data.main_pollutant)}
              </strong>
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="station-hero-grid">
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">{t.station.measurements}</h2>
            {activeReading ? (
              <span className="badge badge--neutral">
                {getGranularityLabelByCode(activeReading.granularity, t)}
              </span>
            ) : null}
          </div>
          <div className="card__body">
            {sortedMetricKeys.length === 0 ? (
              <p style={{ color: 'var(--color-text-muted)' }}>{t.station.noMeasurements}</p>
            ) : (
              <div className="metrics-grid">
                {sortedMetricKeys.map((key) => {
                  const meta = getMetricMeta(key)
                  const raw = activeReading?.data?.[key]
                  return (
                    <div key={key} className="metric-tile">
                      <span className="metric-tile__label">{getMetricLabel(key, t)}</span>
                      {meta.isAqi ? (
                        <div>
                          <AqiBadge value={raw} />
                        </div>
                      ) : meta.isText ? (
                        <span className="metric-tile__value">{raw ? String(raw) : '—'}</span>
                      ) : (
                        <span className="metric-tile__value">
                          {formatNumber(raw)}
                          {meta.unit && raw != null ? (
                            <span className="metric-tile__unit">{meta.unit}</span>
                          ) : null}
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {typeof station.device.latitude === 'number' &&
          typeof station.device.longitude === 'number' ? (
            <MonitoringMap
              category={category}
              granularity={
                (activeReading?.granularity ?? catConfig.defaultLatestGranularity) as GranularityCode
              }
              items={mapItem}
              isAuthenticated={isAuthenticated}
              compact
              singleStationMode
            />
          ) : (
            <div className="card card__body" style={{ color: 'var(--color-text-muted)' }}>
              {t.monitoring.noCoordinates}
            </div>
          )}

          {isAirAqi && activeReading?.data ? (
            <div className="card">
              <div className="card__header">
                <h2 className="card__title">{t.station.pollutantAqiChart}</h2>
              </div>
              <div className="card__body">
                <PollutantBarChart data={activeReading.data} />
              </div>
            </div>
          ) : null}
        </div>
      </div>

      {isAirAqi ? (
        <div style={{ marginBottom: '1.15rem' }}>
          <AqiLegend />
        </div>
      ) : null}

      {station.subDevices.length > 0 ? (
        <section className="card">
          <div className="card__header">
            <h2 className="card__title">{t.station.subDevicesSection}</h2>
          </div>
          <div className="card__body" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {station.subDevices.map((sub) => {
              const latestSub = sub.readings[0]
              const subParam = sub.device_type === 'KIT' ? 'kit' : 'multi_gas'
              const subKeys = latestSub?.data ? sortMetricKeys(Object.keys(latestSub.data)) : []
              return (
                <div
                  key={sub.id}
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '0.95rem',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.75rem',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '0.5rem',
                    }}
                  >
                    <div>
                      <strong>{t.subDevices[sub.device_type]}</strong>
                      {latestSub?.created_datetime ? (
                        <span
                          className="ltr-num"
                          style={{
                            marginInlineStart: '0.65rem',
                            fontSize: '0.8rem',
                            color: 'var(--color-text-muted)',
                          }}
                        >
                          {formatBackendTimestamp(latestSub.created_datetime, lang)}
                        </span>
                      ) : null}
                    </div>
                    <div style={{ display: 'flex', gap: '0.4rem' }}>
                      <Link
                        to={`/history/${category}/${encodedSlug}?sub=${subParam}`}
                        className="btn btn--outline btn--sm"
                      >
                        <IconTable size={14} />
                        <span>{t.monitoring.history}</span>
                      </Link>
                      <Link
                        to={`/charts/${category}/${encodedSlug}?sub=${subParam}`}
                        className="btn btn--accent btn--sm"
                      >
                        <IconChart size={14} />
                        <span>{t.monitoring.charts}</span>
                      </Link>
                    </div>
                  </div>

                  {subKeys.length > 0 ? (
                    <div className="metrics-grid">
                      {subKeys.map((k) => {
                        const meta = getMetricMeta(k)
                        const val = latestSub?.data?.[k]
                        return (
                          <div key={k} className="metric-tile">
                            <span className="metric-tile__label">{getMetricLabel(k, t)}</span>
                            <span className="metric-tile__value">
                              {formatNumber(val)}
                              {meta.unit && val != null ? (
                                <span className="metric-tile__unit">{meta.unit}</span>
                              ) : null}
                            </span>
                          </div>
                        )
                      })}
                    </div>
                  ) : (
                    <p style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
                      {t.station.noMeasurements}
                    </p>
                  )}
                </div>
              )
            })}
          </div>
        </section>
      ) : null}
    </div>
  )
}
