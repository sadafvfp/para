import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import { TRANSLATIONS, type Direction, type Language, type TranslationTree } from './translations'

const STORAGE_KEY = 'para-public-lang'

type LanguageContextValue = {
  lang: Language
  dir: Direction
  isRtl: boolean
  t: TranslationTree
  setLang: (lang: Language) => void
  toggleLang: () => void
}

const LanguageContext = createContext<LanguageContextValue | null>(null)

function readInitialLang(): Language {
  if (typeof document !== 'undefined' && document.documentElement.lang === 'en') {
    return 'en'
  }
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored === 'en' || stored === 'fa') {
      return stored
    }
  } catch {
    // Ignore storage errors
  }
  return 'fa'
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(readInitialLang)

  const dir: Direction = lang === 'fa' ? 'rtl' : 'ltr'
  const isRtl = dir === 'rtl'

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = dir
    try {
      localStorage.setItem(STORAGE_KEY, lang)
    } catch {
      // Ignore storage errors
    }
  }, [lang, dir])

  const setLang = useCallback((next: Language) => {
    setLangState(next)
  }, [])

  const toggleLang = useCallback(() => {
    setLangState((prev) => (prev === 'fa' ? 'en' : 'fa'))
  }, [])

  const value = useMemo<LanguageContextValue>(
    () => ({
      lang,
      dir,
      isRtl,
      t: TRANSLATIONS[lang],
      setLang,
      toggleLang,
    }),
    [lang, dir, isRtl, setLang, toggleLang],
  )

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useI18n(): LanguageContextValue {
  const ctx = useContext(LanguageContext)
  if (!ctx) {
    throw new Error('useI18n must be used inside LanguageProvider')
  }
  return ctx
}
