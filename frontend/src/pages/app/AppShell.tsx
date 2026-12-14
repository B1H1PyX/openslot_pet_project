import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { fetchMe, logout, rememberCsrf } from '../../api/auth'
import type { AuthSession } from '../../api/auth'

const NAV = [
  { to: '/app', end: true, label: 'Огляд' },
  { to: '/app/appointments', label: 'Записи' },
  { to: '/app/services', label: 'Послуги' },
  { to: '/app/schedule', label: 'Розклад' },
  { to: '/app/customers', label: 'Клієнти' },
  { to: '/app/bot', label: 'Telegram-бот' },
  { to: '/app/billing', label: 'Підписка' },
]

export function AppShell() {
  const navigate = useNavigate()
  const [session, setSession] = useState<AuthSession | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const me = await fetchMe()
        if (cancelled) return
        if (!me.authenticated) {
          navigate('/auth/login', { replace: true })
          return
        }
        rememberCsrf(me.csrf_token)
        setSession(me)
      } catch {
        if (!cancelled) navigate('/auth/login', { replace: true })
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [navigate])

  async function onLogout() {
    await logout()
    navigate('/auth/login', { replace: true })
  }

  if (loading || !session) {
    return (
      <main className="auth-shell">
        <p className="muted">Завантаження кабінету…</p>
      </main>
    )
  }

  const biz = session.businesses.find((b) => b.id === session.business_id)

  return (
    <div className="app-layout">
      <aside className="app-side">
        <div className="brand">
          <strong>OpenSlot</strong>
          <span className="chip">Запис</span>
        </div>
        <p className="biz-name">{biz?.name || 'Бізнес'}</p>
        <nav>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <NavLink to="/app/settings" className="nav-link">
            Налаштування
          </NavLink>
          <button type="button" className="btn secondary" onClick={onLogout}>
            Вийти
          </button>
        </div>
      </aside>
      <section className="app-main">
        <Outlet context={{ session }} />
      </section>
    </div>
  )
}
