import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'

import { fetchCategoryCounts } from '../api/monitoring'
import aqiIcon from '../assets/images/aqi-icon.png'
import chimneyIcon from '../assets/images/chimney-icon.png'
import soundPin from '../assets/images/sound.png'
import wall1 from '../assets/images/wall1.jpg'
import wall2 from '../assets/images/wall2.png'
import { useAuth } from '../auth/AuthContext'
import { IconChevronLeft, IconChevronRight, IconGlobe, IconMapPin } from '../components/ui/Icons'
import { CATEGORY_CONFIGS, CATEGORY_ORDER } from '../domain/categories'
import type { CategoryCountsResponse } from '../domain/types'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'

export function HomePage() {
  const { isAuthenticated } = useAuth()
  const { dir, isRtl, t } = useI18n()
  useDocumentTitle()

  const [slideIndex, setSlideIndex] = useState(0)
  const [categoryCounts, setCategoryCounts] = useState<CategoryCountsResponse | null>(null)
  const [countsFailed, setCountsFailed] = useState(false)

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
    fetchCategoryCounts()
      .then((res) => {
        if (active) {
          setCategoryCounts(res)
          setCountsFailed(false)
        }
      })
      .catch(() => {
        // Silently skip category KPI strip if backend is offline
        if (active) {
          setCountsFailed(true)
        }
      })
    return () => {
      active = false
    }
  }, [])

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
        {slides.map((s, idx) => (
          <img
            key={s.image}
            src={s.image}
            alt={idx === slideIndex ? s.title : ''}
            aria-hidden={idx !== slideIndex}
            className={`hero__bg${idx === slideIndex ? ' hero__bg--active' : ''}`}
          />
        ))}
        <div className="hero__overlay" />
        <div className="container">
          <div className="hero__content">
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
              ) : null}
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

      {!countsFailed ? (
        <div className="container">
          <div className="kpi-strip" aria-label={t.categoryCounts.sectionLabel}>
            {CATEGORY_ORDER.map((category) => {
              const cfg = CATEGORY_CONFIGS[category]
              const count = categoryCounts ? categoryCounts.counts[category] : null
              return (
                <Link
                  key={category}
                  to={cfg.routePath}
                  className="kpi-card"
                  style={{ '--kpi-accent': cfg.accentColor } as CSSProperties}
                >
                  <span className="kpi-card__label">{t.categoryCounts[category]}</span>
                  <span className="kpi-card__value ltr-num">
                    {count !== null ? count : '—'}
                  </span>
                </Link>
              )
            })}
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

      <section className="about-band" dir={dir}>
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
