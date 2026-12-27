import { useCallback, useEffect, useState } from 'react'

import { fetchAccessibleStations } from '../api/monitoring'
import { useAuth } from '../auth/AuthContext'
import type { AccessibleStation, DeviceCategory } from '../domain/types'

export function useAccessibleStations(category?: DeviceCategory) {
  const { isAuthenticated } = useAuth()
  const [stations, setStations] = useState<AccessibleStation[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const load = useCallback(
    async (reload = false) => {
      if (!isAuthenticated) {
        setStations([])
        setError(null)
        setLoading(false)
        return
      }
      setLoading(true)
      setError(null)
      try {
        const list = await fetchAccessibleStations(category, {
          cache: reload ? 'reload' : 'default',
        })
        setStations(list)
      } catch (err) {
        setError(err)
      } finally {
        setLoading(false)
      }
    },
    [isAuthenticated, category],
  )

  useEffect(() => {
    void load(false)
  }, [load])

  return {
    stations,
    loading,
    error,
    reload: () => load(true),
  }
}
