import {
  GRANULARITY,
  type DeviceCategory,
  type DeviceType,
  type GranularityCode,
  type HistoryGranularityKey,
  type SubDeviceType,
} from './types'
import type { TranslationTree } from '../i18n/translations'

export type LatestGranularityOption = {
  code: GranularityCode
  labelKey: keyof TranslationTree['granularities']
  requiresAuth: boolean
  hasAqi?: boolean
}

export type HistoryGranularityConfig = {
  key: HistoryGranularityKey
  code: GranularityCode
  labelKey: keyof TranslationTree['granularities']
  /** Segment placed after `/kwz/history/<category>/` or `/kwz/excel/<category>/` */
  endpointSegment: string
  maxDays: number
  /** Time snapping rules for DateTimePicker */
  minuteStep: number
  hourEditable: boolean
  minuteEditable: boolean
  fixedHour: number
  fixedMinute: number
  hasAqi?: boolean
  /** Sound aggregate views only work for OSPL (OSPLC1 returns 404). */
  osplOnly?: boolean
  /** Default range in days when user switches to this granularity */
  defaultDays: number
}

export type CategoryConfig = {
  id: DeviceCategory
  routePath: string
  latestEndpoint: string
  defaultLatestGranularity: GranularityCode
  latestGranularities: readonly LatestGranularityOption[]
  historyGranularities: readonly HistoryGranularityConfig[]
  /** Primary metric keys displayed in the overview table below the map */
  latestTableMetrics: (granularity: GranularityCode) => readonly string[]
  /** Metrics shown in map popups */
  popupMetrics: (granularity: GranularityCode) => readonly string[]
  accentColor: string
}

export const CATEGORY_ORDER: readonly DeviceCategory[] = [
  'air',
  'sound',
  'weather',
  'stack',
  'water',
]

export const AIR_AQI_GRANULARITY_CODES = new Set<number>([
  GRANULARITY.DAILY,
  GRANULARITY.TWELVE_HOURS,
  GRANULARITY.TWENTY_FOUR_HOURS,
])

