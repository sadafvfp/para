import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import logoWhite from '../../assets/images/Para-Logo.png'
import logoGrey from '../../assets/images/Para-Logo1.png'
import { useAuth } from '../../auth/AuthContext'
import { CATEGORY_CONFIGS, CATEGORY_ORDER } from '../../domain/categories'
import { useI18n } from '../../i18n/LanguageContext'
import { useTheme } from '../../theme/ThemeContext'
import {
  IconChevronDown,
  IconClose,
  IconGlobe,
  IconLogout,
  IconMenu,
  IconMoon,
  IconSun,
} from '../ui/Icons'
import { useToast } from '../ui/ToastProvider'

export function Navbar() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { user, isAuthenticated, logout } = useAuth()
  const { lang, toggleLang, t } = useI18n()
  const { theme, toggleTheme } = useTheme()
  const { showToast } = useToast()

  const [mobileOpen, setMobileOpen] = useState(false)
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const dropdownRef = useRef<HTMLDivElement>(null)

  const isSystemActive = CATEGORY_ORDER.some((cat) =>
    pathname.startsWith(CATEGORY_CONFIGS[cat].routePath),
  )

  useEffect(() => {
    setMobileOpen(false)
    setDropdownOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!dropdownOpen) return
    function onClickOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false)
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setDropdownOpen(false)
    }
    document.addEventListener('mousedown', onClickOutside)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onClickOutside)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [dropdownOpen])

  async function handleLogout() {
    await logout()
    showToast(t.auth.logoutSuccess, 'info')
    navigate('/')
  }

  return (
    <header className="navbar">
      <div className="container navbar__inner">
        <Link to="/" className="navbar__brand">
          <span className="navbar__logo-wrap">
            <img
              src={logoWhite}
              alt={t.brand.shortName}
              className="navbar__logo navbar__logo--default"
            />
            <img
              src={logoGrey}
              alt=""
              aria-hidden="true"
              className="navbar__logo navbar__logo--hover"
            />
          </span>
          <span className="navbar__brand-text">
            <span className="navbar__brand-title">{t.brand.shortName}</span>
            <span className="navbar__brand-sub">{t.brand.companyName}</span>
          </span>
        </Link>

        <nav
          className={`navbar__nav${mobileOpen ? ' navbar__nav--open' : ''}`}
          aria-label="Main navigation"
        >
          <Link
            to="/"
            className={`navbar__link${pathname === '/' ? ' navbar__link--active' : ''}`}
          >
            {t.nav.home}
          </Link>

          <div className="navbar__dropdown" ref={dropdownRef}>
            <button
              type="button"
              className={`navbar__link${isSystemActive ? ' navbar__link--active' : ''}`}
              aria-expanded={dropdownOpen}
              aria-haspopup="menu"
              onClick={() => setDropdownOpen((v) => !v)}
            >
              <span>{t.nav.systems}</span>
              <IconChevronDown size={15} />
            </button>

            {dropdownOpen ? (
              <div className="navbar__dropdown-menu" role="menu">
                {CATEGORY_ORDER.map((cat) => {
                  const cfg = CATEGORY_CONFIGS[cat]
                  const active = pathname === cfg.routePath
                  return (
                    <Link
                      key={cat}
                      to={cfg.routePath}
                      role="menuitem"
                      className={`navbar__dropdown-item${active ? ' navbar__dropdown-item--active' : ''}`}
                    >
                      <span
                        className="navbar__dropdown-dot"
                        style={{ backgroundColor: cfg.accentColor }}
                        aria-hidden="true"
                      />
                      <span>{t.nav[cat]}</span>
                    </Link>
                  )
                })}
              </div>
            ) : null}
          </div>

          {isAuthenticated ? (
            <Link
              to="/my-stations"
              className={`navbar__link${pathname === '/my-stations' ? ' navbar__link--active' : ''}`}
            >
              {t.nav.myStations}
            </Link>
          ) : null}
        </nav>

        <div className="navbar__actions">
          <button
            type="button"
            className="navbar__icon-btn"
            onClick={toggleLang}
            title={t.nav.switchLang}
            aria-label={t.nav.switchLang}
          >
            <IconGlobe size={16} />
            <span>{lang === 'fa' ? 'EN' : 'فا'}</span>
          </button>

          <button
            type="button"
            className="navbar__icon-btn"
            onClick={toggleTheme}
            title={theme === 'dark' ? t.nav.switchThemeLight : t.nav.switchThemeDark}
            aria-label={theme === 'dark' ? t.nav.switchThemeLight : t.nav.switchThemeDark}
          >
            {theme === 'dark' ? <IconSun size={16} /> : <IconMoon size={16} />}
          </button>

          {isAuthenticated && user ? (
            <>
              <span
                className="navbar__user-pill"
                title={`${t.nav.signedInAs}: ${user.username}`}
              >
                <span className="navbar__user-avatar" aria-hidden="true">
                  {user.username.slice(0, 1).toUpperCase()}
                </span>
                <span className="navbar__user-name">{user.username}</span>
              </span>
              <button
                type="button"
                className="navbar__icon-btn"
                onClick={handleLogout}
                title={t.nav.logout}
                aria-label={t.nav.logout}
              >
                <IconLogout size={16} />
              </button>
            </>
          ) : (
            <Link to="/login" className="navbar__icon-btn navbar__login-btn">
              {t.nav.login}
            </Link>
          )}

          <button
            type="button"
            className="navbar__icon-btn navbar__hamburger"
            aria-label={t.nav.menuToggle}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((v) => !v)}
          >
            {mobileOpen ? <IconClose size={18} /> : <IconMenu size={18} />}
          </button>
        </div>
      </div>
    </header>
  )
}
