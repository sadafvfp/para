import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { ApiError } from '../../api/client'
import { useI18n } from '../../i18n/LanguageContext'
import { IconAlertCircle, IconInfo, IconLock, IconRefresh } from './Icons'

export function LoadingState({ message }: { message?: string }) {
  const { t } = useI18n()
  return (
    <div className="state-card" role="status">
      <div className="loading-pill">
        <span className="loading-pill__dot" aria-hidden="true" />
        <span>{message ?? t.common.loading}</span>
      </div>
    </div>
  )
}

export function SkeletonGrid({ count = 6 }: { count?: number }) {
  return (
    <div className="skeleton-grid" aria-busy="true">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="skeleton-card" />
      ))}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="card state-card" role="status">
      <div className="state-card__icon">
        <IconInfo size={24} />
      </div>
      <h3 className="state-card__title">{title}</h3>
      {description ? <p className="state-card__desc">{description}</p> : null}
      {action ? <div className="state-card__actions">{action}</div> : null}
    </div>
  )
}

export function AuthRequiredState({ description }: { description?: string }) {
  const { t } = useI18n()
  const location = useLocation()

  return (
    <div className="card state-card">
      <div className="state-card__icon state-card__icon--primary">
        <IconLock size={24} />
      </div>
      <h3 className="state-card__title">{t.auth.authRequiredTitle}</h3>
      <p className="state-card__desc">
        {description ?? t.auth.authRequiredCategoryDesc}
      </p>
      <div className="state-card__actions">
        <Link
          to="/login"
          state={{ from: location }}
          className="btn btn--primary"
        >
          {t.auth.signInNow}
        </Link>
        <Link to="/" className="btn btn--outline">
          {t.auth.backHome}
        </Link>
      </div>
    </div>
  )
}

export function AccessDeniedState({
  backTo = '/',
  backLabel,
}: {
  backTo?: string
  backLabel?: string
}) {
  const { t } = useI18n()
  return (
    <div className="card state-card" role="alert">
      <div className="state-card__icon state-card__icon--error">
        <IconLock size={24} />
      </div>
      <h3 className="state-card__title">{t.auth.accessDeniedTitle}</h3>
      <p className="state-card__desc">{t.auth.accessDeniedDesc}</p>
      <div className="state-card__actions">
        <Link to={backTo} className="btn btn--outline">
          {backLabel ?? t.auth.backHome}
        </Link>
      </div>
    </div>
  )
}

export function ErrorState({
  error,
  onRetry,
  authDescription,
}: {
  error: unknown
  onRetry?: () => void
  authDescription?: string
}) {
  const { t } = useI18n()

  if (error instanceof ApiError) {
    if (error.kind === 'unauthorized') {
      return <AuthRequiredState description={authDescription} />
    }
    if (error.kind === 'forbidden') {
      return <AccessDeniedState />
    }
  }

  let message: string = t.common.unexpectedError
  if (error instanceof ApiError) {
    if (error.kind === 'network') {
      message = t.common.networkError
    } else if (error.status >= 500) {
      message = t.common.serverError
    } else if (error.message) {
      message = error.message
    }
  } else if (error instanceof Error && error.message) {
    message = error.message
  }

  return (
    <div className="card state-card" role="alert">
      <div className="state-card__icon state-card__icon--error">
        <IconAlertCircle size={24} />
      </div>
      <h3 className="state-card__title">{t.common.unexpectedError}</h3>
      <p className="state-card__desc">{message}</p>
      {onRetry ? (
        <div className="state-card__actions">
          <button type="button" className="btn btn--primary" onClick={onRetry}>
            <IconRefresh size={16} />
            <span>{t.common.retry}</span>
          </button>
        </div>
      ) : null}
    </div>
  )
}

type ErrorBoundaryState = { hasError: boolean }

export class ErrorBoundary extends Component<
  { children: ReactNode; title: string; description: string; reloadLabel: string },
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { hasError: false }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true }
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Error captured by boundary fallback UI
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="container page-section">
          <div className="card state-card" role="alert">
            <div className="state-card__icon state-card__icon--error">
              <IconAlertCircle size={26} />
            </div>
            <h2 className="state-card__title">{this.props.title}</h2>
            <p className="state-card__desc">{this.props.description}</p>
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => window.location.reload()}
            >
              {this.props.reloadLabel}
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