export const CATEGORY_CONFIGS: Record<DeviceCategory, CategoryConfig> = {
  air: {
    id: 'air',
    routePath: '/payesh',
    latestEndpoint: '/kwz/air/',
    defaultLatestGranularity: GRANULARITY.TWELVE_HOURS,
    accentColor: '#0f9d63',
    latestGranularities: [
      { code: GRANULARITY.TWELVE_HOURS, labelKey: 'nowcast', requiresAuth: false, hasAqi: true },
      { code: GRANULARITY.TWENTY_FOUR_HOURS, labelKey: 'rolling24h', requiresAuth: false, hasAqi: true },
      { code: GRANULARITY.DAILY, labelKey: 'daily', requiresAuth: false, hasAqi: true },
      { code: GRANULARITY.HOURLY, labelKey: 'hourly', requiresAuth: false, hasAqi: false },
      { code: GRANULARITY.THREE_MINUTE, labelKey: 'online', requiresAuth: true, hasAqi: false },
    ],
    historyGranularities: [
      {
        key: 'hourly',
        code: GRANULARITY.HOURLY,
        labelKey: 'hourly',
        endpointSegment: 'hourly',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        hasAqi: false,
        defaultDays: 7,
      },
      {
        key: 'nowcast',
        code: GRANULARITY.TWELVE_HOURS,
        labelKey: 'nowcast',
        endpointSegment: 'nowcast',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        hasAqi: true,
        defaultDays: 7,
      },
      {
        key: 'rolling24h',
        code: GRANULARITY.TWENTY_FOUR_HOURS,
        labelKey: 'rolling24h',
        endpointSegment: 'rolling24h',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        hasAqi: true,
        defaultDays: 7,
      },
      {
        key: 'daily',
        code: GRANULARITY.DAILY,
        labelKey: 'daily',
        endpointSegment: 'daily',
        maxDays: 8052,
        minuteStep: 60,
        hourEditable: false,
        minuteEditable: false,
        fixedHour: 11,
        fixedMinute: 0,
        hasAqi: true,
        defaultDays: 30,
      },
      {
        key: 'online',
        code: GRANULARITY.THREE_MINUTE,
        labelKey: 'online',
        endpointSegment: 'online',
        maxDays: 18,
        minuteStep: 3,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        hasAqi: false,
        defaultDays: 1,
      },
    ],
    latestTableMetrics: (granularity) =>
      AIR_AQI_GRANULARITY_CODES.has(granularity)
        ? ['aqi', 'main_pollutant', 'pm25', 'pm10']
        : ['pm25', 'pm10', 'co', 'no2', 'so2', 'o3', 'temperature', 'humidity'],
    popupMetrics: (granularity) =>
      AIR_AQI_GRANULARITY_CODES.has(granularity)
        ? ['aqi', 'main_pollutant', 'pm25', 'pm10', 'o3_8h', 'no2', 'so2_1h', 'co']
        : ['pm25', 'pm10', 'co', 'no2', 'so2', 'o3', 'temperature', 'humidity'],
  },
  sound: {
    id: 'sound',
    routePath: '/sound',
    latestEndpoint: '/kwz/sound/',
    defaultLatestGranularity: GRANULARITY.THIRTY_MINUTE,
    accentColor: '#e67e22',
    latestGranularities: [
      { code: GRANULARITY.THIRTY_MINUTE, labelKey: '30m', requiresAuth: false },
      { code: GRANULARITY.HOURLY, labelKey: 'hourly', requiresAuth: false },
      { code: GRANULARITY.DAYTIME, labelKey: 'daytime', requiresAuth: false },
      { code: GRANULARITY.NIGHTTIME, labelKey: 'nighttime', requiresAuth: false },
      { code: GRANULARITY.DAILY, labelKey: 'daily', requiresAuth: false },
      { code: GRANULARITY.THREE_MINUTE, labelKey: 'online', requiresAuth: true },
    ],
    historyGranularities: [
      {
        key: '30m',
        code: GRANULARITY.THIRTY_MINUTE,
        labelKey: '30m',
        endpointSegment: '30m',
        maxDays: 90,
        minuteStep: 30,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        osplOnly: true,
        defaultDays: 3,
      },
      {
        key: 'hourly',
        code: GRANULARITY.HOURLY,
        labelKey: 'hourly',
        endpointSegment: 'hourly',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        osplOnly: true,
        defaultDays: 7,
      },
      {
        key: 'daytime',
        code: GRANULARITY.DAYTIME,
        labelKey: 'daytime',
        endpointSegment: 'daytime',
        maxDays: 8052,
        minuteStep: 60,
        hourEditable: false,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        osplOnly: true,
        defaultDays: 30,
      },
      {
        key: 'nighttime',
        code: GRANULARITY.NIGHTTIME,
        labelKey: 'nighttime',
        endpointSegment: 'nighttime',
        maxDays: 8052,
        minuteStep: 60,
        hourEditable: false,
        minuteEditable: false,
        fixedHour: 22,
        fixedMinute: 0,
        osplOnly: true,
        defaultDays: 30,
      },
      {
        key: 'daily',
        code: GRANULARITY.DAILY,
        labelKey: 'daily',
        endpointSegment: 'daily',
        maxDays: 8052,
        minuteStep: 60,
        hourEditable: false,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        osplOnly: true,
        defaultDays: 30,
      },
      {
        key: 'online',
        code: GRANULARITY.THREE_MINUTE,
        labelKey: 'online',
        endpointSegment: 'online',
        maxDays: 18,
        minuteStep: 3,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        osplOnly: false,
        defaultDays: 1,
      },
    ],
    latestTableMetrics: (granularity) =>
      granularity === GRANULARITY.THREE_MINUTE
        ? ['spl', 'leq', 'laeq_t', 'temperature', 'humidity', 'pressure']
        : granularity === GRANULARITY.DAILY
          ? ['leq', 'daytime_leq', 'nighttime_leq', 'temperature_min', 'temperature_max', 'humidity']
          : ['leq', 'leq_min', 'leq_max', 'temperature', 'humidity', 'pressure'],
    popupMetrics: (granularity) =>
      granularity === GRANULARITY.THREE_MINUTE
        ? ['spl', 'leq', 'laeq_t', 'temperature', 'humidity', 'pressure']
        : ['leq', 'leq_min', 'leq_max', 'daytime_leq', 'nighttime_leq', 'temperature', 'humidity', 'pressure'],
  },
  weather: {
    id: 'weather',
    routePath: '/weather',
    latestEndpoint: '/kwz/weather/',
    defaultLatestGranularity: GRANULARITY.THREE_MINUTE,
    accentColor: '#0284c7',
    latestGranularities: [
      { code: GRANULARITY.THREE_MINUTE, labelKey: 'online', requiresAuth: true },
    ],
    historyGranularities: [
      {
        key: 'hourly',
        code: GRANULARITY.HOURLY,
        labelKey: 'hourly',
        endpointSegment: 'hourly',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 7,
      },
      {
        key: 'online',
        code: GRANULARITY.THREE_MINUTE,
        labelKey: 'online',
        endpointSegment: 'online',
        maxDays: 18,
        minuteStep: 3,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 1,
      },
    ],
    latestTableMetrics: () => [
      'temperature',
      'humidity',
      'wind_speed',
      'wind_direction',
      'rain',
      'solar_radiation',
    ],
    popupMetrics: () => [
      'temperature',
      'humidity',
      'wind_speed',
      'wind_direction',
      'rain',
      'snow',
      'evaporation',
      'solar_radiation',
      'soil_temperature',
      'soil_moisture',
    ],
  },
  stack: {
    id: 'stack',
    routePath: '/stacks',
    latestEndpoint: '/kwz/stack/',
    defaultLatestGranularity: GRANULARITY.THREE_MINUTE,
    accentColor: '#475569',
    latestGranularities: [
      { code: GRANULARITY.THREE_MINUTE, labelKey: 'online', requiresAuth: true },
    ],
    historyGranularities: [
      {
        key: 'hourly',
        code: GRANULARITY.HOURLY,
        labelKey: 'hourly',
        endpointSegment: 'hourly',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 7,
      },
      {
        key: 'online',
        code: GRANULARITY.THREE_MINUTE,
        labelKey: 'online',
        endpointSegment: 'online',
        maxDays: 18,
        minuteStep: 3,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 1,
      },
    ],
    latestTableMetrics: () => ['o2', 'co', 'no', 'no2', 'so2', 'dust', 'flow', 'temperature'],
    popupMetrics: () => [
      'o2',
      'co',
      'no',
      'no2',
      'so2',
      'h2s',
      'dust',
      'flow',
      'temperature',
      'pressure',
    ],
  },
  water: {
    id: 'water',
    routePath: '/water',
    latestEndpoint: '/kwz/water/',
    defaultLatestGranularity: GRANULARITY.THREE_MINUTE,
    accentColor: '#0891b2',
    latestGranularities: [
      { code: GRANULARITY.THREE_MINUTE, labelKey: 'online', requiresAuth: true },
    ],
    historyGranularities: [
      {
        key: 'hourly',
        code: GRANULARITY.HOURLY,
        labelKey: 'hourly',
        endpointSegment: 'hourly',
        maxDays: 366,
        minuteStep: 60,
        hourEditable: true,
        minuteEditable: false,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 7,
      },
      {
        key: 'online',
        code: GRANULARITY.THREE_MINUTE,
        labelKey: 'online',
        endpointSegment: 'online',
        maxDays: 18,
        minuteStep: 3,
        hourEditable: true,
        minuteEditable: true,
        fixedHour: 0,
        fixedMinute: 0,
        defaultDays: 1,
      },
    ],
    latestTableMetrics: () => [
      'ph',
      'ph_avg',
      'ph_min',
      'ph_max',
      'temperature',
      'temperature_avg',
    ],
    popupMetrics: () => [
      'ph',
      'ph_avg',
      'ph_min',
      'ph_max',
      'temperature',
      'temperature_avg',
      'temperature_min',
      'temperature_max',
    ],
  },
}

