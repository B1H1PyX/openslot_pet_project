import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchAppointments } from '../../api/cabinet'
import type { AppointmentItem } from '../../api/cabinet'

function formatWhen(iso: string | null) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    return d.toLocaleString('uk-UA', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}

type Props = { title?: string }

export function AppAppointments({ title = 'Записи' }: Props) {
  const [items, setItems] = useState<AppointmentItem[]>([])
  const [publicUrl, setPublicUrl] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const data = await fetchAppointments()
        if (cancelled) return
        setItems(data.appointments)
        setPublicUrl(data.public_url)
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Помилка')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="stack">
      <header>
        <h1>{title}</h1>
        <p className="muted">Найближчі записи клієнтів. Публічна сторінка запису для клієнтів.</p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      <div className="card">
        {loading ? <p className="muted">Завантаження…</p> : null}
        {!loading && items.length === 0 ? (
          <div className="empty-state" data-empty="appointments">
            <p className="muted">Поки немає записів. Додайте послугу й зробіть тестовий запис самі.</p>
            <div className="btn-row">
              <Link className="btn" to="/app/services">
                До послуг
              </Link>
              {publicUrl ? (
                <a className="btn secondary" href={publicUrl} target="_blank" rel="noreferrer">
                  Сторінка запису
                </a>
              ) : null}
            </div>
          </div>
        ) : null}
        <ul className="list">
          {items.map((a) => (
            <li key={a.id} className="list-item">
              <div>
                <strong>{a.service_name}</strong>
                <p className="muted small">{formatWhen(a.starts_at)}</p>
                <p className="muted small">
                  {a.customer_name || 'Клієнт'}
                  {a.customer_phone ? ` · ${a.customer_phone}` : ''}
                </p>
              </div>
              <span className="chip">{a.status_label}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
