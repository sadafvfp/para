import { useEffect, type ReactNode } from 'react'

import { useI18n } from '../../i18n/LanguageContext'
import { IconAlertCircle, IconCheckCircle, IconClose, IconInfo } from './Icons'

export type NoticeVariant = 'info' | 'success' | 'warning' | 'error'

type FormNoticeProps = {
  variant: NoticeVariant
  message: ReactNode
  onDismiss?: () => void
  autoHideMs?: number
}

export function FormNotice({
  variant,
  message,
  onDismiss,
  autoHideMs,
}: FormNoticeProps) {
  const { t } = useI18n()

  useEffect(() => {
    if (!autoHideMs || !onDismiss) {
      return
    }
    const timer = window.setTimeout(onDismiss, autoHideMs)
    return () => window.clearTimeout(timer)
  }, [autoHideMs, onDismiss])

  const Icon =
    variant === 'success'
      ? IconCheckCircle
      : variant === 'info'
        ? IconInfo
        : IconAlertCircle

  return (
    <div
      className={`notice notice--${variant}`}
      role={variant === 'error' ? 'alert' : 'status'}
    >
      <div className="notice__content">
        <span className="notice__icon">
          <Icon size={18} />
        </span>
        <div>{message}</div>
      </div>
      {onDismiss ? (
        <button
          type="button"
          className="notice__close"
          aria-label={t.common.close}
          onClick={onDismiss}
        >
          <IconClose size={16} />
        </button>
      ) : null}
    </div>
  )
}

export function FieldError({ id, message }: { id?: string; message: string | null }) {
  if (!message) {
    return null
  }
  return (
    <p id={id} className="field-error" role="alert">
      <IconAlertCircle size={14} />
      <span>{message}</span>
    </p>
  )
}
