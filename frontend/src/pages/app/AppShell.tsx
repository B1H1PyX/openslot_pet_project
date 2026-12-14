import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { fetchMe, logout, rememberCsrf } from '../../api/auth'
import type { AuthSession } from '../../api/auth'
import { useI18n } from '../../i18n'
import type { MessageKey } from '../../i18n/messages'
import { PrefsButtons } from '../../components/PrefsButtons'

const DEMO = import.meta.env.VITE_DEMO === '1'

// With the real server these sections are still Jinja pages (see backend/app/api/spa_static.py).
// A full page load opens the real page instead of a React placeholder at the same URL.
const SERVER_PAGES = new Set(['/app/customers', '/app/settings'])

const NAV: Array<{ to: string; end?: boolean; label: MessageKey }> = [
  { to: '/app', end: true, label: 'nav.home' },
  { to: '/app/appointments', label: 'nav.appointments' },
  { to: '/app/services', label: 'nav.services' },
  { to: '/app/schedule', label: 'nav.schedule' },
  { to: '/app/customers', label: 'nav.customers' },
  { to: '/app/bot', label: 'nav.bot' },
  { to: '/app/billing', label: 'nav.billing' },
]

function linkClass({ isActive }: { isActive: boolean }) {
  return isActive ? 'nav-link active' : 'nav-link'
}

export function AppShell() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { t } = useI18n()
  const [session, setSession] = useState<AuthSession | null>(null)
  const [loading, setLoading] = useState(true)
  const [menuOpen, setMenuOpen] = useState(false)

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

  // A new section starts at the top, not at the previous page's scroll offset.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  async function onLogout() {
    await logout()
    navigate('/auth/login', { replace: true })
  }

  if (loading || !session) {
    return (
      <main className="auth-shell">
        <p className="muted">{t('shell.loading')}</p>
      </main>
    )
  }

  const biz = session.businesses.find((b) => b.id === session.business_id)
  const closeMenu = () => setMenuOpen(false)
  const serverPage = (to: string) => !DEMO && SERVER_PAGES.has(to)

  return (
    <div className="app-layout">
      <aside className={menuOpen ? 'app-side open' : 'app-side'}>
        <div className="app-side-head">
          <div>
            <div className="brand">
              <strong>OpenSlot</strong>
              <span className="chip">{t('nav.brandChip')}</span>
            </div>
            <p className="biz-name">{biz?.name || t('nav.business')}</p>
          </div>
          <button
            type="button"
            className="btn secondary menu-toggle"
            aria-expanded={menuOpen}
            aria-controls="app-side-body"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? t('nav.close') : t('nav.menu')}
          </button>
        </div>
        <div className="app-side-body" id="app-side-body">
          <nav aria-label={t('nav.main')}>
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                reloadDocument={serverPage(item.to)}
                className={linkClass}
                onClick={closeMenu}
              >
                {t(item.label)}
              </NavLink>
            ))}
          </nav>
          <div className="side-foot">
            <NavLink
              to="/app/settings"
              reloadDocument={serverPage('/app/settings')}
              className={linkClass}
              onClick={closeMenu}
            >
              {t('nav.settings')}
            </NavLink>
            <PrefsButtons />
            <button type="button" className="btn secondary" onClick={onLogout}>
              {t('nav.logout')}
            </button>
          </div>
        </div>
      </aside>
      <section className="app-main">
        <Outlet context={{ session }} />
      </section>
    </div>
  )
}
