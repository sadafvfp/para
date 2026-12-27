import { Link } from 'react-router-dom'

import { EmptyState } from '../components/ui/StateViews'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { useI18n } from '../i18n/LanguageContext'

export function NotFoundPage() {
  const { t } = useI18n()
  useDocumentTitle(t.common.notFoundTitle)

  return (
    <div className="container page-section">
      <EmptyState
        title={t.common.notFoundTitle}
        description={t.common.notFoundDesc}
        action={
          <Link to="/" className="btn btn--primary">
            {t.auth.backHome}
          </Link>
        }
      />
    </div>
  )
}
