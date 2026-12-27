import { useId, useState, type ReactNode } from 'react'

import { IconChevronDown, IconFilter } from './Icons'

type FilterPanelProps = {
  title: string
  defaultOpen?: boolean
  headerExtra?: ReactNode
  children: ReactNode
  actions?: ReactNode
}

export function FilterPanel({
  title,
  defaultOpen = true,
  headerExtra,
  children,
  actions,
}: FilterPanelProps) {
  const [open, setOpen] = useState(defaultOpen)
  const contentId = useId()

  return (
    <section
      className={`card filter-panel${open ? '' : ' filter-panel--collapsed'}`}
      aria-label={title}
    >
      <div className="filter-panel__header">
        <button
          type="button"
          className="filter-panel__toggle"
          aria-expanded={open}
          aria-controls={contentId}
          onClick={() => setOpen((v) => !v)}
        >
          <IconFilter size={17} />
          <span>{title}</span>
          <span
            className={`filter-panel__chevron${open ? ' filter-panel__chevron--open' : ''}`}
          >
            <IconChevronDown size={16} />
          </span>
        </button>
        {headerExtra ? <div>{headerExtra}</div> : null}
      </div>

      {open ? (
        <div id={contentId} className="filter-panel__body">
          {children}
          {actions ? <div className="filter-panel__actions">{actions}</div> : null}
        </div>
      ) : null}
    </section>
  )
}
