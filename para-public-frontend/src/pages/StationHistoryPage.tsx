import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { fetchStationHistory } from '../api/monitoring'
import { AqiBadge, AqiLegend } from '../components/monitoring/AqiBadge'
import { GranularityTabs } from '../components/monitoring/GranularityTabs'
import { StationSelector } from '../components/monitoring/StationSelector'
import { Breadcrumbs } from '../components/ui/Breadcrumbs'
import { ColumnSelector } from '../components/ui/ColumnSelector'
import { DataTable, type DataTableColumn, type SortState } from '../components/ui/DataTable'
import { DateRangeFilter } from '../components/ui/DateRangeFilter'
import { FilterPanel } from '../components/ui/FilterPanel'
import { FormNotice } from '../components/ui/FormNotice'
import { IconChart, IconDownload, IconRefresh, IconSpinner } from '../components/ui/Icons'
import { ErrorState } from '../components/ui/StateViews'
import { TablePagination } from '../components/ui/TablePagination'
import {
  CATEGORY_CONFIGS,
  getHistoryGranularityConfig,
  isDeviceCategory,
} from '../domain/categories'
import {
  getMetricLabelWithUnit,
  getMetricMeta,
  groupMetricKeys,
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
  formatNumber,
  formatStationTitle,
  safeDecodeSlug,
} from '../utils/format'
import { formatBackendTimestamp } from '../utils/jalaali'

function isRowEmpty(row: HistoryRow): boolean {
  for (const [k, v] of Object.entries(row)) {
    if (k === 'persian_datetime' || k === 'main_pollutant') continue
    if (v !== null && v !== undefined && v !== '') return false
  }
  return true
}

