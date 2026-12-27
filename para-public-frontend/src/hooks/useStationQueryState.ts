import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { exportStationExcel, fetchStationDetail } from '../api/monitoring'
import { validateDateRange } from '../components/ui/DateRangeFilter'
import { useToast } from '../components/ui/ToastProvider'
import {
  buildDefaultDateRange,
  getAllowedHistoryGranularities,
  getHistoryGranularityConfig,
  snapDateToGranularity,
  type HistoryGranularityConfig,
} from '../domain/categories'
import type {
  DeviceCategory,
  HistoryGranularityKey,
  StationDetailResponse,
  SubDeviceType,
} from '../domain/types'
import { useI18n } from '../i18n/LanguageContext'

function parseSubParam(raw: string | null): SubDeviceType | null {
  if (!raw) return null
  const lower = raw.trim().toLowerCase()
  if (lower === 'kit' || lower === 'kithava') return 'KIT'
  if (lower === 'multi_gas' || lower === 'multigas') return 'MULTI_GAS'
  return null
}

export type AppliedStationQuery = {
  granularity: HistoryGranularityKey
  subDeviceType: SubDeviceType | null
  startDate: Date
  endDate: Date
  nonce: number
  forceReload: boolean
}

export function useStationQueryState(category: DeviceCategory, slug: string) {
  const { t } = useI18n()
  const { showToast } = useToast()
  const [searchParams, setSearchParams] = useSearchParams()

  const [detail, setDetail] = useState<StationDetailResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(true)
  const [detailError, setDetailError] = useState<unknown>(null)

  const initialSub = parseSubParam(searchParams.get('sub'))
  const allowedGranularities = useMemo(
    () => getAllowedHistoryGranularities(category, detail?.device.device_type),
    [category, detail?.device.device_type],
  )

  const defaultGranularity: HistoryGranularityKey = initialSub
    ? 'online'
    : (allowedGranularities[0]?.key ?? 'online')

  const [draftSubDevice, setDraftSubDevice] = useState<SubDeviceType | null>(initialSub)
  const [draftGranularity, setDraftGranularity] =
    useState<HistoryGranularityKey>(defaultGranularity)

  const activeDraftConfig: HistoryGranularityConfig = useMemo(() => {
    const gKey: HistoryGranularityKey = draftSubDevice ? 'online' : draftGranularity
    return getHistoryGranularityConfig(category, gKey)
  }, [category, draftGranularity, draftSubDevice])

  const initialRange = useMemo(
    () => buildDefaultDateRange(getHistoryGranularityConfig(category, defaultGranularity)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [category, slug],
  )

  const [draftStart, setDraftStart] = useState<Date>(initialRange.start)
  const [draftEnd, setDraftEnd] = useState<Date>(initialRange.end)

  const [applied, setApplied] = useState<AppliedStationQuery>({
    granularity: defaultGranularity,
    subDeviceType: initialSub,
    startDate: initialRange.start,
    endDate: initialRange.end,
    nonce: 1,
    forceReload: false,
  })

  const [excelLoading, setExcelLoading] = useState(false)

  // Fetch station metadata for device_type & sub_devices
  useEffect(() => {
    let active = true
    setDetailLoading(true)
    setDetailError(null)
    fetchStationDetail(category, slug, { notifyOnUnauthorized: true })
      .then((res) => {
        if (!active) return
        setDetail(res)
        // If OSPLC1, automatically force 'online' granularity
        if (category === 'sound' && res.device.device_type === 'OSPLC1') {
          const onlineCfg = getHistoryGranularityConfig('sound', 'online')
          const range = buildDefaultDateRange(onlineCfg)
          setDraftGranularity('online')
          setDraftStart(range.start)
          setDraftEnd(range.end)
          setApplied({
            granularity: 'online',
            subDeviceType: null,
            startDate: range.start,
            endDate: range.end,
            nonce: Date.now(),
            forceReload: false,
          })
        }
      })
      .catch((err) => {
        if (active) setDetailError(err)
      })
      .finally(() => {
        if (active) setDetailLoading(false)
      })
    return () => {
      active = false
    }
  }, [category, slug])

  // Reset dates & granularity cleanly when route station changes
  useEffect(() => {
    const sub = parseSubParam(searchParams.get('sub'))
    const gKey: HistoryGranularityKey = sub
      ? 'online'
      : (getAllowedHistoryGranularities(category)[0]?.key ?? 'online')
    const cfg = getHistoryGranularityConfig(category, gKey)
    const range = buildDefaultDateRange(cfg)
    setDraftSubDevice(sub)
    setDraftGranularity(gKey)
    setDraftStart(range.start)
    setDraftEnd(range.end)
    setApplied({
      granularity: gKey,
      subDeviceType: sub,
      startDate: range.start,
      endDate: range.end,
      nonce: Date.now(),
      forceReload: false,
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category, slug])

  const changeGranularity = useCallback(
    (nextKey: HistoryGranularityKey) => {
      setDraftGranularity(nextKey)
      const cfg = getHistoryGranularityConfig(category, nextKey)
      const nextEnd = snapDateToGranularity(draftEnd, cfg)
      let nextStart = snapDateToGranularity(draftStart, cfg)
      const maxMs = cfg.maxDays * 24 * 60 * 60 * 1000
      if (nextEnd.getTime() - nextStart.getTime() > maxMs || nextStart >= nextEnd) {
        nextStart = snapDateToGranularity(
          new Date(nextEnd.getTime() - cfg.defaultDays * 24 * 60 * 60 * 1000),
          cfg,
        )
      }
      setDraftStart(nextStart)
      setDraftEnd(nextEnd)
    },
    [category, draftEnd, draftStart],
  )

  const changeSubDevice = useCallback(
    (nextSub: SubDeviceType | null) => {
      setDraftSubDevice(nextSub)
      const nextParams = new URLSearchParams(searchParams)
      if (nextSub) {
        nextParams.set('sub', nextSub === 'KIT' ? 'kit' : 'multi_gas')
        setDraftGranularity('online')
        const cfg = getHistoryGranularityConfig(category, 'online')
        const range = buildDefaultDateRange(cfg)
        setDraftStart(range.start)
        setDraftEnd(range.end)
      } else {
        nextParams.delete('sub')
      }
      setSearchParams(nextParams, { replace: true })
    },
    [category, searchParams, setSearchParams],
  )

  const validationError = useMemo(
    () => validateDateRange(draftStart, draftEnd, activeDraftConfig.maxDays, t),
    [draftStart, draftEnd, activeDraftConfig.maxDays, t],
  )

  const hasUnappliedChanges = useMemo(() => {
    const effectiveGranularity: HistoryGranularityKey = draftSubDevice
      ? 'online'
      : draftGranularity
    return (
      effectiveGranularity !== applied.granularity ||
      draftSubDevice !== applied.subDeviceType ||
      draftStart.getTime() !== applied.startDate.getTime() ||
      draftEnd.getTime() !== applied.endDate.getTime()
    )
  }, [draftGranularity, draftSubDevice, draftStart, draftEnd, applied])

  const applyFilters = useCallback(
    (forceReload = false): boolean => {
      if (validationError) {
        showToast(validationError, 'warning')
        return false
      }
      const effectiveGranularity: HistoryGranularityKey = draftSubDevice
        ? 'online'
        : draftGranularity
      setApplied((prev) => ({
        granularity: effectiveGranularity,
        subDeviceType: draftSubDevice,
        startDate: new Date(draftStart.getTime()),
        endDate: new Date(draftEnd.getTime()),
        nonce: prev.nonce + 1,
        forceReload,
      }))
      return true
    },
    [validationError, showToast, draftGranularity, draftSubDevice, draftStart, draftEnd],
  )

  const resetFilters = useCallback(() => {
    const gKey: HistoryGranularityKey = draftSubDevice
      ? 'online'
      : (allowedGranularities[0]?.key ?? 'online')
    const cfg = getHistoryGranularityConfig(category, gKey)
    const range = buildDefaultDateRange(cfg)
    setDraftGranularity(gKey)
    setDraftStart(range.start)
    setDraftEnd(range.end)
    setApplied((prev) => ({
      granularity: gKey,
      subDeviceType: draftSubDevice,
      startDate: range.start,
      endDate: range.end,
      nonce: prev.nonce + 1,
      forceReload: false,
    }))
  }, [allowedGranularities, category, draftSubDevice])

  const exportExcel = useCallback(
    async (ordering?: string) => {
      if (hasUnappliedChanges || validationError) return
      setExcelLoading(true)
      try {
        const res = await exportStationExcel({
          category,
          slug,
          granularity: applied.granularity,
          subDeviceType: applied.subDeviceType,
          startDate: applied.startDate,
          endDate: applied.endDate,
          ordering,
        })
        if (res.empty) {
          showToast(t.history.exportEmpty, 'warning')
        } else {
          showToast(t.history.exportSuccess, 'success')
        }
      } catch (err) {
        const msg = err instanceof Error && err.message ? err.message : t.history.exportError
        showToast(msg, 'error')
      } finally {
        setExcelLoading(false)
      }
    },
    [hasUnappliedChanges, validationError, category, slug, applied, showToast, t],
  )

  return {
    detail,
    detailLoading,
    detailError,
    allowedGranularities,
    activeDraftConfig,
    draftSubDevice,
    draftGranularity,
    draftStart,
    draftEnd,
    applied,
    validationError,
    hasUnappliedChanges,
    excelLoading,
    setDraftStart,
    setDraftEnd,
    changeGranularity,
    changeSubDevice,
    applyFilters,
    resetFilters,
    exportExcel,
  }
}
