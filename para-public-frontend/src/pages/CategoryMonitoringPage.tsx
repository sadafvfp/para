import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { ApiError } from '../api/client'
import { fetchCategoryLatest } from '../api/monitoring'
import { useAuth } from '../auth/AuthContext'
import { AqiBadge, AqiLegend, SoundLeqBadge } from '../components/monitoring/AqiBadge'
import { GranularityTabs } from '../components/monitoring/GranularityTabs'
import { MonitoringMap } from '../components/monitoring/MonitoringMap'
import { Breadcrumbs } from '../components/ui/Breadcrumbs'
import { DataTable, type DataTableColumn, type SortState } from '../components/ui/DataTable'
import { FormNotice } from '../components/ui/FormNotice'
import { IconChart, IconRefresh, IconTable, IconTv } from '../components/ui/Icons'
import { SearchableSelect } from '../components/ui/SearchableSelect'
import { AuthRequiredState, ErrorState } from '../components/ui/StateViews'
import { AIR_AQI_GRANULARITY_CODES, CATEGORY_CONFIGS } from '../domain/categories'
import { getMetricLabelWithUnit, getMetricMeta } from '../domain/metrics'
import { GRANULARITY, type DeviceCategory, type GranularityCode, type LatestItem } from '../domain/types'
import { useAccessibleStations } from '../hooks/useAccessibleStations'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'
import {
  compareStations,
  encodeSlugSegment,
  formatNumber,
  formatStationTitle,
} from '../utils/format'
import { formatBackendTimestamp, parsePersianDateTime } from '../utils/jalaali'

const AUTO_REFRESH_MS = 15 * 60 * 1000

