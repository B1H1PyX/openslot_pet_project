import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { login } from '../../api/auth'

// Public demo account (same as scripts/seed_demo.py); empty outside demo builds.
const DEMO = import.meta.env.VITE_DEMO === '1'
const DEMO_LOGIN = DEMO ? 'demo@openslot.local' : ''
const DEMO_PASSWORD = DEMO ? 'demo-password' : ''

export function LoginPage() {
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
        setError(session.error || 'Не вдалося увійти')
        return
      }
      navigate('/app', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка входу')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-shell">
      <form className="card auth-card" onSubmit={onSubmit}>
        <p className="chip">Онлайн-запис · OpenSlot</p>
        <h1>Вхід до кабінету</h1>
        <p className="muted">Керуйте записами клієнтів.</p>
        {DEMO ? (
          <p className="demo-hint small">
            Демо-акаунт уже підставлено: <strong>{DEMO_LOGIN}</strong> / <strong>{DEMO_PASSWORD}</strong>.
            Просто натисніть «Увійти».
          </p>
        ) : null}
        {error ? <div className="error">{error}</div> : null}
        <div className="field">
          <label htmlFor="email">Email</label>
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
          <label htmlFor="password">Пароль</label>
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
          {busy ? 'Входимо…' : 'Увійти'}
        </button>
        <p className="muted" style={{ marginTop: '1rem' }}>
          Немає акаунту? <Link to="/auth/register">Зареєструватись</Link>
        </p>
      </form>
    </main>
  )
}
