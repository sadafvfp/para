import { useEffect, useRef } from 'react'

import { useI18n } from '../../i18n/LanguageContext'

export type ColumnSelectorGroup = {
  id: string
  title: string
  items: { key: string; label: string }[]
}

function GroupCard({
  group,
  selectedSet,
  onToggleGroup,
  onToggleKey,
}: {
  group: ColumnSelectorGroup
  selectedSet: Set<string>
  onToggleGroup: (keys: string[], nextChecked: boolean) => void
  onToggleKey: (key: string) => void
}) {
  const checkboxRef = useRef<HTMLInputElement>(null)
  const keys = group.items.map((item) => item.key)
  const selectedCount = keys.filter((k) => selectedSet.has(k)).length
  const allChecked = selectedCount === keys.length && keys.length > 0
  const indeterminate = selectedCount > 0 && selectedCount < keys.length

  useEffect(() => {
    if (checkboxRef.current) {
      checkboxRef.current.indeterminate = indeterminate
    }
  }, [indeterminate])

  return (
    <div className="col-selector__group">
      <label className="col-selector__group-head">
        <input
          ref={checkboxRef}
          type="checkbox"
          checked={allChecked}
          onChange={() => onToggleGroup(keys, !allChecked)}
        />
        <span>{group.title}</span>
      </label>
      <div className="col-selector__items">
        {group.items.map((item) => (
          <label key={item.key} className="col-selector__item">
            <input
              type="checkbox"
              checked={selectedSet.has(item.key)}
              onChange={() => onToggleKey(item.key)}
            />
            <span>{item.label}</span>
          </label>
        ))}
      </div>
    </div>
  )
}

type ColumnSelectorProps = {
  title: string
  groups: readonly ColumnSelectorGroup[]
  selectedKeys: readonly string[]
  onChange: (nextKeys: string[]) => void
}

export function ColumnSelector({
  title,
  groups,
  selectedKeys,
  onChange,
}: ColumnSelectorProps) {
  const { t } = useI18n()
  const allKeys = groups.flatMap((g) => g.items.map((i) => i.key))
  const selectedSet = new Set(selectedKeys)

  function toggleKey(key: string) {
    if (selectedSet.has(key)) {
      onChange(selectedKeys.filter((k) => k !== key))
    } else {
      onChange(allKeys.filter((k) => k === key || selectedSet.has(k)))
    }
  }

  function toggleGroup(keys: string[], nextChecked: boolean) {
    const keySet = new Set(keys)
    if (nextChecked) {
      onChange(allKeys.filter((k) => selectedSet.has(k) || keySet.has(k)))
    } else {
      onChange(selectedKeys.filter((k) => !keySet.has(k)))
    }
  }

  if (groups.length === 0) {
    return null
  }

  return (
    <div className="col-selector">
      <div className="col-selector__top">
        <strong style={{ fontSize: '0.88rem' }}>{title}</strong>
        <div style={{ display: 'flex', gap: '0.4rem' }}>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => onChange(allKeys)}
          >
            {t.history.selectAll}
          </button>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => onChange([])}
          >
            {t.history.clearAll}
          </button>
        </div>
      </div>

      <div className="col-selector__groups">
        {groups.map((group) => (
          <GroupCard
            key={group.id}
            group={group}
            selectedSet={selectedSet}
            onToggleGroup={toggleGroup}
            onToggleKey={toggleKey}
          />
        ))}
      </div>
    </div>
  )
}
