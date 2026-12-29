import {
  CATEGORY_CONFIGS,
  getHistoryGranularityConfig,
  getSubDeviceUrlSegment,
} from '../domain/categories'
import {
  GRANULARITY,
  type AccessibleStation,
  type CategoryCountsResponse,
  type DeviceCategory,
  type GranularityCode,
  type HistoryGranularityKey,
  type LatestItem,
  type PaginatedHistoryResponse,
  type StationDetailResponse,
  type StationGranularityReading,
  type SubDeviceType,
} from '../domain/types'
import { encodeSlugSegment } from '../utils/format'
import { formatApiDateTime } from '../utils/jalaali'
import { apiRequest, downloadExcelFile } from './client'
import type { ApiCachePolicy } from './queryCache'

export type LatestQueryParams = {
  granularity?: GranularityCode
  mine?: boolean
  cache?: ApiCachePolicy
  notifyOnUnauthorized?: boolean
}

export async function fetchCategoryLatest(
  category: DeviceCategory,
  params: LatestQueryParams = {},
): Promise<LatestItem[]> {
  const config = CATEGORY_CONFIGS[category]
  const qs = new URLSearchParams()
  if (params.granularity !== undefined) {
    qs.set('granularity', String(params.granularity))
  }
  if (params.mine) {
    qs.set('mine', 'true')
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return apiRequest<LatestItem[]>(`${config.latestEndpoint}${suffix}`, {
    cache: params.cache ?? 'default',
    notifyOnUnauthorized: params.notifyOnUnauthorized ?? false,
  })
}

export async function fetchCategoryCounts(
  options: { cache?: ApiCachePolicy } = {},
): Promise<CategoryCountsResponse> {
  return apiRequest<CategoryCountsResponse>('/kwz/stations/counts/', {
    cache: options.cache ?? 'default',
    notifyOnUnauthorized: false,
  })
}

export async function fetchAccessibleStations(
  category?: DeviceCategory,
  options: { cache?: ApiCachePolicy } = {},
): Promise<AccessibleStation[]> {
  const suffix = category ? `?category=${encodeURIComponent(category)}` : ''
  return apiRequest<AccessibleStation[]>(`/kwz/stations/accessible/${suffix}`, {
    cache: options.cache ?? 'default',
  })
}

export async function fetchStationDetail(
  category: DeviceCategory,
  slug: string,
  options: { cache?: ApiCachePolicy; notifyOnUnauthorized?: boolean } = {},
): Promise<StationDetailResponse> {
  return apiRequest<StationDetailResponse>(
    `/kwz/station/${encodeURIComponent(category)}/${encodeSlugSegment(slug)}/`,
    {
      cache: options.cache ?? 'default',
      notifyOnUnauthorized: options.notifyOnUnauthorized ?? false,
    },
  )
}

/**
 * Public fallback for Air and Sound single-station pages when the visitor is
 * anonymous or does not hold private history access for that station.
 * Uses only the public `AllowAny` category latest endpoints.
 */
export async function fetchPublicStationSnapshot(
  category: 'air' | 'sound',
  slug: string,
): Promise<{
  device: LatestItem['device']
  granularities: StationGranularityReading[]
} | null> {
  const publicCodes: GranularityCode[] =
    category === 'air'
      ? [
          GRANULARITY.TWELVE_HOURS,
          GRANULARITY.TWENTY_FOUR_HOURS,
          GRANULARITY.DAILY,
          GRANULARITY.HOURLY,
          GRANULARITY.DAILY_TEMPERATURE,
        ]
      : [
          GRANULARITY.THIRTY_MINUTE,
          GRANULARITY.HOURLY,
          GRANULARITY.DAYTIME,
          GRANULARITY.NIGHTTIME,
          GRANULARITY.DAILY,
        ]

  const settled = await Promise.allSettled(
    publicCodes.map((code) =>
      fetchCategoryLatest(category, { granularity: code, notifyOnUnauthorized: false }),
    ),
  )

  let matchedDevice: LatestItem['device'] | null = null
  const readings: StationGranularityReading[] = []

  settled.forEach((result, idx) => {
    if (result.status !== 'fulfilled') {
      return
    }
    const found = result.value.find(
      (item) => item.sub_device_type === null && item.device.slug === slug,
    )
    if (!found) {
      return
    }
    if (!matchedDevice) {
      matchedDevice = found.device
    }
    readings.push({
      granularity: publicCodes[idx],
      granularity_label: String(publicCodes[idx]),
      created_datetime: found.created_datetime,
      data: found.data,
    })
  })

  if (!matchedDevice) {
    return null
  }

  return {
    device: matchedDevice,
    granularities: readings,
  }
}

export type HistoryQueryParams = {
  category: DeviceCategory
  slug: string
  granularity: HistoryGranularityKey
  subDeviceType?: SubDeviceType | null
  startDate: Date
  endDate: Date
  ordering?: string
  page?: number
  pageSize?: number
  cache?: ApiCachePolicy
}

function buildHistoryOrExcelPath(
  prefix: 'history' | 'excel',
  params: Omit<HistoryQueryParams, 'cache'>,
): string {
  const encodedSlug = encodeSlugSegment(params.slug)
  const encodedCat = encodeURIComponent(params.category)

  let basePath: string
  if (params.subDeviceType) {
    const subSeg = getSubDeviceUrlSegment(params.subDeviceType)
    basePath = `/kwz/${prefix}/sub/${subSeg}/online/${encodedCat}/${encodedSlug}/`
  } else {
    const gConfig = getHistoryGranularityConfig(params.category, params.granularity)
    basePath = `/kwz/${prefix}/${encodedCat}/${gConfig.endpointSegment}/${encodedSlug}/`
  }

  const qs = new URLSearchParams()
  qs.set('start_date', formatApiDateTime(params.startDate))
  qs.set('end_date', formatApiDateTime(params.endDate))
  if (params.ordering) {
    qs.set('ordering', params.ordering)
  }
  if (prefix === 'history') {
    if (params.page && params.page > 1) {
      qs.set('page', String(params.page))
    }
    if (params.pageSize) {
      qs.set('page_size', String(params.pageSize))
    }
  }
  return `${basePath}?${qs.toString()}`
}

export async function fetchStationHistory(
  params: HistoryQueryParams,
): Promise<PaginatedHistoryResponse> {
  const path = buildHistoryOrExcelPath('history', params)
  return apiRequest<PaginatedHistoryResponse>(path, {
    cache: params.cache ?? 'default',
  })
}

export async function exportStationExcel(
  params: Omit<HistoryQueryParams, 'page' | 'pageSize' | 'cache'>,
): Promise<{ empty: boolean; filename: string }> {
  const path = buildHistoryOrExcelPath('excel', params)
  const suffix = params.subDeviceType ? `-${params.subDeviceType.toLowerCase()}` : `-${params.granularity}`
  return downloadExcelFile(path, `${params.slug}${suffix}.xlsx`)
}
