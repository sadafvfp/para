import { APPROXIMATE_COUNT_SENTINEL } from '../../domain/types'
import { useI18n } from '../../i18n/LanguageContext'
import { interpolate } from '../../i18n/translations'

export const PAGE_SIZE_OPTIONS = [25, 50, 100, 250] as const

type TablePaginationProps = {
  page: number
  pageSize: number
  totalCount: number
  hasNext?: boolean
  hasPrevious?: boolean
  recordLabel: string
  pageSizeOptions?: readonly number[]
  disabled?: boolean
  onPageChange: (page: number) => void
  onPageSizeChange?: (pageSize: number) => void
}

export function TablePagination({
  page,
  pageSize,
  totalCount,
  hasNext,
  hasPrevious,
  recordLabel,
  pageSizeOptions = PAGE_SIZE_OPTIONS,
  disabled = false,
  onPageChange,
  onPageSizeChange,
}: TablePaginationProps) {
  const { t } = useI18n()
  const isApproximate = totalCount >= APPROXIMATE_COUNT_SENTINEL
  const totalPages = isApproximate
    ? null
    : Math.max(1, Math.ceil(totalCount / Math.max(1, pageSize)))

  const canPrev = hasPrevious !== undefined ? hasPrevious : page > 1
  const canNext =
    hasNext !== undefined ? hasNext : totalPages !== null ? page < totalPages : false

  const infoText =
    totalPages !== null
      ? `${interpolate(t.pagination.pageOf, { page, total: totalPages })} (${totalCount.toLocaleString()} ${recordLabel})`
      : `${interpolate(t.pagination.pageOnly, { page })} (${t.history.approximateCount})`

  return (
    <div className="pagination">
      <div className="pagination__nav">
        <button
          type="button"
          className="btn btn--outline btn--sm"
          disabled={disabled || !canPrev}
          onClick={() => onPageChange(Math.max(1, page - 1))}
        >
          {t.pagination.prev}
        </button>
        <span className="pagination__info">{infoText}</span>
        <button
          type="button"
          className="btn btn--outline btn--sm"
          disabled={disabled || !canNext}
          onClick={() => onPageChange(page + 1)}
        >
          {t.pagination.next}
        </button>
      </div>

      {onPageSizeChange ? (
        <label className="pagination__size">
          <span>{t.pagination.perPage}</span>
          <select
            className="form-select"
            value={pageSize}
            disabled={disabled}
            onChange={(e) => onPageSizeChange(Number(e.target.value))}
          >
            {pageSizeOptions.map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>
        </label>
      ) : null}
    </div>
  )
}
