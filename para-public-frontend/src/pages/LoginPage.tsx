import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import {
  extractErrorDetail,
  fieldInvalidAttr,
  firstFieldError,
  parseFieldErrors,
  type FieldErrors,
} from '../api/validation'
import brandFaImg from '../assets/images/para-brand-fa.png'
import { useAuth } from '../auth/AuthContext'
import { PasswordInput, UsernameInput } from '../components/ui/CredentialInputs'
import { FieldError, FormNotice } from '../components/ui/FormNotice'
import { IconSpinner } from '../components/ui/Icons'
import { useToast } from '../components/ui/ToastProvider'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'
import { pad2 } from '../utils/jalaali'

type RedirectState = {
  from?: { pathname: string; search?: string; hash?: string }
}

function formatCountdown(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${pad2(m)}:${pad2(s)}`
}

export function LoginPage() {
  const { isAuthenticated, login, sessionExpired, clearSessionExpired } = useAuth()
  const { t } = useI18n()
  const { showToast } = useToast()
  const navigate = useNavigate()
  const location = useLocation()
  useDocumentTitle(t.auth.loginTitle)

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [persianKeyWarn, setPersianKeyWarn] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [attemptsLeft, setAttemptsLeft] = useState<number | null>(null)
  const [lockoutSec, setLockoutSec] = useState(0)

  const state = location.state as RedirectState | null
  const redirectTo = state?.from
    ? `${state.from.pathname}${state.from.search ?? ''}${state.from.hash ?? ''}`
    : '/my-stations'

  useEffect(() => {
    if (lockoutSec <= 0) return
    const timer = window.setInterval(() => {
      setLockoutSec((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [lockoutSec])

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (lockoutSec > 0 || submitting) return

    const clientErrs: FieldErrors = {}
    if (!username.trim()) clientErrs.username = [t.auth.requiredUsername]
    if (!password) clientErrs.password = [t.auth.requiredPassword]
    if (Object.keys(clientErrs).length > 0) {
      setFieldErrors(clientErrs)
      return
    }

    setSubmitting(true)
    setFieldErrors({})
    setFormError(null)
    setAttemptsLeft(null)

    try {
      await login(username, password)
      showToast(t.auth.loginSuccess, 'success')
      navigate(redirectTo, { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.kind === 'rate_limit' && err.body && typeof err.body === 'object') {
          const retry = Number((err.body as { retry_after_seconds?: unknown }).retry_after_seconds)
          setLockoutSec(Number.isFinite(retry) && retry > 0 ? Math.ceil(retry) : 60)
          setFormError(t.auth.lockedOutTitle)
        } else if (err.status === 400 && err.body && typeof err.body === 'object') {
          const parsed = parseFieldErrors(err.body)
          setFieldErrors(parsed)
          const rl = (err.body as { login_rate_limit?: { attempts_until_lockout?: number | null } })
            .login_rate_limit
          if (typeof rl?.attempts_until_lockout === 'number') {
            setAttemptsLeft(rl.attempts_until_lockout)
          }
          if (!parsed.username && !parsed.password) {
            setFormError(t.auth.invalidCredentials)
          }
        } else if (err.kind === 'network') {
          setFormError(t.common.networkError)
        } else {
          setFormError(extractErrorDetail(err.body) ?? t.common.unexpectedError)
        }
      } else {
        setFormError(t.common.unexpectedError)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-page">
      <div className="card login-card">
        <div className="login-card__brand">
          <img
            src={brandFaImg}
            alt={t.brand.companyName}
            className="login-card__logo login-card__logo--invert-dark"
          />
          <h1 style={{ fontSize: '1.25rem' }}>{t.auth.loginTitle}</h1>
          <p style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)' }}>
            {t.auth.loginSubtitle}
          </p>
        </div>

        {sessionExpired ? (
          <FormNotice
            variant="warning"
            message={t.auth.sessionExpired}
            onDismiss={clearSessionExpired}
          />
        ) : null}

        {persianKeyWarn ? (
          <FormNotice
            variant="info"
            message={t.auth.persianKeyboardWarning}
            onDismiss={() => setPersianKeyWarn(false)}
          />
        ) : null}

        {lockoutSec > 0 ? (
          <div className="lockout-box" role="alert">
            <strong>{t.auth.lockedOutTitle}</strong>
            <div>
              {t.auth.lockedOutCountdown}{' '}
              <span className="lockout-box__timer">{formatCountdown(lockoutSec)}</span>
            </div>
          </div>
        ) : formError ? (
          <FormNotice
            variant="error"
            message={
              <div>
                <div>{formError}</div>
                {attemptsLeft !== null ? (
                  <div style={{ marginTop: 4, fontSize: '0.8rem' }}>
                    {t.auth.attemptsRemainingPrefix}{' '}
                    <strong className="ltr-num">{attemptsLeft}</strong>
                  </div>
                ) : null}
              </div>
            }
          />
        ) : null}

        <form className="login-form" onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <label className="form-label" htmlFor="login-username">
              {t.auth.usernameLabel}
            </label>
            <UsernameInput
              id="login-username"
              autoComplete="username"
              placeholder={t.auth.usernamePlaceholder}
              value={username}
              onChange={(val) => {
                setUsername(val)
                if (fieldErrors.username) {
                  setFieldErrors((prev) => ({ ...prev, username: [] }))
                }
              }}
              onPersianScript={(d) => {
                if (d) setPersianKeyWarn(true)
              }}
              aria-invalid={fieldInvalidAttr(fieldErrors, 'username')}
              disabled={submitting || lockoutSec > 0}
            />
            <FieldError message={firstFieldError(fieldErrors, 'username')} />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="login-password">
              {t.auth.passwordLabel}
            </label>
            <PasswordInput
              id="login-password"
              autoComplete="current-password"
              placeholder={t.auth.passwordPlaceholder}
              value={password}
              onChange={(val) => {
                setPassword(val)
                if (fieldErrors.password) {
                  setFieldErrors((prev) => ({ ...prev, password: [] }))
                }
              }}
              onPersianScript={(d) => {
                if (d) setPersianKeyWarn(true)
              }}
              aria-invalid={fieldInvalidAttr(fieldErrors, 'password')}
              disabled={submitting || lockoutSec > 0}
            />
            <FieldError message={firstFieldError(fieldErrors, 'password')} />
          </div>

          <button
            type="submit"
            className="btn btn--primary btn--lg btn--full"
            disabled={submitting || lockoutSec > 0}
          >
            {submitting ? <IconSpinner size={17} /> : null}
            <span>{submitting ? t.auth.submitting : t.auth.submit}</span>
          </button>
        </form>
      </div>
    </div>
  )
}
