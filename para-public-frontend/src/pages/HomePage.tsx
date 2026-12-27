import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { fetchCategoryLatest } from '../api/monitoring'
import aqiIcon from '../assets/images/aqi-icon.png'
import chimneyIcon from '../assets/images/chimney-icon.png'
import soundPin from '../assets/images/sound.png'
import wall1 from '../assets/images/wall1.jpg'
import wall2 from '../assets/images/wall2.png'
import { useAuth } from '../auth/AuthContext'
import { IconChevronLeft, IconChevronRight, IconGlobe, IconMapPin } from '../components/ui/Icons'
import { CATEGORY_CONFIGS } from '../domain/categories'
import { GRANULARITY, type LatestItem } from '../domain/types'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'

export function HomePage() {
  const { isAuthenticated } = useAuth()
  const { isRtl, t } = useI18n()
  useDocumentTitle()

  const [slideIndex, setSlideIndex] = useState(0)
  const [airItems, setAirItems] = useState<LatestItem[]>([])

  const slides = useMemo(
    () => [
      {
        image: wall2,
        title: t.home.heroSlide1Title,
        subtitle: t.home.heroSlide1Subtitle,
      },
      {
        image: wall1,
        title: t.home.heroSlide2Title,
        subtitle: t.home.heroSlide2Subtitle,
      },
    ],
    [t],
  )

  useEffect(() => {
    const timer = window.setInterval(() => {
      setSlideIndex((prev) => (prev + 1) % slides.length)
    }, 7000)
    return () => window.clearInterval(timer)
  }, [slides.length])

  useEffect(() => {
    let active = true
    fetchCategoryLatest('air', {
      granularity: GRANULARITY.TWELVE_HOURS,
      notifyOnUnauthorized: false,
    })
      .then((rows) => {
        if (active) {
          setAirItems(rows.filter((r) => r.sub_device_type === null))
        }
      })
      .catch(() => {
        // Silently skip live KPI strip if backend is offline
      })
    return () => {
      active = false
    }
  }, [])

  const airStats = useMemo(() => {
    if (airItems.length === 0) return null
    let clean = 0
    let unhealthy = 0
    let sum = 0
    let countValid = 0
    for (const item of airItems) {
      const aqi = Number(item.data?.aqi)
      if (!Number.isFinite(aqi) || aqi < 0) continue
      countValid += 1
      sum += aqi
      if (aqi <= 100) clean += 1
      else unhealthy += 1
    }
    return {
      total: airItems.length,
      clean,
      unhealthy,
      avgAqi: countValid > 0 ? Math.round(sum / countValid) : null,
    }
  }, [airItems])

  const ArrowIcon = isRtl ? IconChevronLeft : IconChevronRight
  const currentSlide = slides[slideIndex]

  const services = [
    {
      category: 'air' as const,
      title: t.categories.air.title,
      desc: t.home.serviceAirDesc,
      to: CATEGORY_CONFIGS.air.routePath,
      accent: CATEGORY_CONFIGS.air.accentColor,
      icon: <img src={aqiIcon} alt={t.categories.air.title} />,
    },
    {
      category: 'sound' as const,
      title: t.categories.sound.title,
      desc: t.home.serviceSoundDesc,
      to: CATEGORY_CONFIGS.sound.routePath,
      accent: CATEGORY_CONFIGS.sound.accentColor,
      icon: <img src={soundPin} alt={t.categories.sound.title} />,
    },
    {
      category: 'weather' as const,
      title: t.categories.weather.title,
      desc: t.home.serviceWeatherDesc,
      to: CATEGORY_CONFIGS.weather.routePath,
      accent: CATEGORY_CONFIGS.weather.accentColor,
      icon: <IconGlobe size={28} style={{ color: CATEGORY_CONFIGS.weather.accentColor }} />,
    },
    {
      category: 'stack' as const,
      title: t.categories.stack.title,
      desc: t.home.serviceStackDesc,
      to: CATEGORY_CONFIGS.stack.routePath,
      accent: CATEGORY_CONFIGS.stack.accentColor,
      icon: <img src={chimneyIcon} alt={t.categories.stack.title} />,
    },
    {
      category: 'water' as const,
      title: t.categories.water.title,
      desc: t.home.serviceWaterDesc,
      to: CATEGORY_CONFIGS.water.routePath,
      accent: CATEGORY_CONFIGS.water.accentColor,
      icon: <IconMapPin size={28} style={{ color: CATEGORY_CONFIGS.water.accentColor }} />,
    },
  ]

  return (
    <div>
      <section className="hero">
        <img
          src={currentSlide.image}
          alt={currentSlide.title}
          className="hero__bg"
        />
        <div className="hero__overlay" />
        <div className="container">
          <div className="hero__content">
            <span className="hero__eyebrow">{t.brand.companyName}</span>
            <h1 className="hero__title">{currentSlide.title}</h1>
            <p className="hero__subtitle">{currentSlide.subtitle}</p>
            <div className="hero__cta">
              <Link to="/payesh" className="btn btn--primary btn--lg">
                <span>{t.home.heroCtaAir}</span>
                <ArrowIcon size={18} />
              </Link>
              {isAuthenticated ? (
                <Link to="/my-stations" className="btn btn--outline btn--lg">
                  {t.home.heroCtaStations}
                </Link>
              ) : (
                <Link to="/login" className="btn btn--outline btn--lg">
                  {t.home.heroCtaLogin}
                </Link>
              )}
            </div>
          </div>
        </div>
        <div className="hero__dots" role="tablist" aria-label="Hero slides">
          {slides.map((s, idx) => (
            <button
              key={s.title}
              type="button"
              role="tab"
              aria-selected={idx === slideIndex}
              aria-label={s.title}
              className={`hero__dot${idx === slideIndex ? ' hero__dot--active' : ''}`}
              onClick={() => setSlideIndex(idx)}
            />
          ))}
        </div>
      </section>

      {airStats ? (
        <div className="container">
          <div className="kpi-strip" aria-label={t.home.liveSummaryTitle}>
            <div className="kpi-card">
              <span className="kpi-card__label">{t.home.liveSummaryActive}</span>
              <span className="kpi-card__value ltr-num">{airStats.total}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-card__label">{t.home.liveSummaryClean}</span>
              <span className="kpi-card__value ltr-num" style={{ color: 'var(--color-success)' }}>
                {airStats.clean}
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-card__label">{t.home.liveSummaryUnhealthy}</span>
              <span className="kpi-card__value ltr-num" style={{ color: 'var(--color-warning)' }}>
                {airStats.unhealthy}
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-card__label">{t.home.liveSummaryAvgAqi}</span>
              <span className="kpi-card__value ltr-num">
                {airStats.avgAqi !== null ? airStats.avgAqi : '—'}
              </span>
            </div>
          </div>
        </div>
      ) : null}

      <section className="container page-section" style={{ paddingTop: '2.5rem' }}>
        <div className="section-heading">
          <h2 className="section-heading__title">{t.home.servicesTitle}</h2>
          <p className="section-heading__sub">{t.home.servicesSubtitle}</p>
        </div>

        <div className="services-grid">
          {services.map((svc) => (
            <Link key={svc.category} to={svc.to} className="service-card">
              <div
                className="service-card__icon"
                style={{ backgroundColor: `${svc.accent}1a` }}
              >
                {svc.icon}
              </div>
              <h3 className="service-card__title">{svc.title}</h3>
              <p className="service-card__desc">{svc.desc}</p>
              <span className="service-card__cta">
                <span>{t.home.viewSystem}</span>
                <ArrowIcon size={15} />
              </span>
            </Link>
          ))}
        </div>
      </section>

      <section className="about-band">
        <div className="container">
          <div className="about-band__inner">
            <h2 className="about-band__title">{t.home.aboutTitle}</h2>
            <p className="about-band__text">{t.home.aboutText1}</p>
            <p className="about-band__text">{t.home.aboutText2}</p>
          </div>
        </div>
      </section>
    </div>
  )
}
