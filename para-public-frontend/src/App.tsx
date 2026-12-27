import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useParams } from 'react-router-dom'

import { AuthProvider } from './auth/AuthContext'
import { AppShell } from './components/layout/AppShell'
import { ProtectedRoute } from './components/layout/ProtectedRoute'
import { ErrorBoundary, LoadingState } from './components/ui/StateViews'
import { ToastProvider } from './components/ui/ToastProvider'
import type { DeviceCategory } from './domain/types'
import { LanguageProvider, useI18n } from './i18n/LanguageContext'
import { ThemeProvider } from './theme/ThemeContext'
import { encodeSlugSegment, safeDecodeSlug } from './utils/format'

const HomePage = lazy(() =>
  import('./pages/HomePage').then((m) => ({ default: m.HomePage })),
)
const CategoryMonitoringPage = lazy(() =>
  import('./pages/CategoryMonitoringPage').then((m) => ({ default: m.CategoryMonitoringPage })),
)
const StationDetailPage = lazy(() =>
  import('./pages/StationDetailPage').then((m) => ({ default: m.StationDetailPage })),
)
const StationHistoryPage = lazy(() =>
  import('./pages/StationHistoryPage').then((m) => ({ default: m.StationHistoryPage })),
)
const StationChartsPage = lazy(() =>
  import('./pages/StationChartsPage').then((m) => ({ default: m.StationChartsPage })),
)
const MyStationsPage = lazy(() =>
  import('./pages/MyStationsPage').then((m) => ({ default: m.MyStationsPage })),
)
const LoginPage = lazy(() =>
  import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })),
)
const UrbanTvPage = lazy(() =>
  import('./pages/UrbanTvPage').then((m) => ({ default: m.UrbanTvPage })),
)
const NotFoundPage = lazy(() =>
  import('./pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })),
)

function LegacySlugRedirect({
  targetPrefix,
  category,
  suffix = '',
}: {
  targetPrefix: 'history' | 'charts' | 'station'
  category: DeviceCategory
  suffix?: string
}) {
  const { slug } = useParams<{ slug: string }>()
  const encoded = encodeSlugSegment(safeDecodeSlug(slug))
  return <Navigate to={`/${targetPrefix}/${category}/${encoded}${suffix}`} replace />
}

function AppRoutes() {
  const { t } = useI18n()

  return (
    <ErrorBoundary
      title={t.common.errorBoundaryTitle}
      description={t.common.errorBoundaryDesc}
      reloadLabel={t.common.reloadPage}
    >
      <Suspense
        fallback={
          <div className="container page-section">
            <LoadingState />
          </div>
        }
      >
        <Routes>
          {/* Fullscreen Urban-TV kiosk (no navbar/footer) */}
          <Route path="/Urban-TV/:slug" element={<UrbanTvPage />} />

          {/* Main public layout */}
          <Route element={<AppShell />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/login" element={<LoginPage />} />

            {/* 5 Public Monitoring Domains */}
            <Route path="/payesh" element={<CategoryMonitoringPage category="air" />} />
            <Route path="/sound" element={<CategoryMonitoringPage category="sound" />} />
            <Route path="/weather" element={<CategoryMonitoringPage category="weather" />} />
            <Route path="/stacks" element={<CategoryMonitoringPage category="stack" />} />
            <Route path="/water" element={<CategoryMonitoringPage category="water" />} />

            {/* Single-station detail (public Air/Sound snapshot + full authenticated view) */}
            <Route path="/station/:category/:slug" element={<StationDetailPage />} />
            <Route path="/stations/:slug" element={<StationDetailPage forcedCategory="air" />} />

            {/* Authenticated regular-user routes */}
            <Route element={<ProtectedRoute />}>
              <Route path="/my-stations" element={<MyStationsPage />} />
              <Route path="/history/:category/:slug" element={<StationHistoryPage />} />
              <Route path="/charts/:category/:slug" element={<StationChartsPage />} />
            </Route>

            {/* Legacy bookmark redirects (regular-user routes only — zero company routes) */}
            <Route
              path="/station-data/:slug"
              element={<LegacySlugRedirect targetPrefix="history" category="air" />}
            />
            <Route
              path="/station-charts/:slug"
              element={<LegacySlugRedirect targetPrefix="charts" category="air" />}
            />
            <Route
              path="/sound-data/:slug"
              element={<LegacySlugRedirect targetPrefix="history" category="sound" />}
            />
            <Route
              path="/soundStation-charts/:slug"
              element={<LegacySlugRedirect targetPrefix="charts" category="sound" />}
            />
            <Route
              path="/stack-data/:slug"
              element={<LegacySlugRedirect targetPrefix="history" category="stack" />}
            />
            <Route
              path="/SATA-history/:slug"
              element={<LegacySlugRedirect targetPrefix="history" category="weather" />}
            />
            <Route
              path="/multigas-history/:slug"
              element={
                <LegacySlugRedirect
                  targetPrefix="history"
                  category="air"
                  suffix="?sub=multi_gas"
                />
              }
            />

            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </Suspense>
    </ErrorBoundary>
  )
}

export function App() {
  return (
    <ThemeProvider>
      <LanguageProvider>
        <ToastProvider>
          <BrowserRouter>
            <AuthProvider>
              <AppRoutes />
            </AuthProvider>
          </BrowserRouter>
        </ToastProvider>
      </LanguageProvider>
    </ThemeProvider>
  )
}

export default App
