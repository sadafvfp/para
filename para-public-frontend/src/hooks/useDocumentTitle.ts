import { useEffect } from 'react'
import { useI18n } from '../i18n/LanguageContext'

export function useDocumentTitle(pageTitle?: string) {
  const { t } = useI18n()

  useEffect(() => {
    document.title = pageTitle
      ? `${pageTitle} | ${t.brand.shortName}`
      : t.brand.titleSuffix
  }, [pageTitle, t.brand.shortName, t.brand.titleSuffix])
}
