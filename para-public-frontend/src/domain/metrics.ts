import type { TranslationTree } from '../i18n/translations'

export type MetricGroupKey = keyof TranslationTree['metricGroups']

export type MetricMeta = {
  key: string
  unit?: string
  group: MetricGroupKey
  isAqi?: boolean
  isText?: boolean
  order: number
}

const METRIC_REGISTRY: Record<string, MetricMeta> = {
  // EPA AQI
  aqi: { key: 'aqi', group: 'aqi', isAqi: true, order: 1 },
  main_pollutant: { key: 'main_pollutant', group: 'aqi', isText: true, order: 2 },
  pm25_aqi: { key: 'pm25_aqi', group: 'aqi', isAqi: true, order: 3 },
  pm10_aqi: { key: 'pm10_aqi', group: 'aqi', isAqi: true, order: 4 },
  o3_aqi: { key: 'o3_aqi', group: 'aqi', isAqi: true, order: 5 },
  no2_aqi: { key: 'no2_aqi', group: 'aqi', isAqi: true, order: 6 },
  so2_aqi: { key: 'so2_aqi', group: 'aqi', isAqi: true, order: 7 },
  co_aqi: { key: 'co_aqi', group: 'aqi', isAqi: true, order: 8 },

  // Particulate matter
  pm25: { key: 'pm25', unit: 'µg/m³', group: 'particles', order: 10 },
  pm25_min: { key: 'pm25_min', unit: 'µg/m³', group: 'particles', order: 11 },
  pm25_max: { key: 'pm25_max', unit: 'µg/m³', group: 'particles', order: 12 },
  pm10: { key: 'pm10', unit: 'µg/m³', group: 'particles', order: 13 },
  pm10_min: { key: 'pm10_min', unit: 'µg/m³', group: 'particles', order: 14 },
  pm10_max: { key: 'pm10_max', unit: 'µg/m³', group: 'particles', order: 15 },
  dust: { key: 'dust', unit: 'mg/m³', group: 'particles', order: 16 },

  // Gases & Emissions
  co: { key: 'co', unit: 'ppb', group: 'gases', order: 20 },
  co_min: { key: 'co_min', unit: 'ppb', group: 'gases', order: 21 },
  co_max: { key: 'co_max', unit: 'ppb', group: 'gases', order: 22 },
  no2: { key: 'no2', unit: 'ppb', group: 'gases', order: 23 },
  no2_min: { key: 'no2_min', unit: 'ppb', group: 'gases', order: 24 },
  no2_max: { key: 'no2_max', unit: 'ppb', group: 'gases', order: 25 },
  so2: { key: 'so2', unit: 'ppb', group: 'gases', order: 26 },
  so2_min: { key: 'so2_min', unit: 'ppb', group: 'gases', order: 27 },
  so2_max: { key: 'so2_max', unit: 'ppb', group: 'gases', order: 28 },
  so2_1h: { key: 'so2_1h', unit: 'ppb', group: 'gases', order: 29 },
  so2_24h: { key: 'so2_24h', unit: 'ppb', group: 'gases', order: 30 },
  o3: { key: 'o3', unit: 'ppb', group: 'gases', order: 31 },
  o3_min: { key: 'o3_min', unit: 'ppb', group: 'gases', order: 32 },
  o3_max: { key: 'o3_max', unit: 'ppb', group: 'gases', order: 33 },
  o3_8h: { key: 'o3_8h', unit: 'ppb', group: 'gases', order: 34 },
  o3_1h: { key: 'o3_1h', unit: 'ppb', group: 'gases', order: 35 },
  no: { key: 'no', unit: 'ppm', group: 'gases', order: 36 },
  o2: { key: 'o2', unit: '%', group: 'gases', order: 37 },
  h2s: { key: 'h2s', unit: 'ppm', group: 'gases', order: 38 },
  tvoc: { key: 'tvoc', unit: 'ppm', group: 'gases', order: 39 },
  voc: { key: 'voc', unit: 'ppm', group: 'gases', order: 40 },
  nh3: { key: 'nh3', unit: 'ppm', group: 'gases', order: 41 },
  flow: { key: 'flow', unit: 'm³/s', group: 'gases', order: 42 },

  // Sound / Acoustics
  leq: { key: 'leq', unit: 'dB', group: 'sound', order: 50 },
  leq_min: { key: 'leq_min', unit: 'dB', group: 'sound', order: 51 },
  leq_max: { key: 'leq_max', unit: 'dB', group: 'sound', order: 52 },
  daytime_leq: { key: 'daytime_leq', unit: 'dB', group: 'sound', order: 53 },
  nighttime_leq: { key: 'nighttime_leq', unit: 'dB', group: 'sound', order: 54 },
  spl: { key: 'spl', unit: 'dB', group: 'sound', order: 55 },
  spl_min: { key: 'spl_min', unit: 'dB', group: 'sound', order: 56 },
  spl_max: { key: 'spl_max', unit: 'dB', group: 'sound', order: 57 },
  laeq_t: { key: 'laeq_t', unit: 'dB', group: 'sound', order: 58 },
  lceq_t: { key: 'lceq_t', unit: 'dB', group: 'sound', order: 59 },
  lzeq_t: { key: 'lzeq_t', unit: 'dB', group: 'sound', order: 60 },
  laf: { key: 'laf', unit: 'dB', group: 'sound', order: 61 },
  las: { key: 'las', unit: 'dB', group: 'sound', order: 62 },
  lcf: { key: 'lcf', unit: 'dB', group: 'sound', order: 63 },
  lcs: { key: 'lcs', unit: 'dB', group: 'sound', order: 64 },
  lzf: { key: 'lzf', unit: 'dB', group: 'sound', order: 65 },
  lzs: { key: 'lzs', unit: 'dB', group: 'sound', order: 66 },
  la_peak: { key: 'la_peak', unit: 'dB', group: 'sound', order: 67 },
  lc_peak: { key: 'lc_peak', unit: 'dB', group: 'sound', order: 68 },
  lz_peak: { key: 'lz_peak', unit: 'dB', group: 'sound', order: 69 },
  daily_idx: { key: 'daily_idx', unit: 'dB', group: 'sound', order: 70 },
  night_idx: { key: 'night_idx', unit: 'dB', group: 'sound', order: 71 },
  online_idx: { key: 'online_idx', unit: 'dB', group: 'sound', order: 72 },

  // Water
  ph: { key: 'ph', unit: 'pH', group: 'water', order: 80 },
  ph_avg: { key: 'ph_avg', unit: 'pH', group: 'water', order: 81 },
  ph_min: { key: 'ph_min', unit: 'pH', group: 'water', order: 82 },
  ph_max: { key: 'ph_max', unit: 'pH', group: 'water', order: 83 },

  // Environment / Weather
  temperature: { key: 'temperature', unit: '°C', group: 'environment', order: 90 },
  temperature_avg: { key: 'temperature_avg', unit: '°C', group: 'environment', order: 91 },
  temperature_min: { key: 'temperature_min', unit: '°C', group: 'environment', order: 92 },
  temperature_max: { key: 'temperature_max', unit: '°C', group: 'environment', order: 93 },
  temp_inside: { key: 'temp_inside', unit: '°C', group: 'environment', order: 94 },
  temp_outside: { key: 'temp_outside', unit: '°C', group: 'environment', order: 95 },
  humidity: { key: 'humidity', unit: '%', group: 'environment', order: 96 },
  rh: { key: 'rh', unit: '%', group: 'environment', order: 97 },
  pressure: { key: 'pressure', unit: 'kPa', group: 'environment', order: 98 },
  wind_speed: { key: 'wind_speed', unit: 'm/s', group: 'environment', order: 99 },
  wind_direction: { key: 'wind_direction', unit: '°', group: 'environment', order: 100 },
  solar_radiation: { key: 'solar_radiation', unit: 'W/m²', group: 'environment', order: 101 },

  // Soil & Precipitation
  rain: { key: 'rain', unit: 'mm', group: 'soil', order: 110 },
  snow: { key: 'snow', unit: 'mm', group: 'soil', order: 111 },
  evaporation: { key: 'evaporation', unit: 'mm', group: 'soil', order: 112 },
  soil_temperature: { key: 'soil_temperature', unit: '°C', group: 'soil', order: 113 },
  soil_moisture: { key: 'soil_moisture', unit: '%', group: 'soil', order: 114 },
}

