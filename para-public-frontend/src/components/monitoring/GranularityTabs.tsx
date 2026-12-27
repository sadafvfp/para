import { useI18n } from '../../i18n/LanguageContext'
import { IconLock } from '../ui/Icons'

export type TabOption<T extends string | number> = {
  value: T
  label: string
  locked?: boolean
}

type GranularityTabsProps<T extends string | number> = {
  options: readonly TabOption<T>[]
  value: T
  onChange: (value: T) => void
  ariaLabel: string
}

export function GranularityTabs<T extends string | number>({
  options,
  value,
  onChange,
  ariaLabel,
}: GranularityTabsProps<T>) {
  const { t } = useI18n()

  return (
    <div className="segmented-tabs" role="tablist" aria-label={ariaLabel}>
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={String(opt.value)}
            type="button"
            role="tab"
            aria-selected={active}
            className={`segmented-tabs__btn${active ? ' segmented-tabs__btn--active' : ''}`}
            title={opt.locked ? t.granularities.lockHint : undefined}
            onClick={() => onChange(opt.value)}
          >
            {opt.locked ? <IconLock size={13} /> : null}
            <span>{opt.label}</span>
          </button>
        )
      })}
    </div>
  )
}