export function CategoryMonitoringPage({ category }: { category: DeviceCategory }) {
  const config = CATEGORY_CONFIGS[category]
  const { isAuthenticated } = useAuth()
  const { lang, t } = useI18n()
  useDocumentTitle(t.categories[category].title)

  const [granularity, setGranularity] = useState<GranularityCode>(config.defaultLatestGranularity)
  const [mineOnly, setMineOnly] = useState(false)
  const [items, setItems] = useState<LatestItem[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const [search, setSearch] = useState('')
  const [province, setProvince] = useState('')
  const [city, setCity] = useState('')
  const [sort, setSort] = useState<SortState>(null)

  const { stations: accessibleStations } = useAccessibleStations(category)

  const accessibleSlugs = useMemo(
    () => new Set(accessibleStations.map((s) => s.slug)),
    [accessibleStations],
  )

  // Reset state when switching categories
  useEffect(() => {
    setGranularity(config.defaultLatestGranularity)
    setMineOnly(false)
    setSearch('')
    setProvince('')
    setCity('')
    setSort(null)
  }, [category, config.defaultLatestGranularity])

  const loadData = useCallback(
    async (isReload = false) => {
      if (isReload) {
        setRefreshing(true)
      } else {
        setLoading(true)
      }
      setError(null)
      try {
        const result = await fetchCategoryLatest(category, {
          granularity,
          mine: isAuthenticated && mineOnly,
          cache: isReload ? 'reload' : 'default',
          notifyOnUnauthorized: false,
        })
        setItems(result)
      } catch (err) {
        setError(err)
        if (!isReload) {
          setItems([])
        }
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [category, granularity, isAuthenticated, mineOnly],
  )

  useEffect(() => {
    void loadData(false)
  }, [loadData])

  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadData(true)
    }, AUTO_REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [loadData])

  const provinceOptions = useMemo(() => {
    const set = new Set<string>()
    for (const item of items) {
      const p = item.device.province?.trim()
      if (p) set.add(p)
    }
    return [...set]
      .sort((a, b) => a.localeCompare(b, lang === 'fa' ? 'fa-IR' : 'en-US'))
      .map((p) => ({ value: p, label: p }))
  }, [items, lang])

  const cityOptions = useMemo(() => {
    const set = new Set<string>()
    for (const item of items) {
      if (province && item.device.province?.trim() !== province) continue
      const c = item.device.city?.trim()
      if (c) set.add(c)
    }
    return [...set]
      .sort((a, b) => a.localeCompare(b, lang === 'fa' ? 'fa-IR' : 'en-US'))
      .map((c) => ({ value: c, label: c }))
  }, [items, province, lang])

  const effectiveCity =
    city && cityOptions.some((o) => o.value === city) ? city : ''

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase()
    const base = items.filter((item) => {
      if (province && item.device.province?.trim() !== province) return false
      if (effectiveCity && item.device.city?.trim() !== effectiveCity) return false
      if (q) {
        const hay = `${item.device.station_name ?? ''} ${item.device.city ?? ''} ${item.device.province ?? ''} ${item.sub_device_type ?? ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })

    const sorted = [...base]
    if (!sort) {
      sorted.sort((a, b) => compareStations(a.device, b.device, lang))
      return sorted
    }

    const dir = sort.direction === 'asc' ? 1 : -1
    const loc = lang === 'fa' ? 'fa-IR' : 'en-US'
    sorted.sort((a, b) => {
      if (sort.key === 'station_name') {
        return dir * (a.device.station_name ?? '').localeCompare(b.device.station_name ?? '', loc)
      }
      if (sort.key === 'province') {
        return dir * (a.device.province ?? '').localeCompare(b.device.province ?? '', loc)
      }
      if (sort.key === 'city') {
        return dir * (a.device.city ?? '').localeCompare(b.device.city ?? '', loc)
      }
      if (sort.key === 'created_datetime') {
        const ta = parsePersianDateTime(a.created_datetime)?.getTime() ?? -1
        const tb = parsePersianDateTime(b.created_datetime)?.getTime() ?? -1
        return dir * (ta - tb)
      }
      const va = Number(a.data?.[sort.key])
      const vb = Number(b.data?.[sort.key])
      const aValid = Number.isFinite(va)
      const bValid = Number.isFinite(vb)
      if (!aValid && !bValid) return 0
      if (!aValid) return 1
      if (!bValid) return -1
      return dir * (va - vb)
    })
    return sorted
  }, [items, province, effectiveCity, search, sort, lang])

  const isAirAqi = category === 'air' && AIR_AQI_GRANULARITY_CODES.has(granularity)
  const metricKeys = useMemo(() => {
    const preferred = config.latestTableMetrics(granularity)
    // Only show columns that have data on at least one row (keeping primary columns visible)
    if (filteredItems.length === 0) return [...preferred]
    const present = preferred.filter((key) =>
      filteredItems.some((row) => row.data && key in row.data),
    )
    return present.length > 0 ? present : [...preferred.slice(0, 4)]
  }, [config, granularity, filteredItems])

  const columns = useMemo<DataTableColumn<LatestItem>[]>(() => {
    const baseCols: DataTableColumn<LatestItem>[] = [
      {
        key: 'province',
        header: t.monitoring.provinceLabel,
        sortable: true,
        hideOnMobile: true,
        render: (row) => row.device.province ?? '—',
      },
      {
        key: 'city',
        header: t.monitoring.cityLabel,
        sortable: true,
        hideOnMobile: true,
        render: (row) => row.device.city ?? '—',
      },
      {
        key: 'station_name',
        header: t.monitoring.stationName,
        sortable: true,
        render: (row) => (
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
            <Link
              to={`/station/${category}/${encodeSlugSegment(row.device.slug)}`}
              style={{ fontWeight: 700, color: 'var(--color-text)' }}
            >
              {formatStationTitle(row.device.station_name, lang)}
            </Link>
            {row.sub_device_type ? (
              <span className="badge badge--accent">
                {t.subDevices[row.sub_device_type]}
              </span>
            ) : null}
          </div>
        ),
      },
    ]

    const metricCols: DataTableColumn<LatestItem>[] = metricKeys.map((key) => {
      const meta = getMetricMeta(key)
      return {
        key,
        header: getMetricLabelWithUnit(key, t),
        sortable: !meta.isText,
        numeric: !meta.isText && !meta.isAqi,
        alignCenter: true,
        render: (row) => {
          const val = row.data?.[key]
          if (key === 'aqi' && isAirAqi) {
            return <AqiBadge value={val} />
          }
          if (
            category === 'sound' &&
            (key === 'leq' || key === 'spl' || key === 'daytime_leq' || key === 'nighttime_leq')
          ) {
            const isNight = granularity === GRANULARITY.NIGHTTIME || key === 'nighttime_leq'
            return <SoundLeqBadge value={val} isNighttime={isNight} unit="" />
          }
          if (meta.isText) {
            return val ? <span className="badge badge--neutral ltr-num">{String(val)}</span> : '—'
          }
          return formatNumber(val)
        },
      }
    })

    const tailCols: DataTableColumn<LatestItem>[] = [
      {
        key: 'created_datetime',
        header: t.monitoring.lastUpdate,
        sortable: true,
        numeric: true,
        render: (row) =>
          formatBackendTimestamp(row.created_datetime, lang, { showSeconds: false }),
      },
      {
        key: 'actions',
        header: t.monitoring.actions,
        alignCenter: true,
        render: (row) => {
          const encoded = encodeSlugSegment(row.device.slug)
          const hasPrivateAccess =
            isAuthenticated && accessibleSlugs.has(row.device.slug)
          const subQuery = row.sub_device_type
            ? `?sub=${row.sub_device_type === 'KIT' ? 'kit' : 'multi_gas'}`
            : ''
          return (
            <div style={{ display: 'inline-flex', gap: '0.35rem', flexWrap: 'wrap' }}>
              <Link
                to={`/station/${category}/${encoded}`}
                className="btn btn--dark btn--sm"
              >
                {t.monitoring.viewDetails}
              </Link>
              {hasPrivateAccess ? (
                <>
                  <Link
                    to={`/history/${category}/${encoded}${subQuery}`}
                    className="btn btn--outline btn--sm"
                    title={t.monitoring.history}
                  >
                    <IconTable size={14} />
                    <span>{t.monitoring.history}</span>
                  </Link>
                  <Link
                    to={`/charts/${category}/${encoded}${subQuery}`}
                    className="btn btn--accent btn--sm"
                    title={t.monitoring.charts}
                  >
                    <IconChart size={14} />
                    <span>{t.monitoring.charts}</span>
                  </Link>
                </>
              ) : null}
              {category === 'air' && !row.sub_device_type ? (
                <Link
                  to={`/Urban-TV/${encoded}`}
                  className="btn btn--ghost btn--sm"
                  title={t.monitoring.urbanTv}
                  aria-label={t.monitoring.urbanTv}
                >
                  <IconTv size={15} />
                </Link>
              ) : null}
            </div>
          )
        },
      },
    ]

    return [...baseCols, ...metricCols, ...tailCols]
  }, [category, granularity, isAirAqi, isAuthenticated, accessibleSlugs, metricKeys, lang, t])

  const granularityOptions = useMemo(
    () =>
      config.latestGranularities.map((g) => ({
        value: g.code,
        label: t.granularities[g.labelKey],
        locked: g.requiresAuth && !isAuthenticated,
      })),
    [config.latestGranularities, isAuthenticated, t],
  )

  const isUnauthorizedError = error instanceof ApiError && error.kind === 'unauthorized'
  const showMineCheckbox =
    isAuthenticated && (category === 'air' || category === 'sound') && granularity !== GRANULARITY.THREE_MINUTE

  return (
    <div className="container page-section">
      <Breadcrumbs
        items={[
          { label: t.nav.home, to: '/' },
          { label: t.categories[category].title },
        ]}
      />

      <div className="page-header">
        <div className="page-header__main">
          <h1 className="page-header__title">
            <span>{t.categories[category].title}</span>
            {!loading && !error ? (
              <span className="badge badge--primary ltr-num">
                {filteredItems.length} {t.monitoring.stationCount}
              </span>
            ) : null}
          </h1>
          <p className="page-header__subtitle">{t.monitoring.tehranTimeNote}</p>
        </div>

        <div className="page-header__actions">
          <button
            type="button"
            className="btn btn--outline"
            disabled={loading || refreshing}
            onClick={() => void loadData(true)}
          >
            <IconRefresh size={16} className={refreshing ? 'spin' : undefined} />
            <span>{t.monitoring.refresh}</span>
          </button>
        </div>
      </div>

      <div className="monitor-controls">
        <div className="monitor-controls__top">
          {granularityOptions.length > 1 ? (
            <GranularityTabs
              options={granularityOptions}
              value={granularity}
              onChange={(next) => setGranularity(next)}
              ariaLabel={t.station.granularityLabel}
            />
          ) : null}

          {showMineCheckbox ? (
            <label className="toggle-check">
              <input
                type="checkbox"
                checked={mineOnly}
                onChange={(e) => setMineOnly(e.target.checked)}
              />
              <span>{t.monitoring.myStationsOnly}</span>
            </label>
          ) : null}
        </div>

        {category === 'air' && !isAirAqi ? (
          <FormNotice variant="info" message={t.monitoring.aqiOnlyNote} />
        ) : null}

        {isAirAqi ? <AqiLegend /> : null}
      </div>

      {isUnauthorizedError ? (
        <AuthRequiredState description={t.auth.authRequiredCategoryDesc} />
      ) : error && items.length === 0 ? (
        <ErrorState error={error} onRetry={() => void loadData(true)} />
      ) : (
        <div className="monitor-stack">
          <div className="card" style={{ padding: '0.9rem 1rem' }}>
            <div className="monitor-filters-row">
              <div className="form-field">
                <label className="form-label" htmlFor="monitor-search">
                  {t.monitoring.stationName}
                </label>
                <input
                  id="monitor-search"
                  type="search"
                  className="form-input"
                  placeholder={t.monitoring.searchPlaceholder}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>

              <SearchableSelect
                label={t.monitoring.provinceLabel}
                placeholder={t.monitoring.allProvinces}
                options={provinceOptions}
                value={province}
                onChange={setProvince}
                clearable
              />

              <SearchableSelect
                label={t.monitoring.cityLabel}
                placeholder={t.monitoring.allCities}
                options={cityOptions}
                value={effectiveCity}
                onChange={setCity}
                clearable
              />

              <button
                type="button"
                className="btn btn--ghost"
                disabled={!search && !province && !city}
                onClick={() => {
                  setSearch('')
                  setProvince('')
                  setCity('')
                }}
              >
                {t.monitoring.resetFilters}
              </button>
            </div>
          </div>

          <MonitoringMap
            category={category}
            granularity={granularity}
            items={filteredItems}
            isAuthenticated={isAuthenticated}
            accessibleSlugs={accessibleSlugs}
          />

          <DataTable
            columns={columns}
            rows={filteredItems}
            getRowKey={(row, idx) =>
              `${row.device.slug}-${row.sub_device_type ?? 'main'}-${idx}`
            }
            loading={loading}
            refreshing={refreshing}
            error={error}
            onRetry={() => void loadData(true)}
            sort={sort}
            onSortChange={setSort}
            emptyTitle={t.monitoring.noStations}
            maxVisibleRows={14}
          />
        </div>
      )}
    </div>
  )
}
