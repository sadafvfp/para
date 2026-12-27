import { useEffect, useId, useMemo, useRef, useState } from 'react'

import { useI18n } from '../../i18n/LanguageContext'
import { IconChevronDown, IconClose } from './Icons'

export type SelectOption = {
  value: string
  label: string
  sublabel?: string
  searchText?: string
}

type SearchableSelectProps = {
  id?: string
  label?: string
  options: readonly SelectOption[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  clearable?: boolean
  disabled?: boolean
}

export function SearchableSelect({
  id,
  label,
  options,
  value,
  onChange,
  placeholder,
  clearable = false,
  disabled = false,
}: SearchableSelectProps) {
  const { t } = useI18n()
  const generatedId = useId()
  const controlId = id ?? generatedId
  const rootRef = useRef<HTMLDivElement>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)

  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) ?? null,
    [options, value],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return options
    return options.filter((opt) => {
      const hay = `${opt.label} ${opt.sublabel ?? ''} ${opt.searchText ?? ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [options, query])

  const clampedActiveIndex =
    filtered.length > 0 ? Math.min(activeIndex, filtered.length - 1) : 0

  useEffect(() => {
    if (!open) return
    searchInputRef.current?.focus()
    function onMouseDown(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onMouseDown)
    return () => document.removeEventListener('mousedown', onMouseDown)
  }, [open])

  function selectOption(nextValue: string) {
    onChange(nextValue)
    setOpen(false)
    setQuery('')
    setActiveIndex(0)
  }

  return (
    <div className="form-field" ref={rootRef}>
      {label ? (
        <label className="form-label" htmlFor={controlId}>
          {label}
        </label>
      ) : null}
      <div className="sselect">
        <button
          id={controlId}
          type="button"
          className="sselect__trigger"
          disabled={disabled}
          aria-haspopup="listbox"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <span
            className={`sselect__value${selectedOption ? '' : ' sselect__placeholder'}`}
          >
            {selectedOption ? selectedOption.label : placeholder ?? '—'}
          </span>
          <span className="sselect__controls">
            {clearable && value && !disabled ? (
              <span
                role="button"
                tabIndex={-1}
                className="sselect__clear"
                aria-label={t.common.clearSelection}
                onClick={(e) => {
                  e.stopPropagation()
                  onChange('')
                }}
              >
                <IconClose size={14} />
              </span>
            ) : null}
            <IconChevronDown size={15} />
          </span>
        </button>

        {open ? (
          <div className="sselect__popover">
            <div className="sselect__search-wrap">
              <input
                ref={searchInputRef}
                type="search"
                className="form-input"
                placeholder={placeholder ?? t.monitoring.searchPlaceholder}
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setActiveIndex(0)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    setOpen(false)
                  } else if (e.key === 'ArrowDown') {
                    e.preventDefault()
                    setActiveIndex((i) => Math.min(filtered.length - 1, i + 1))
                  } else if (e.key === 'ArrowUp') {
                    e.preventDefault()
                    setActiveIndex((i) => Math.max(0, i - 1))
                  } else if (e.key === 'Enter' && filtered[clampedActiveIndex]) {
                    e.preventDefault()
                    selectOption(filtered[clampedActiveIndex].value)
                  }
                }}
              />
            </div>

            {filtered.length === 0 ? (
              <p className="sselect__empty">{t.common.searchEmpty}</p>
            ) : (
              <ul className="sselect__list" role="listbox">
                {filtered.map((opt, idx) => {
                  const isSelected = opt.value === value
                  const isActive = idx === clampedActiveIndex
                  return (
                    <li key={opt.value} role="option" aria-selected={isSelected}>
                      <button
                        type="button"
                        className={[
                          'sselect__option',
                          isActive ? 'sselect__option--active' : '',
                          isSelected ? 'sselect__option--selected' : '',
                        ]
                          .filter(Boolean)
                          .join(' ')}
                        onMouseEnter={() => setActiveIndex(idx)}
                        onClick={() => selectOption(opt.value)}
                      >
                        <span>{opt.label}</span>
                        {opt.sublabel ? (
                          <span className="sselect__option-sub">{opt.sublabel}</span>
                        ) : null}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        ) : null}
      </div>
    </div>
  )
}
