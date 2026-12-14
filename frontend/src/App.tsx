import { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './pages/app/AppShell'
import { AppHome } from './pages/app/AppHome'
import { AppSettings } from './pages/app/AppSettings'
import { AppServices } from './pages/app/AppServices'
import { AppAppointments } from './pages/app/AppAppointments'
import { AppBot } from './pages/app/AppBot'
import { AppBilling } from './pages/app/AppBilling'
import { PlaceholderPage } from './pages/app/PlaceholderPage'
import { LoginPage } from './pages/auth/LoginPage'
import { RegisterPage } from './pages/auth/RegisterPage'
import { RootRedirect } from './pages/RootRedirect'

// Demo-only screens (static GitHub Pages build). Null in production, so the
// bundler drops the imports together with the routes below.
const DEMO = import.meta.env.VITE_DEMO === '1'
const DemoBanner = DEMO ? lazy(() => import('./demo/DemoBanner')) : null
const DemoPayPage = DEMO ? lazy(() => import('./demo/DemoPayPage')) : null
const DemoPublicPage = DEMO ? lazy(() => import('./demo/DemoPublicPage')) : null

// '/' in production; '/openslot_pet_project/demo' on GitHub Pages.
const BASENAME = import.meta.env.BASE_URL.replace(/\/$/, '') || '/'

export default function App() {
  return (
    <BrowserRouter basename={BASENAME}>
      {DemoBanner ? (
        <Suspense fallback={null}>
          <DemoBanner />
        </Suspense>
      ) : null}
      <Routes>
        <Route path="/" element={<RootRedirect />} />
        <Route path="/auth/login" element={<LoginPage />} />
        <Route path="/auth/register" element={<RegisterPage />} />
        <Route path="/app" element={<AppShell />}>
          <Route index element={<AppHome />} />
          <Route path="appointments" element={<AppAppointments />} />
          <Route path="services" element={<AppServices />} />
          <Route path="schedule" element={<AppAppointments title="nav.schedule" />} />
          <Route
            path="customers"
            element={
              <PlaceholderPage
                title="nav.customers"
                hint={DEMO ? 'placeholder.customersDemo' : undefined}
              />
            }
          />
          <Route path="bot" element={<AppBot />} />
          <Route path="billing" element={<AppBilling />} />
          <Route path="settings" element={<AppSettings />} />
        </Route>
        {DemoPayPage ? (
          <Route
            path="/pay/:orderId"
            element={
              <Suspense fallback={null}>
                <DemoPayPage />
              </Suspense>
            }
          />
        ) : null}
        {DemoPublicPage ? (
          <Route
            path="/b/:slug"
            element={
              <Suspense fallback={null}>
                <DemoPublicPage />
              </Suspense>
            }
          />
        ) : null}
        {/* /admin and public /b intentionally NOT in SPA v1 (the demo build adds its own /b) */}
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
