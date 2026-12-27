import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { GranularityTabs } from '../components/monitoring/GranularityTabs'
import { Breadcrumbs } from '../components/ui/Breadcrumbs'
import { IconChart, IconRefresh, IconTable, IconTv } from '../components/ui/Icons'
import { SearchableSelect } from '../components/ui/SearchableSelect'
import { EmptyState, ErrorState, SkeletonGrid } from '../components/ui/StateViews'
import { CATEGORY_CONFIGS, CATEGORY_ORDER } from '../domain/categories'
import type { DeviceCategory } from '../domain/types'
import { useAccessibleStations } from '../hooks/useAccessibleStations'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'
import {
  compareStations,
  encodeSlugSegment,
  formatLocationLabel,
  formatStationTitle,
} from '../utils/format'

type CategoryFilter = 'all' | DeviceCategory

export function MyStationsPage() {
  const { lang, t } = useI18n()
  useDocumentTitle(t.myStations.title)

  const { stations, loading, error, reload } = useAccessibleStations()
  const [catFilter, setCatFilter] = useState<CategoryFilter>('all')
  const [province, setProvince] = useState('')
  const [search, setSearch] = useState('')

  const provinceOptions = useMemo(() => {
    const set = new Set<string>()
    for (const s of stations) {
      if (s.province?.trim()) set.add(s.province.trim())
    }
    return [...set]
      .sort((a, b) => a.localeCompare(b, lang === 'fa' ? 'fa-IR' : 'en-US'))
      .map((p) => ({ value: p, label: p }))
  }, [stations, lang])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return stations
      .filter((s) => {
        if (catFilter !== 'all' && s.category !== catFilter) return false
        if (province && s.province?.trim() !== province) return false
        if (q) {
          const hay = `${s.station_name ?? ''} ${s.city ?? ''} ${s.province ?? ''} ${s.device_type}`.toLowerCase()
          if (!hay.includes(q)) return false
        }
        return true
      })
      .sort((a, b) => compareStations(a, b, lang))
  }, [stations, catFilter, province, search, lang])

  const categoryTabs = useMemo(
    () => [
      { value: 'all' as const, label: t.myStations.allCategories },
      ...CATEGORY_ORDER.map((c) => ({
        value: c as CategoryFilter,
        label: t.categories[c].short,
      })),
    ],
    [t],
  )

  return (
    <div className="container page-section">
      <Breadcrumbs
        items={[
          { label: t.nav.home, to: '/' },
          { label: t.myStations.title },
        ]}
      />

      <div className="page-header">
        <div className="page-header__main">
          <h1 className="page-header__title">
            <span>{t.myStations.title}</span>
            {!loading ? (
              <span className="badge badge--primary ltr-num">
                {filtered.length} {t.myStations.totalAccessible}
              </span>
            ) : null}
          </h1>
          <p className="page-header__subtitle">{t.myStations.subtitle}</p>
        </div>

        <div className="page-header__actions">
          <button
            type="button"
            className="btn btn--outline"
            disabled={loading}
            onClick={() => void reload()}
          >
            <IconRefresh size={16} className={loading ? 'spin' : undefined} />
            <span>{t.monitoring.refresh}</span>
          </button>
        </div>
      </div>

      <div className="monitor-controls">
        <GranularityTabs
          ariaLabel={t.nav.systems}
          options={categoryTabs}
          value={catFilter}
          onChange={setCatFilter}
        />

        <div className="card" style={{ padding: '0.9rem 1rem' }}>
          <div className="monitor-filters-row" style={{ gridTemplateColumns: 'minmax(220px, 1.5fr) minmax(180px, 1fr) auto' }}>
            <div className="form-field">
              <label className="form-label" htmlFor="my-stations-search">
                {t.monitoring.stationName}
              </label>
              <input
                id="my-stations-search"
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

            <button
              type="button"
              className="btn btn--ghost"
              disabled={!search && !province && catFilter === 'all'}
              onClick={() => {
                setSearch('')
                setProvince('')
                setCatFilter('all')
              }}
            >
              {t.monitoring.resetFilters}
            </button>
          </div>
        </div>
      </div>

      {loading ? (
        <SkeletonGrid count={6} />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void reload()} />
      ) : filtered.length === 0 ? (
        <EmptyState title={stations.length === 0 ? t.myStations.empty : t.monitoring.noStations} />
      ) : (
        <div className="stations-grid">
          {filtered.map((station) => {
            const encoded = encodeSlugSegment(station.slug)
            const catCfg = CATEGORY_CONFIGS[station.category]
            return (
              <article key={station.id} className="station-card">
                <div className="station-card__head">
                  <div>
                    <h2 className="station-card__title">
                      {formatStationTitle(station.station_name, lang)}
                    </h2>
                    <p className="station-card__loc">
                      {formatLocationLabel(station.province, station.city)}
                    </p>
                  </div>
                  <span
                    className="badge"
                    style={{
                      backgroundColor: `${catCfg.accentColor}1d`,
                      color: catCfg.accentColor,
                    }}
                  >
                    {t.categories[station.category].short}
                  </span>
                </div>

                <div className="station-card__actions">
                  <Link
                    to={`/station/${station.category}/${encoded}`}
                    className="btn btn--dark btn--sm"
                  >
                    {t.monitoring.viewDetails}
                  </Link>
                  <Link
                    to={`/history/${station.category}/${encoded}`}
                    className="btn btn--outline btn--sm"
                  >
                    <IconTable size={14} />
                    <span>{t.monitoring.history}</span>
                  </Link>
                  <Link
                    to={`/charts/${station.category}/${encoded}`}
                    className="btn btn--accent btn--sm"
                  >
                    <IconChart size={14} />
                    <span>{t.monitoring.charts}</span>
                  </Link>
                  {station.category === 'air' ? (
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
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
