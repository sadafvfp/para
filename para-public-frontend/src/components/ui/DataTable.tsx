import type { CSSProperties, ReactNode } from 'react'

import { useI18n } from '../../i18n/LanguageContext'
import { IconSort } from './Icons'
import { EmptyState, ErrorState, LoadingState } from './StateViews'

export type SortDirection = 'asc' | 'desc'

export type SortState = {
  key: string
  direction: SortDirection
} | null

export type DataTableColumn<T> = {
  key: string
  header: ReactNode
  render: (row: T, index: number) => ReactNode
  sortable?: boolean
  sortKey?: string
  numeric?: boolean
  alignCenter?: boolean
  hideOnMobile?: boolean
  width?: string
}

type DataTableProps<T> = {
  columns: readonly DataTableColumn<T>[]
  rows: readonly T[]
  getRowKey: (row: T, index: number) => string | number
  loading?: boolean
  refreshing?: boolean
  error?: unknown
  onRetry?: () => void
  emptyTitle?: string
  emptyDescription?: string
  sort?: SortState
  onSortChange?: (next: SortState) => void
  onRowClick?: (row: T) => void
  topBar?: ReactNode
  bottomBar?: ReactNode
  maxVisibleRows?: number
}

export function DataTable<T>({
  columns,
  rows,
  getRowKey,
  loading = false,
  refreshing = false,
  error = null,
  onRetry,
  emptyTitle,
  emptyDescription,
  sort = null,
  onSortChange,
  onRowClick,
  topBar,
  bottomBar,
  maxVisibleRows,
}: DataTableProps<T>) {
  const { t } = useI18n()

  if (loading && rows.length === 0) {
    return (
      <div className="card table-card">
        {topBar ? <div className="table-card__bar">{topBar}</div> : null}
        <LoadingState />
      </div>
    )
  }

  if (error && rows.length === 0) {
    return <ErrorState error={error} onRetry={onRetry} />
  }

  if (!loading && rows.length === 0) {
    return (
      <div className="card table-card">
        {topBar ? <div className="table-card__bar">{topBar}</div> : null}
        <div style={{ padding: '1rem' }}>
          <EmptyState
            title={emptyTitle ?? t.monitoring.noStations}
            description={emptyDescription}
          />
        </div>
      </div>
    )
  }

  function handleSortClick(col: DataTableColumn<T>) {
    if (!col.sortable || !onSortChange) {
      return
    }
    const targetKey = col.sortKey ?? col.key
    if (!sort || sort.key !== targetKey) {
      onSortChange({ key: targetKey, direction: 'desc' })
    } else if (sort.direction === 'desc') {
      onSortChange({ key: targetKey, direction: 'asc' })
    } else {
      onSortChange({ key: targetKey, direction: 'desc' })
    }
  }

  const limitScroll = Boolean(maxVisibleRows && rows.length > maxVisibleRows)
  const scrollStyle = limitScroll
    ? ({ '--table-max-rows': maxVisibleRows } as CSSProperties)
    : undefined

  return (
    <div
      className={`card table-card${refreshing ? ' table-card--refreshing' : ''}`}
      aria-busy={refreshing || loading}
    >
      {refreshing ? (
        <span className="sr-only" role="status" aria-live="polite">
          {t.common.refreshing}
        </span>
      ) : null}

      {topBar ? <div className="table-card__bar">{topBar}</div> : null}

      <div
        className={`table-scroll${limitScroll ? ' table-scroll--limited-y' : ''}`}
        style={scrollStyle}
      >
        <table className="data-table">
          <thead>
            <tr>
              {columns.map((col) => {
                const targetKey = col.sortKey ?? col.key
                const isSorted = sort?.key === targetKey
                const thClasses = [
                  col.hideOnMobile ? 'data-table__hide-sm' : '',
                  col.alignCenter || col.numeric ? 'data-table__cell--center' : '',
                ]
                  .filter(Boolean)
                  .join(' ')

                return (
                  <th
                    key={col.key}
                    className={thClasses || undefined}
                    style={col.width ? { width: col.width } : undefined}
                    aria-sort={
                      isSorted
                        ? sort?.direction === 'asc'
                          ? 'ascending'
                          : 'descending'
                        : undefined
                    }
                  >
                    {col.sortable && onSortChange ? (
                      <button
                        type="button"
                        className="data-table__sort-btn"
                        onClick={() => handleSortClick(col)}
                      >
                        <span>{col.header}</span>
                        <span
                          className={`data-table__sort-icon${isSorted ? ' data-table__sort-icon--active' : ''}`}
                        >
                          {isSorted ? (sort?.direction === 'asc' ? '▲' : '▼') : <IconSort size={14} />}
                        </span>
                      </button>
                    ) : (
                      col.header
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr
                key={getRowKey(row, rowIndex)}
                className={onRowClick ? 'data-table__row--clickable' : undefined}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
              >
                {columns.map((col) => {
                  const tdClasses = [
                    col.hideOnMobile ? 'data-table__hide-sm' : '',
                    col.numeric ? 'data-table__cell--num' : '',
                    !col.numeric && col.alignCenter ? 'data-table__cell--center' : '',
                  ]
                    .filter(Boolean)
                    .join(' ')

                  return (
                    <td key={col.key} className={tdClasses || undefined}>
                      {col.render(row, rowIndex)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {bottomBar ? <div className="table-card__bar">{bottomBar}</div> : null}
    </div>
  )
}
