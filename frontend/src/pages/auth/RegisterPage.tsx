import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { register } from '../../api/auth'

export function RegisterPage() {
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
        setError(session.error || 'Не вдалося зареєструватись')
        return
      }
      navigate('/app', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка реєстрації')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-shell">
      <form className="card auth-card" onSubmit={onSubmit}>
        <p className="chip">Лише онлайн-запис</p>
        <h1>Створити кабінет</h1>
        <p className="muted">
          Для майстрів і салонів краси. Додайте послуги й приймайте записи онлайн.
        </p>
        {error ? <div className="error">{error}</div> : null}
        <div className="field">
          <label htmlFor="business">Назва бізнесу</label>
          <input
            id="business"
            required
            value={businessName}
            onChange={(e) => setBusinessName(e.target.value)}
            placeholder="Наприклад, Студія Анни"
          />
        </div>
        <div className="field">
          <label htmlFor="name">Ваше імʼя</label>
          <input
            id="name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            autoComplete="name"
          />
        </div>
        <div className="field">
          <label htmlFor="email">Email</label>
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
          <label htmlFor="password">Пароль (мін. 6)</label>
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
          {busy ? 'Створюємо…' : 'Почати з записів'}
        </button>
        <p className="muted" style={{ marginTop: '1rem' }}>
          Уже є акаунт? <Link to="/auth/login">Увійти</Link>
        </p>
      </form>
    </main>
  )
}