export function isDeviceCategory(value: string | undefined): value is DeviceCategory {
  return (
    value === 'air' ||
    value === 'sound' ||
    value === 'stack' ||
    value === 'weather' ||
    value === 'water'
  )
}

export function getAllowedHistoryGranularities(
  category: DeviceCategory,
  deviceType?: DeviceType | null,
): readonly HistoryGranularityConfig[] {
  const list = CATEGORY_CONFIGS[category].historyGranularities
  if (category === 'sound' && deviceType === 'OSPLC1') {
    return list.filter((g) => !g.osplOnly)
  }
  return list
}

export function getHistoryGranularityConfig(
  category: DeviceCategory,
  key: HistoryGranularityKey,
): HistoryGranularityConfig {
  const list = CATEGORY_CONFIGS[category].historyGranularities
  return list.find((g) => g.key === key) ?? list[0]
}

export function getGranularityLabelByCode(code: number, t: TranslationTree): string {
  switch (code) {
    case GRANULARITY.THREE_MINUTE:
      return t.granularities.online
    case GRANULARITY.THIRTY_MINUTE:
      return t.granularities['30m']
    case GRANULARITY.HOURLY:
      return t.granularities.hourly
    case GRANULARITY.TWELVE_HOURS:
      return t.granularities.nowcast
    case GRANULARITY.TWENTY_FOUR_HOURS:
      return t.granularities.rolling24h
    case GRANULARITY.DAILY:
      return t.granularities.daily
    case GRANULARITY.DAILY_TEMPERATURE:
      return t.granularities.dailyTemp
    case GRANULARITY.DAYTIME:
      return t.granularities.daytime
    case GRANULARITY.NIGHTTIME:
      return t.granularities.nighttime
    default:
      return String(code)
  }
}

