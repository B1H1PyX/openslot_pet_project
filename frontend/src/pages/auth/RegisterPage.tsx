import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { register } from '../../api/auth'
import { PrefsButtons } from '../../components/PrefsButtons'
import { useI18n } from '../../i18n'

export function RegisterPage() {
  const { t } = useI18n()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [businessName, setBusinessName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const session = await register({
        email,
        password,
        full_name: fullName,
        business_name: businessName,
      })
      if (!session.ok || !session.authenticated) {
        setError(session.error || t('register.failed'))
        return
      }
      navigate('/app', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : t('register.error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-shell">
      <PrefsButtons className="auth-prefs" />
      <form className="card auth-card" onSubmit={onSubmit}>
        <p className="chip">{t('register.chip')}</p>
        <h1>{t('register.title')}</h1>
        <p className="muted">{t('register.lead')}</p>
        {error ? <div className="error">{error}</div> : null}
        <div className="field">
          <label htmlFor="business">{t('register.business')}</label>
          <input
            id="business"
            required
            value={businessName}
            onChange={(e) => setBusinessName(e.target.value)}
            placeholder={t('register.businessPlaceholder')}
          />
        </div>
        <div className="field">
          <label htmlFor="name">{t('register.name')}</label>
          <input
            id="name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            autoComplete="name"
          />
        </div>
        <div className="field">
          <label htmlFor="email">{t('login.email')}</label>
          <input
            id="email"
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">{t('register.password')}</label>
          <input
            id="password"
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? t('register.busy') : t('register.submit')}
        </button>
        <p className="muted" style={{ marginTop: '1rem' }}>
          {t('register.haveAccount')} <Link to="/auth/login">{t('register.login')}</Link>
        </p>
      </form>
    </main>
  )
}
