import { useEffect, useMemo, useRef } from 'react'
import L from 'leaflet'
import { useNavigate } from 'react-router-dom'

import soundPin from '../../assets/images/sound.png'
import stackPin from '../../assets/images/stack.png'
import { getAqiBand, getAqiLabel } from '../../domain/aqi'
import { AIR_AQI_GRANULARITY_CODES, CATEGORY_CONFIGS } from '../../domain/categories'
import { getMetricLabel, getMetricMeta } from '../../domain/metrics'
import type { DeviceCategory, GranularityCode, LatestItem } from '../../domain/types'
import { useI18n } from '../../i18n/LanguageContext'
import {
  encodeSlugSegment,
  formatLocationLabel,
  formatNumber,
  formatStationTitle,
} from '../../utils/format'
import { formatBackendTimestamp } from '../../utils/jalaali'
import { IconMapPin } from '../ui/Icons'

const IRAN_CENTER: [number, number] = [32.739, 53.688]
const DEFAULT_ZOOM = 5.5

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function createPinIcon(
  category: DeviceCategory,
  item: LatestItem,
  hasAqi: boolean,
): L.Icon | L.DivIcon {
  if (category === 'air') {
    const aqiVal = hasAqi ? item.data?.aqi : null
    const band = getAqiBand(aqiVal)
    return L.icon({
      iconUrl: band.pinIcon,
      iconSize: [26, 40],
      iconAnchor: [13, 40],
      popupAnchor: [0, -36],
    })
  }
  if (category === 'sound') {
    return L.icon({
      iconUrl: soundPin,
      iconSize: [20, 42],
      iconAnchor: [10, 42],
      popupAnchor: [0, -38],
    })
  }
  if (category === 'stack') {
    return L.icon({
      iconUrl: stackPin,
      iconSize: [20, 42],
      iconAnchor: [10, 42],
      popupAnchor: [0, -38],
    })
  }

  const color = CATEGORY_CONFIGS[category].accentColor
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="30" height="40" viewBox="0 0 30 40">
      <path d="M15 0C6.7 0 0 6.7 0 15c0 10.5 15 25 15 25s15-14.5 15-25C30 6.7 23.3 0 15 0z" fill="${color}" stroke="#ffffff" stroke-width="2"/>
      <circle cx="15" cy="14" r="5.5" fill="#ffffff"/>
    </svg>
  `
  return L.divIcon({
    html: svg,
    className: 'para-svg-marker',
    iconSize: [30, 40],
    iconAnchor: [15, 40],
    popupAnchor: [0, -36],
  })
}

export type MonitoringMapProps = {
  category: DeviceCategory
  granularity: GranularityCode
  items: readonly LatestItem[]
  isAuthenticated: boolean
  accessibleSlugs?: ReadonlySet<string>
  compact?: boolean
  singleStationMode?: boolean
}

export function MonitoringMap({
  category,
  granularity,
  items,
  isAuthenticated,
  accessibleSlugs,
  compact = false,
  singleStationMode = false,
}: MonitoringMapProps) {
  const { lang, dir, t } = useI18n()
  const navigate = useNavigate()
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerGroupRef = useRef<L.LayerGroup | null>(null)

  const mappableItems = useMemo(
    () =>
      items.filter(
        (item) =>
          item.sub_device_type === null &&
          typeof item.device.latitude === 'number' &&
          typeof item.device.longitude === 'number' &&
          Number.isFinite(item.device.latitude) &&
          Number.isFinite(item.device.longitude),
      ),
    [items],
  )

  const hasAqi = category === 'air' && AIR_AQI_GRANULARITY_CODES.has(granularity)

  // Initialize Leaflet map once
  useEffect(() => {
    const el = containerRef.current
    if (!el || mapRef.current) return

    const map = L.map(el, {
      center: IRAN_CENTER,
      zoom: DEFAULT_ZOOM,
      attributionControl: false,
      scrollWheelZoom: true,
    })

    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; OpenStreetMap',
    }).addTo(map)

    L.control.attribution({ position: 'bottomright', prefix: false }).addTo(map)

    const group = L.layerGroup().addTo(map)
    mapRef.current = map
    layerGroupRef.current = group

    // Delegate popup SPA navigation clicks
    const onContainerClick = (e: MouseEvent) => {
      const target = (e.target as HTMLElement | null)?.closest<HTMLElement>('[data-nav-to]')
      if (!target) return
      e.preventDefault()
      const dest = target.getAttribute('data-nav-to')
      if (dest) {
        navigate(dest)
      }
    }
    el.addEventListener('click', onContainerClick)

    return () => {
      el.removeEventListener('click', onContainerClick)
      map.remove()
      mapRef.current = null
      layerGroupRef.current = null
    }
  }, [navigate])

  // Render markers when data, category, granularity, or language changes
  useEffect(() => {
    const map = mapRef.current
    const group = layerGroupRef.current
    if (!map || !group) return

    group.clearLayers()
    const popupKeys = CATEGORY_CONFIGS[category].popupMetrics(granularity)

    const boundsCoords: [number, number][] = []

    for (const item of mappableItems) {
      const lat = item.device.latitude as number
      const lng = item.device.longitude as number
      boundsCoords.push([lat, lng])

      const icon = createPinIcon(category, item, hasAqi)
      const marker = L.marker([lat, lng], { icon })

      const stationTitle = escapeHtml(formatStationTitle(item.device.station_name, lang))
      const locLabel = escapeHtml(formatLocationLabel(item.device.province, item.device.city))
      const timeText = escapeHtml(
        formatBackendTimestamp(item.created_datetime, lang, { showSeconds: false }),
      )

      const encodedSlug = encodeSlugSegment(item.device.slug)
      const detailHref = `/station/${category}/${encodedSlug}`
      const historyHref = `/history/${category}/${encodedSlug}`
      const chartsHref = `/charts/${category}/${encodedSlug}`

      const canPrivate =
        isAuthenticated && (!accessibleSlugs || accessibleSlugs.has(item.device.slug))

      let aqiBlock = ''
      if (hasAqi) {
        const band = getAqiBand(item.data?.aqi)
        const bandLabel = escapeHtml(getAqiLabel(band, t))
        const aqiVal = escapeHtml(formatNumber(item.data?.aqi, { decimals: 0 }))
        aqiBlock = `
          <div class="map-popup__aqi-row" style="background:${band.softBg};">
            <span class="aqi-badge" style="background:${band.color};color:${band.textColor};">${aqiVal}</span>
            <strong>${bandLabel}</strong>
            <img class="map-popup__face" src="${band.faceIcon}" alt="${bandLabel}" />
          </div>
        `
      }

      const metricItemsHtml = popupKeys
        .filter((k) => {
          if (k === 'aqi') return false
          const v = item.data?.[k]
          return v !== undefined && v !== null && v !== ''
        })
        .slice(0, 8)
        .map((k) => {
          const label = escapeHtml(getMetricLabel(k, t))
          const meta = getMetricMeta(k)
          const raw = item.data?.[k]
          const formatted = meta.isText
            ? escapeHtml(String(raw ?? '—'))
            : escapeHtml(`${formatNumber(raw)}${meta.unit ? ` ${meta.unit}` : ''}`)
          return `
            <div class="map-popup__metric">
              <span class="map-popup__metric-label">${label}</span>
              <span class="map-popup__metric-val">${formatted}</span>
            </div>
          `
        })
        .join('')

      const actionsHtml = singleStationMode
        ? ''
        : `
          <div class="map-popup__actions">
            <a href="${detailHref}" data-nav-to="${detailHref}" class="btn btn--dark btn--sm">${escapeHtml(t.monitoring.viewDetails)}</a>
            ${
              canPrivate
                ? `<a href="${historyHref}" data-nav-to="${historyHref}" class="btn btn--outline btn--sm">${escapeHtml(t.monitoring.history)}</a>
                   <a href="${chartsHref}" data-nav-to="${chartsHref}" class="btn btn--accent btn--sm">${escapeHtml(t.monitoring.charts)}</a>`
                : ''
            }
          </div>
        `

      const html = `
        <div class="map-popup" dir="${dir}">
          <div class="map-popup__head">
            <div>
              <div class="map-popup__title">${stationTitle}</div>
              <div class="map-popup__loc">${locLabel}</div>
            </div>
          </div>
          ${aqiBlock}
          ${metricItemsHtml ? `<div class="map-popup__grid">${metricItemsHtml}</div>` : ''}
          <div class="map-popup__time">
            <span>${escapeHtml(t.monitoring.lastUpdate)}</span>
            <span class="ltr-num">${timeText}</span>
          </div>
          ${actionsHtml}
        </div>
      `

      marker.bindPopup(html, { maxWidth: 340 })
      marker.addTo(group)

      if (singleStationMode) {
        marker.openPopup()
      }
    }

    if (singleStationMode && boundsCoords.length === 1) {
      map.setView(boundsCoords[0], 13)
    } else if (boundsCoords.length > 0 && !singleStationMode) {
      if (boundsCoords.length === 1) {
        map.setView(boundsCoords[0], 12)
      } else {
        map.fitBounds(L.latLngBounds(boundsCoords), { padding: [36, 36], maxZoom: 12 })
      }
    } else {
      map.setView(IRAN_CENTER, DEFAULT_ZOOM)
    }
  }, [
    mappableItems,
    category,
    granularity,
    hasAqi,
    isAuthenticated,
    accessibleSlugs,
    singleStationMode,
    lang,
    dir,
    t,
  ])

  function handleFitAll() {
    const map = mapRef.current
    if (!map) return
    if (mappableItems.length === 0) {
      map.setView(IRAN_CENTER, DEFAULT_ZOOM)
      return
    }
    if (mappableItems.length === 1) {
      map.setView(
        [mappableItems[0].device.latitude as number, mappableItems[0].device.longitude as number],
        12,
      )
      return
    }
    const bounds = L.latLngBounds(
      mappableItems.map((m) => [m.device.latitude as number, m.device.longitude as number]),
    )
    map.fitBounds(bounds, { padding: [36, 36], maxZoom: 12 })
  }

  return (
    <div className="card map-card">
      {!singleStationMode ? (
        <div className="map-card__toolbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.84rem' }}>
            <IconMapPin size={16} />
            <strong>
              <span className="ltr-num">{mappableItems.length}</span> {t.monitoring.stationCount}
            </strong>
          </div>
          <button
            type="button"
            className="btn btn--outline btn--sm"
            onClick={handleFitAll}
          >
            {t.monitoring.fitMap}
          </button>
        </div>
      ) : null}
      <div
        ref={containerRef}
        className={`map-container${compact ? ' map-container--compact' : ''}`}
      />
    </div>
  )
}
