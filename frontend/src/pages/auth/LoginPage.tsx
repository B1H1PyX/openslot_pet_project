import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { login } from '../../api/auth'
import { PrefsButtons } from '../../components/PrefsButtons'
import { useI18n } from '../../i18n'

// Public demo account (same as scripts/seed_demo.py); empty outside demo builds.
const DEMO = import.meta.env.VITE_DEMO === '1'
const DEMO_LOGIN = DEMO ? 'demo@openslot.local' : ''
const DEMO_PASSWORD = DEMO ? 'demo-password' : ''

export function LoginPage() {
  const { t } = useI18n()
  const navigate = useNavigate()
  const [email, setEmail] = useState(DEMO_LOGIN)
  const [password, setPassword] = useState(DEMO_PASSWORD)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const session = await login(email, password)
      if (!session.ok || !session.authenticated) {
        setError(session.error || t('login.failed'))
        return
      }
      navigate('/app', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : t('login.error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-shell">
      <PrefsButtons className="auth-prefs" />
      <form className="card auth-card" onSubmit={onSubmit}>
        <p className="chip">{t('login.chip')}</p>
        <h1>{t('login.title')}</h1>
        <p className="muted">{t('login.lead')}</p>
        {DEMO ? (
          <p className="demo-hint small">
            {t('login.demoHint', { login: DEMO_LOGIN, password: DEMO_PASSWORD })}
          </p>
        ) : null}
        {error ? <div className="error">{error}</div> : null}
        <div className="field">
          <label htmlFor="email">{t('login.email')}</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">{t('login.password')}</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? t('login.busy') : t('login.submit')}
        </button>
        <p className="muted" style={{ marginTop: '1rem' }}>
          {t('login.noAccount')} <Link to="/auth/register">{t('login.register')}</Link>
        </p>
      </form>
    </main>
  )
}
