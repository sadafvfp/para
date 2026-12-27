import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { fetchStationHistory } from '../api/monitoring'
import { AqiLegend } from '../components/monitoring/AqiBadge'
import { GranularityTabs } from '../components/monitoring/GranularityTabs'
import { StationSelector } from '../components/monitoring/StationSelector'
import { TimeSeriesChart, type ChartMode } from '../components/monitoring/TimeSeriesChart'
import { Breadcrumbs } from '../components/ui/Breadcrumbs'
import { ColumnSelector } from '../components/ui/ColumnSelector'
import { DateRangeFilter } from '../components/ui/DateRangeFilter'
import { FilterPanel } from '../components/ui/FilterPanel'
import { FormNotice } from '../components/ui/FormNotice'
import { IconDownload, IconRefresh, IconSpinner, IconTable } from '../components/ui/Icons'
import { ErrorState, LoadingState } from '../components/ui/StateViews'
import {
  CATEGORY_CONFIGS,
  getHistoryGranularityConfig,
  isDeviceCategory,
} from '../domain/categories'
import {
  getMetricLabelWithUnit,
  groupMetricKeys,
  isPlottableMetric,
  sortMetricKeys,
} from '../domain/metrics'
import type { DeviceCategory, HistoryRow, SubDeviceType } from '../domain/types'
import { useAccessibleStations } from '../hooks/useAccessibleStations'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useStationQueryState } from '../hooks/useStationQueryState'
import { useI18n } from '../i18n/LanguageContext'
import {
  encodeSlugSegment,
  formatLocationLabel,
  formatStationTitle,
  safeDecodeSlug,
} from '../utils/format'

function pickDefaultSeries(
  availableKeys: readonly string[],
  category: DeviceCategory,
  hasAqi: boolean,
): string[] {
  const set = new Set(availableKeys)
  const preferred: string[] =
    category === 'air'
      ? hasAqi
        ? ['aqi']
        : ['pm25', 'pm10']
      : category === 'sound'
        ? ['leq', 'spl', 'laeq_t']
        : category === 'weather'
          ? ['temperature', 'humidity']
          : category === 'stack'
            ? ['co', 'so2', 'no2', 'dust']
            : ['ph', 'temperature']

  const matched = preferred.filter((k) => set.has(k))
  if (matched.length > 0) return matched
  return availableKeys.slice(0, 2)
}

