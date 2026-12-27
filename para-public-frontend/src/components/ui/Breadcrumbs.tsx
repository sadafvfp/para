import { Link } from 'react-router-dom'

import { useI18n } from '../../i18n/LanguageContext'
import { IconChevronLeft, IconChevronRight } from './Icons'

export type BreadcrumbItem = {
  label: string
  to?: string
}

export function Breadcrumbs({ items }: { items: BreadcrumbItem[] }) {
  const { isRtl } = useI18n()
  const Separator = isRtl ? IconChevronLeft : IconChevronRight

  return (
    <nav className="breadcrumbs" aria-label="Breadcrumb">
      <ol className="breadcrumbs__list">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1
          return (
            <li key={`${item.label}-${idx}`} className="breadcrumbs__item">
              {item.to && !isLast ? (
                <Link to={item.to} className="breadcrumbs__link">
                  {item.label}
                </Link>
              ) : (
                <span
                  className="breadcrumbs__current"
                  aria-current={isLast ? 'page' : undefined}
                >
                  {item.label}
                </span>
              )}
              {!isLast ? (
                <span className="breadcrumbs__sep" aria-hidden="true">
                  <Separator size={14} />
                </span>
              ) : null}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