export function StationHistoryPage() {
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
  useDocumentTitle(`${t.history.title} — ${stationName}`)

  const [rows, setRows] = useState<HistoryRow[]>([])
  const [totalCount, setTotalCount] = useState(0)
  const [hasNext, setHasNext] = useState(false)
  const [hasPrevious, setHasPrevious] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [sort, setSort] = useState<SortState>({ key: 'created_datetime', direction: 'desc' })
  const [hideEmpty, setHideEmpty] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const [selectedColumns, setSelectedColumns] = useState<string[] | null>(null)

  const orderingParam = useMemo(() => {
    if (!sort) return '-created_datetime'
    return sort.direction === 'desc' ? `-${sort.key}` : sort.key
  }, [sort])

  const loadHistory = useCallback(async () => {
    if (!slug) return
    if (rows.length > 0) {
      setRefreshing(true)
    } else {
      setLoading(true)
    }
    setError(null)
    try {
      const res = await fetchStationHistory({
        category,
        slug,
        granularity: query.applied.granularity,
        subDeviceType: query.applied.subDeviceType,
        startDate: query.applied.startDate,
        endDate: query.applied.endDate,
        ordering: orderingParam,
        page,
        pageSize,
        cache: query.applied.forceReload ? 'reload' : 'default',
      })
      setRows(res.results)
      setTotalCount(res.count)
      setHasNext(Boolean(res.next))
      setHasPrevious(Boolean(res.previous))
    } catch (err) {
      setError(err)
      setRows([])
      setTotalCount(0)
      setHasNext(false)
      setHasPrevious(false)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category, slug, query.applied, orderingParam, page, pageSize])

  useEffect(() => {
    void loadHistory()
  }, [loadHistory])

  // Reset page & column selection when applied granularity/subdevice/station changes
  useEffect(() => {
    setPage(1)
    setSelectedColumns(null)
  }, [category, slug, query.applied.granularity, query.applied.subDeviceType])

  const availableMetricKeys = useMemo(() => {
    const keySet = new Set<string>()
    for (const row of rows) {
      for (const k of Object.keys(row)) {
        if (k !== 'persian_datetime') {
          keySet.add(k)
        }
      }
    }
    return sortMetricKeys([...keySet])
  }, [rows])

  const activeColumnKeys = useMemo(() => {
    if (selectedColumns === null) return availableMetricKeys
    const availableSet = new Set(availableMetricKeys)
    return selectedColumns.filter((k) => availableSet.has(k))
  }, [selectedColumns, availableMetricKeys])

  const columnGroups = useMemo(
    () =>
      groupMetricKeys(availableMetricKeys, t).map((g) => ({
        id: g.groupKey,
        title: g.title,
        items: g.keys.map((k) => ({ key: k, label: getMetricLabelWithUnit(k, t) })),
      })),
    [availableMetricKeys, t],
  )

  const visibleRows = useMemo(
    () => (hideEmpty ? rows.filter((r) => !isRowEmpty(r)) : rows),
    [rows, hideEmpty],
  )

  const appliedConfig = getHistoryGranularityConfig(category, query.applied.granularity)
  const hasAqi = !query.applied.subDeviceType && Boolean(appliedConfig.hasAqi)

  const tableColumns = useMemo<DataTableColumn<HistoryRow>[]>(() => {
    const dtCol: DataTableColumn<HistoryRow> = {
      key: 'created_datetime',
      header: t.history.datetimeCol,
      sortable: true,
      numeric: true,
      render: (row) => formatBackendTimestamp(row.persian_datetime, lang),
    }

    const metricCols: DataTableColumn<HistoryRow>[] = activeColumnKeys.map((key) => {
      const meta = getMetricMeta(key)
      return {
        key,
        header: getMetricLabelWithUnit(key, t),
        sortable: !meta.isText && !meta.isAqi,
        numeric: !meta.isText && !meta.isAqi,
        alignCenter: true,
        render: (row) => {
          const val = row[key]
          if (meta.isAqi && hasAqi) {
            return <AqiBadge value={val} />
          }
          if (meta.isText) {
            return val ? <span className="badge badge--neutral ltr-num">{String(val)}</span> : '—'
          }
          return formatNumber(val)
        },
      }
    })

    return [dtCol, ...metricCols]
  }, [activeColumnKeys, hasAqi, lang, t])

  const encodedSlug = encodeSlugSegment(slug)
  const catConfig = CATEGORY_CONFIGS[category]

  const sourceOptions = useMemo(() => {
    const list: { value: 'main' | SubDeviceType; label: string }[] = [
      { value: 'main', label: t.subDevices.mainStation },
    ]
    for (const sub of query.detail?.sub_devices ?? []) {
      list.push({
        value: sub.device_type,
        label: t.subDevices[sub.device_type],
      })
    }
    return list
  }, [query.detail?.sub_devices, t])

  return (
    <div className="container page-section">
      <Breadcrumbs
        items={[
          { label: t.nav.home, to: '/' },
          { label: t.categories[category].title, to: catConfig.routePath },
          { label: stationName, to: `/station/${category}/${encodedSlug}` },
          { label: t.monitoring.history },
        ]}
      />

      <div className="page-header">
        <div className="page-header__main">
          <h1 className="page-header__title">
            <span>{t.history.title}</span>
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
            to={`/charts/${category}/${encodedSlug}${query.draftSubDevice ? `?sub=${query.draftSubDevice === 'KIT' ? 'kit' : 'multi_gas'}` : ''}`}
            className="btn btn--accent"
          >
            <IconChart size={16} />
            <span>{t.monitoring.charts}</span>
          </Link>
        </div>
      </div>

      {accessibleStations.length > 1 ? (
        <div style={{ maxWidth: 380, marginBottom: '1rem' }}>
          <StationSelector
            stations={accessibleStations}
            selectedSlug={slug}
            onSelect={(next) =>
              navigate(`/history/${next.category}/${encodeSlugSegment(next.slug)}`)
            }
          />
        </div>
      ) : null}

      {query.detailError && !query.detail ? (
        <ErrorState error={query.detailError} />
      ) : (
        <>
          {category === 'sound' && query.detail?.device.device_type === 'OSPLC1' ? (
            <div style={{ marginBottom: '0.9rem' }}>
              <FormNotice variant="info" message={t.monitoring.osplc1OnlineOnlyNote} />
            </div>
          ) : null}

          <FilterPanel
            title={t.history.filtersTitle}
            headerExtra={
              query.hasUnappliedChanges ? (
                <span className="badge badge--warning">{t.monitoring.applyFilters}</span>
              ) : null
            }
            actions={
              <>
                <div className="filter-panel__actions-group">
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={Boolean(query.validationError) || loading}
                    onClick={() => {
                      setPage(1)
                      query.applyFilters(false)
                    }}
                  >
                    {t.monitoring.applyFilters}
                  </button>
                  <button
                    type="button"
                    className="btn btn--outline"
                    disabled={loading || refreshing}
                    onClick={() => {
                      setPage(1)
                      query.applyFilters(true)
                    }}
                  >
                    <IconRefresh size={15} className={refreshing ? 'spin' : undefined} />
                    <span>{t.monitoring.refresh}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--ghost"
                    onClick={() => {
                      setPage(1)
                      query.resetFilters()
                    }}
                  >
                    {t.monitoring.resetFilters}
                  </button>
                </div>

                <div className="filter-panel__actions-group">
                  <button
                    type="button"
                    className="btn btn--excel"
                    disabled={
                      query.excelLoading ||
                      query.hasUnappliedChanges ||
                      Boolean(query.validationError)
                    }
                    title={query.hasUnappliedChanges ? t.history.unappliedChanges : undefined}
                    onClick={() => void query.exportExcel(orderingParam)}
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
              idPrefix="history"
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

            <div className="filter-panel__grid">
              <div className="form-field">
                <label className="form-label" htmlFor="history-order">
                  {t.history.ordering}
                </label>
                <select
                  id="history-order"
                  className="form-select"
                  value={sort?.key === 'created_datetime' && sort.direction === 'asc' ? 'asc' : 'desc'}
                  onChange={(e) => {
                    setPage(1)
                    setSort({
                      key: 'created_datetime',
                      direction: e.target.value === 'asc' ? 'asc' : 'desc',
                    })
                  }}
                >
                  <option value="desc">{t.history.newestFirst}</option>
                  <option value="asc">{t.history.oldestFirst}</option>
                </select>
              </div>

              <label className="toggle-check" style={{ paddingBottom: '0.4rem' }}>
                <input
                  type="checkbox"
                  checked={hideEmpty}
                  onChange={(e) => setHideEmpty(e.target.checked)}
                />
                <span>{t.history.hideEmptyRows}</span>
              </label>
            </div>

            {query.hasUnappliedChanges ? (
              <FormNotice variant="warning" message={t.history.unappliedChanges} />
            ) : null}
          </FilterPanel>

          {columnGroups.length > 0 ? (
            <FilterPanel title={t.history.columnsTitle} defaultOpen={false}>
              <ColumnSelector
                title={t.history.columnsTitle}
                groups={columnGroups}
                selectedKeys={activeColumnKeys}
                onChange={(next) => setSelectedColumns(next)}
              />
            </FilterPanel>
          ) : null}

          {hasAqi ? (
            <div style={{ marginBottom: '1rem' }}>
              <AqiLegend />
            </div>
          ) : null}

          <DataTable
            columns={tableColumns}
            rows={visibleRows}
            getRowKey={(row, idx) => `${row.persian_datetime}-${idx}`}
            loading={loading}
            refreshing={refreshing}
            error={error}
            onRetry={() => void loadHistory()}
            sort={sort}
            onSortChange={(next) => {
              setPage(1)
              setSort(next)
            }}
            emptyTitle={t.history.noDataInRange}
            maxVisibleRows={18}
            topBar={
              <TablePagination
                page={page}
                pageSize={pageSize}
                totalCount={totalCount}
                hasNext={hasNext}
                hasPrevious={hasPrevious}
                recordLabel={t.history.recordsLabel}
                disabled={loading || refreshing}
                onPageChange={setPage}
                onPageSizeChange={(nextSize) => {
                  setPage(1)
                  setPageSize(nextSize)
                }}
              />
            }
          />
        </>
      )}
    </div>
  )
}