export function getMetricMeta(key: string): MetricMeta {
  return (
    METRIC_REGISTRY[key] ?? {
      key,
      group: 'advanced',
      order: 500,
    }
  )
}

export function getMetricLabel(key: string, t: TranslationTree): string {
  const dict = t.metrics as Record<string, string>
  if (dict[key]) {
    return dict[key]
  }
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export function getMetricLabelWithUnit(key: string, t: TranslationTree): string {
  const label = getMetricLabel(key, t)
  const meta = getMetricMeta(key)
  return meta.unit ? `${label} (${meta.unit})` : label
}

export function sortMetricKeys(keys: readonly string[]): string[] {
  return [...keys].sort((a, b) => {
    const ma = getMetricMeta(a)
    const mb = getMetricMeta(b)
    if (ma.order !== mb.order) {
      return ma.order - mb.order
    }
    return a.localeCompare(b)
  })
}

export function isPlottableMetric(key: string): boolean {
  if (key === 'persian_datetime' || key === 'main_pollutant') {
    return false
  }
  return !getMetricMeta(key).isText
}

export function groupMetricKeys(
  keys: readonly string[],
  t: TranslationTree,
): { groupKey: MetricGroupKey; title: string; keys: string[] }[] {
  const sorted = sortMetricKeys(keys)
  const byGroup = new Map<MetricGroupKey, string[]>()
  for (const key of sorted) {
    const group = getMetricMeta(key).group
    const existing = byGroup.get(group)
    if (existing) {
      existing.push(key)
    } else {
      byGroup.set(group, [key])
    }
  }
  const groupOrder: MetricGroupKey[] = [
    'aqi',
    'particles',
    'gases',
    'sound',
    'water',
    'environment',
    'soil',
    'advanced',
  ]
  return groupOrder
    .filter((g) => (byGroup.get(g)?.length ?? 0) > 0)
    .map((groupKey) => ({
      groupKey,
      title: t.metricGroups[groupKey],
      keys: byGroup.get(groupKey) ?? [],
    }))
}
