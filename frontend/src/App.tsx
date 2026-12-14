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

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<RootRedirect />} />
        <Route path="/auth/login" element={<LoginPage />} />
        <Route path="/auth/register" element={<RegisterPage />} />
        <Route path="/app" element={<AppShell />}>
          <Route index element={<AppHome />} />
          <Route path="appointments" element={<AppAppointments title="Записи" />} />
          <Route path="services" element={<AppServices />} />
          <Route path="schedule" element={<AppAppointments title="Розклад" />} />
          <Route path="customers" element={<PlaceholderPage title="Клієнти" />} />
          <Route path="bot" element={<AppBot />} />
          <Route path="billing" element={<AppBilling />} />
          <Route path="settings" element={<AppSettings />} />
        </Route>
        {/* /admin and public /b intentionally NOT in SPA v1 */}
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
