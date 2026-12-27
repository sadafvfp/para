import { Link } from 'react-router-dom'

import enamadImg from '../../assets/images/enamad.png'
import logoWhite from '../../assets/images/Para-Logo.png'
import { CATEGORY_CONFIGS, CATEGORY_ORDER } from '../../domain/categories'
import { useI18n } from '../../i18n/LanguageContext'
import { IconMail, IconPhone } from '../ui/Icons'

export function Footer() {
  const { t } = useI18n()

  return (
    <footer className="footer">
      <div className="container">
        <div className="footer__grid">
          <div className="footer__col footer__brand-col">
            <img src={logoWhite} alt={t.brand.companyName} className="footer__logo" />
            <h3 className="footer__heading">{t.brand.companyName}</h3>
            <p className="footer__text">{t.brand.founded}</p>
            <p className="footer__text">{t.brand.specialty}</p>
          </div>

          <div className="footer__col">
            <h3 className="footer__heading">{t.footer.quickLinks}</h3>
            <ul className="footer__links">
              {CATEGORY_ORDER.map((cat) => (
                <li key={cat}>
                  <Link to={CATEGORY_CONFIGS[cat].routePath} className="footer__link">
                    {t.nav[cat]}
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          <div className="footer__col">
            <h3 className="footer__heading">{t.footer.contact}</h3>
            <ul className="footer__contact-list">
              <li>
                <strong>{t.footer.addressLabel}</strong> {t.footer.addressValue}
              </li>
              <li>
                <strong>{t.footer.phoneLabel}</strong>
                <div className="footer__contact-chips">
                  <a href="tel:+982166174193" className="footer__chip">
                    <IconPhone size={13} />
                    <span>021-66174193</span>
                  </a>
                  <a href="tel:+982166951273" className="footer__chip">
                    <IconPhone size={13} />
                    <span>021-66951273</span>
                  </a>
                </div>
              </li>
              <li>
                <strong>{t.footer.emailLabel}</strong>
                <div className="footer__contact-chips">
                  <a href="mailto:parapayesh@gmail.com" className="footer__chip">
                    <IconMail size={13} />
                    <span>parapayesh@gmail.com</span>
                  </a>
                </div>
              </li>
              <li>
                <strong>{t.footer.faxLabel}</strong>{' '}
                <span className="ltr-num">021-66951273</span>
              </li>
            </ul>
          </div>

          <div className="footer__col">
            <h3 className="footer__heading">{t.footer.enamad}</h3>
            <a
              referrerPolicy="origin"
              target="_blank"
              rel="noreferrer"
              href="https://trustseal.enamad.ir/?id=454970&Code=xVTow1g3yn0T6vKDrXD7x3ww6d5GBhj6"
              className="footer__enamad"
            >
              <img
                referrerPolicy="origin"
                src={enamadImg}
                alt={t.footer.enamad}
              />
            </a>
          </div>
        </div>
      </div>

      <div className="footer__bottom">
        <div className="container">{t.footer.copyright}</div>
      </div>
    </footer>
  )
}
