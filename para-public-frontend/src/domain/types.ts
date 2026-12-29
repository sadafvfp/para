export type DeviceCategory = 'air' | 'sound' | 'stack' | 'weather' | 'water'

export type DeviceType =
  | 'SAPA'
  | 'OSPM'
  | 'ESPS'
  | 'SATA'
  | 'OSPL'
  | 'OSPLC1'
  | 'OPSGA'
  | 'SATA2'
  | 'PHMETER'

export type SubDeviceType = 'KIT' | 'MULTI_GAS'

export const GRANULARITY = {
  THREE_MINUTE: 0,
  HOURLY: 1,
  DAILY: 2,
  DAYTIME: 7,
  TWELVE_HOURS: 12,
  DAILY_TEMPERATURE: 20,
  NIGHTTIME: 22,
  TWENTY_FOUR_HOURS: 24,
  THIRTY_MINUTE: 30,
} as const

export type GranularityCode = (typeof GRANULARITY)[keyof typeof GRANULARITY]

export type HistoryGranularityKey =
  | 'online'
  | '30m'
  | 'hourly'
  | 'nowcast'
  | 'rolling24h'
  | 'daily'
  | 'daytime'
  | 'nighttime'

export type AuthMeResponse = {
  authenticated: boolean
  username: string | null
  is_superuser: boolean
  is_staff: boolean
}

export type LoginResponse = {
  username: string
  is_superuser: boolean
}

export type LoginRateLimitInfo = {
  attempts_until_lockout: number | null
  retry_after_seconds: number | null
}

export type DeviceSummary = {
  province: string | null
  city: string | null
  station_name: string | null
  latitude: number | null
  longitude: number | null
  slug: string
  category: DeviceCategory
}

export type AccessibleStation = DeviceSummary & {
  id: number
  device_type: DeviceType
  device_id: number
  status: number
}

export type MeasurementRecord = Record<string, number | string | null | undefined>

export type LatestItem = {
  data: MeasurementRecord | null
  device: DeviceSummary
  sub_device_type: SubDeviceType | null
  granularity: number
  created_datetime: string | null
  status: number
}

export type CategoryCountsResponse = {
  counts: Record<DeviceCategory, number>
  total: number
}

export type StationGranularityReading = {
  granularity: number
  granularity_label: string
  created_datetime: string | null
  data: MeasurementRecord | null
}

export type StationSubDevice = {
  id: number
  device_type: SubDeviceType
  category: DeviceCategory
  status: number
  readings: StationGranularityReading[]
}

export type StationDetailResponse = {
  device: AccessibleStation
  granularities: StationGranularityReading[]
  sub_devices: StationSubDevice[]
}

export type HistoryRow = {
  persian_datetime: string
  [key: string]: number | string | null | undefined
}

export type PaginatedHistoryResponse = {
  count: number
  next: string | null
  previous: string | null
  results: HistoryRow[]
}

/** Sentinel count returned by backend TimeLimitedPaginator when COUNT(*) exceeds 200ms. */
export const APPROXIMATE_COUNT_SENTINEL = 9_999_999_999