export function StationChartsPage() {
  const params = useParams<{ category?: string; slug?: string }>()
  const navigate = useNavigate()
  const { lang, t } = useI18n()

  const category: DeviceCategory = isDeviceCategory(params.category) ? params.category : 'air'
  const slug = safeDecodeSlug(params.slug)

  const { stations: accessibleStations } = useAccessibleStations()
  const query = useStationQueryState(category, slug)

  const stationName = query.detail
    ? formatStationTitle(query.detail.device.station_name, lang)
    : slug
  useDocumentTitle(`${t.history.chartsTitle} — ${stationName}`)

  const [rows, setRows] = useState<HistoryRow[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [chartMode, setChartMode] = useState<ChartMode>('line')
  const [selectedParams, setSelectedParams] = useState<string[] | null>(null)

  const loadSeries = useCallback(async () => {
    if (!slug) return
    if (rows.length > 0) setRefreshing(true)
    else setLoading(true)
    setError(null)
    try {
      const res = await fetchStationHistory({
        category,
        slug,
        granularity: query.applied.granularity,
        subDeviceType: query.applied.subDeviceType,
        startDate: query.applied.startDate,
        endDate: query.applied.endDate,
        ordering: 'created_datetime',
        page: 1,
        pageSize: 5000,
        cache: query.applied.forceReload ? 'reload' : 'default',
      })
      setRows(res.results)
    } catch (err) {
      setError(err)
      setRows([])
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category, slug, query.applied])

  useEffect(() => {
    void loadSeries()
  }, [loadSeries])

  useEffect(() => {
    setSelectedParams(null)
  }, [category, slug, query.applied.granularity, query.applied.subDeviceType])

  const appliedConfig = getHistoryGranularityConfig(category, query.applied.granularity)
  const hasAqi = !query.applied.subDeviceType && Boolean(appliedConfig.hasAqi)

  const plottableKeys = useMemo(() => {
    const keySet = new Set<string>()
    for (const row of rows) {
      for (const k of Object.keys(row)) {
        if (isPlottableMetric(k)) keySet.add(k)
      }
    }
    return sortMetricKeys([...keySet])
  }, [rows])

  const activeParams = useMemo(() => {
    if (selectedParams === null) {
      return pickDefaultSeries(plottableKeys, category, hasAqi)
    }
    const availableSet = new Set(plottableKeys)
    return selectedParams.filter((k) => availableSet.has(k))
  }, [selectedParams, plottableKeys, category, hasAqi])

  const paramGroups = useMemo(
    () =>
      groupMetricKeys(plottableKeys, t).map((g) => ({
        id: g.groupKey,
        title: g.title,
        items: g.keys.map((k) => ({ key: k, label: getMetricLabelWithUnit(k, t) })),
      })),
    [plottableKeys, t],
  )

  const sourceOptions = useMemo(() => {
    const list: { value: 'main' | SubDeviceType; label: string }[] = [
      { value: 'main', label: t.subDevices.mainStation },
    ]
    for (const sub of query.detail?.sub_devices ?? []) {
      list.push({ value: sub.device_type, label: t.subDevices[sub.device_type] })
    }
    return list
  }, [query.detail?.sub_devices, t])

  const encodedSlug = encodeSlugSegment(slug)
  const catConfig = CATEGORY_CONFIGS[category]

  return (
    <div className="container page-section">
      <Breadcrumbs
        items={[
          { label: t.nav.home, to: '/' },
          { label: t.categories[category].title, to: catConfig.routePath },
          { label: stationName, to: `/station/${category}/${encodedSlug}` },
          { label: t.monitoring.charts },
        ]}
      />

      <div className="page-header">
        <div className="page-header__main">
          <h1 className="page-header__title">
            <span>{t.history.chartsTitle}</span>
            <span className="badge badge--primary">{stationName}</span>
          </h1>
          <p className="page-header__subtitle">
            {query.detail
              ? formatLocationLabel(query.detail.device.province, query.detail.device.city)
              : ''}
            {' • '}
            {t.monitoring.tehranTimeNote}
          </p>
        </div>

        <div className="page-header__actions">
          <Link to={`/station/${category}/${encodedSlug}`} className="btn btn--outline">
            {t.monitoring.viewDetails}
          </Link>
          <Link
            to={`/history/${category}/${encodedSlug}${query.draftSubDevice ? `?sub=${query.draftSubDevice === 'KIT' ? 'kit' : 'multi_gas'}` : ''}`}
            className="btn btn--dark"
          >
            <IconTable size={16} />
            <span>{t.monitoring.history}</span>
          </Link>
        </div>
      </div>

      {accessibleStations.length > 1 ? (
        <div style={{ maxWidth: 380, marginBottom: '1rem' }}>
          <StationSelector
            stations={accessibleStations}
            selectedSlug={slug}
            onSelect={(next) =>
              navigate(`/charts/${next.category}/${encodeSlugSegment(next.slug)}`)
            }
          />
        </div>
      ) : null}

      {query.detailError && !query.detail ? (
        <ErrorState error={query.detailError} />
      ) : (
        <>
          <FilterPanel
            title={t.history.filtersTitle}
            actions={
              <>
                <div className="filter-panel__actions-group">
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={Boolean(query.validationError) || loading}
                    onClick={() => query.applyFilters(false)}
                  >
                    {t.monitoring.applyFilters}
                  </button>
                  <button
                    type="button"
                    className="btn btn--outline"
                    disabled={loading || refreshing}
                    onClick={() => query.applyFilters(true)}
                  >
                    <IconRefresh size={15} className={refreshing ? 'spin' : undefined} />
                    <span>{t.monitoring.refresh}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--ghost"
                    onClick={() => query.resetFilters()}
                  >
                    {t.monitoring.resetFilters}
                  </button>
                </div>

                <div className="filter-panel__actions-group">
                  <GranularityTabs
                    ariaLabel={t.history.chartType}
                    value={chartMode}
                    onChange={setChartMode}
                    options={[
                      { value: 'line', label: t.history.chartLine },
                      { value: 'bar', label: t.history.chartBar },
                    ]}
                  />
                  <button
                    type="button"
                    className="btn btn--excel"
                    disabled={
                      query.excelLoading ||
                      query.hasUnappliedChanges ||
                      Boolean(query.validationError)
                    }
                    onClick={() => void query.exportExcel('created_datetime')}
                  >
                    {query.excelLoading ? (
                      <IconSpinner size={15} />
                    ) : (
                      <IconDownload size={15} />
                    )}
                    <span>
                      {query.excelLoading ? t.history.exportingExcel : t.history.exportExcel}
                    </span>
                  </button>
                </div>
              </>
            }
          >
            {sourceOptions.length > 1 ? (
              <div className="form-field">
                <span className="form-label">{t.history.dataSource}</span>
                <GranularityTabs
                  ariaLabel={t.history.dataSource}
                  options={sourceOptions}
                  value={query.draftSubDevice ?? 'main'}
                  onChange={(v) => query.changeSubDevice(v === 'main' ? null : v)}
                />
              </div>
            ) : null}

            {!query.draftSubDevice && query.allowedGranularities.length > 1 ? (
              <div className="form-field">
                <span className="form-label">{t.history.granularity}</span>
                <GranularityTabs
                  ariaLabel={t.history.granularity}
                  options={query.allowedGranularities.map((g) => ({
                    value: g.key,
                    label: t.granularities[g.labelKey],
                  }))}
                  value={query.draftGranularity}
                  onChange={(next) => query.changeGranularity(next)}
                />
              </div>
            ) : null}

            <DateRangeFilter
              idPrefix="charts"
              startDate={query.draftStart}
              endDate={query.draftEnd}
              granularityConfig={query.activeDraftConfig}
              onStartChange={query.setDraftStart}
              onEndChange={query.setDraftEnd}
              onPresetSelect={(s, e) => {
                query.setDraftStart(s)
                query.setDraftEnd(e)
              }}
            />

            {query.hasUnappliedChanges ? (
              <FormNotice variant="warning" message={t.history.unappliedChanges} />
            ) : null}
          </FilterPanel>

          {paramGroups.length > 0 ? (
            <FilterPanel title={t.history.parametersTitle} defaultOpen>
              <ColumnSelector
                title={t.history.parametersTitle}
                groups={paramGroups}
                selectedKeys={activeParams}
                onChange={(next) => setSelectedParams(next)}
              />
            </FilterPanel>
          ) : null}

          {hasAqi ? (
            <div style={{ marginBottom: '1rem' }}>
              <AqiLegend />
            </div>
          ) : null}

          <div className="card card__body">
            {loading && rows.length === 0 ? (
              <LoadingState />
            ) : error && rows.length === 0 ? (
              <ErrorState error={error} onRetry={() => void loadSeries()} />
            ) : (
              <TimeSeriesChart
                rows={rows}
                seriesKeys={activeParams}
                category={category}
                granularity={query.applied.granularity}
                mode={chartMode}
              />
            )}
          </div>
        </>
      )}
    </div>
  )
}