export function getSubDeviceUrlSegment(subType: SubDeviceType): string {
  return subType === 'KIT' ? 'kit' : 'multi_gas'
}

export function snapDateToGranularity(
  source: Date,
  config: Pick<
    HistoryGranularityConfig,
    'hourEditable' | 'minuteEditable' | 'minuteStep' | 'fixedHour' | 'fixedMinute'
  >,
): Date {
  const next = new Date(source.getTime())
  next.setSeconds(0, 0)
  if (!config.hourEditable) {
    next.setHours(config.fixedHour, config.fixedMinute, 0, 0)
    return next
  }
  if (!config.minuteEditable) {
    next.setMinutes(config.fixedMinute, 0, 0)
    return next
  }
  const step = Math.max(1, config.minuteStep)
  const snappedMin = Math.floor(next.getMinutes() / step) * step
  next.setMinutes(snappedMin, 0, 0)
  return next
}

export function buildDefaultDateRange(config: HistoryGranularityConfig): {
  start: Date
  end: Date
} {
  const now = new Date()
  const end = snapDateToGranularity(now, config)
  if (!config.hourEditable) {
    // Include today's end-of-bucket window by advancing end if needed
    end.setHours(23, 59, 0, 0)
  }
  const start = new Date(end.getTime() - config.defaultDays * 24 * 60 * 60 * 1000)
  return {
    start: snapDateToGranularity(start, config),
    end: config.hourEditable ? end : snapDateToGranularity(now, config),
  }
}
