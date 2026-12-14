import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import type { AuthSession } from '../../api/auth'
import { fetchHome } from '../../api/cabinet'
import type { HomeSummary } from '../../api/cabinet'

export function AppHome() {
  const { session } = useOutletContext<{ session: AuthSession }>()
  const [home, setHome] = useState<HomeSummary | null>(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const name = session.user?.full_name || session.user?.email || 'майстре'

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const data = await fetchHome()
        if (!cancelled) setHome(data)
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Помилка завантаження')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const step = home?.next_step

  async function copyPublicUrl() {
    if (!home) return
    await navigator.clipboard.writeText(home.public_url)
    setCopied(true)
  }

  return (
    <div className="stack">
      <header>
        <h1>Кабінет записів</h1>
        <p className="muted">
          Вітаємо, {name}. Додайте послугу й відкрийте слоти — клієнти запишуться самі.
        </p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      {!home && !error ? <p className="muted">Завантаження огляду…</p> : null}

      {home && step ? (
        <div className="card" data-activation-next>
          <p className="chip">Наступний крок · {home.setup_percent}%</p>
          <h2>{step.title}</h2>
          <p className="muted">{step.hint}</p>
          {step.external ? (
            <a className="btn" href={step.href} target="_blank" rel="noreferrer">
              {step.cta}
            </a>
          ) : (
            <Link className="btn" to={step.href}>
              {step.cta}
            </Link>
          )}
        </div>
      ) : null}

      {home && !step ? (
        <div className="card">
          <h2>Готово до записів</h2>
          <p className="muted">Базовий шлях активації пройдено. Поділіться сторінкою запису з клієнтами.</p>
          <div className="btn-row">
            <a className="btn" href={home.public_url} target="_blank" rel="noreferrer">
              Відкрити сторінку запису
            </a>
            <button className="btn secondary" type="button" onClick={copyPublicUrl}>
              {copied ? 'Посилання скопійовано' : 'Копіювати посилання'}
            </button>
          </div>
        </div>
      ) : null}

      {home ? (
        <div className="card card-soft" data-home-stats>
          <p className="muted small">
            Сьогодні записів: <strong>{home.today_appointments_count}</strong>
            {' · '}
            Послуг: <strong>{home.services_count}</strong>
          </p>
          <p className="muted small">
            Публічне посилання:{' '}
            <a href={home.public_url} target="_blank" rel="noreferrer">
              {home.public_path}
            </a>
          </p>
        </div>
      ) : null}
    </div>
  )
}
