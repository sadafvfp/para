import { useMemo } from 'react'

import type { AccessibleStation } from '../../domain/types'
import { useI18n } from '../../i18n/LanguageContext'
import { formatLocationLabel, formatStationTitle } from '../../utils/format'
import { SearchableSelect, type SelectOption } from '../ui/SearchableSelect'

type StationSelectorProps = {
  stations: readonly AccessibleStation[]
  selectedSlug: string
  onSelect: (station: AccessibleStation) => void
  label?: string
  disabled?: boolean
}

export function StationSelector({
  stations,
  selectedSlug,
  onSelect,
  label,
  disabled = false,
}: StationSelectorProps) {
  const { lang, t } = useI18n()

  const options = useMemo<SelectOption[]>(
    () =>
      stations.map((s) => ({
        value: `${s.category}:${s.slug}`,
        label: formatStationTitle(s.station_name, lang),
        sublabel: `${t.categories[s.category].short} • ${formatLocationLabel(s.province, s.city)}`,
        searchText: `${s.slug} ${s.province ?? ''} ${s.city ?? ''} ${s.station_name ?? ''}`,
      })),
    [stations, lang, t],
  )

  const currentVal = useMemo(() => {
    const match = stations.find((s) => s.slug === selectedSlug)
    return match ? `${match.category}:${match.slug}` : ''
  }, [stations, selectedSlug])

  return (
    <SearchableSelect
      label={label ?? t.history.switchStation}
      options={options}
      value={currentVal}
      disabled={disabled || stations.length === 0}
      placeholder={t.history.selectStationPlaceholder}
      onChange={(next) => {
        const match = stations.find((s) => `${s.category}:${s.slug}` === next)
        if (match) {
          onSelect(match)
        }
      }}
    />
  )
}
