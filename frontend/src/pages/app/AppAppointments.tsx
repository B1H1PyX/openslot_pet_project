import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchAppointments } from '../../api/cabinet'
import type { AppointmentItem } from '../../api/cabinet'
import { useI18n } from '../../i18n'
import type { MessageKey } from '../../i18n/messages'

function formatWhen(iso: string | null, locale: string) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(locale, {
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

type Props = { title?: MessageKey }

export function AppAppointments({ title = 'nav.appointments' }: Props) {
  const { t, tm, locale } = useI18n()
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
        if (!cancelled) setError(err instanceof Error ? err.message : t('common.error'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [t])

  return (
    <div className="stack">
      <header>
        <h1>{t(title)}</h1>
        <p className="muted">{t('appointments.lead')}</p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      <div className="card">
        {loading ? <p className="muted">{t('common.loading')}</p> : null}
        {!loading && items.length === 0 ? (
          <div className="empty-state" data-empty="appointments">
            <p className="muted">{t('appointments.empty')}</p>
            <div className="btn-row">
              <Link className="btn" to="/app/services">
                {t('common.toServices')}
              </Link>
              {publicUrl ? (
                <a className="btn secondary" href={publicUrl} target="_blank" rel="noreferrer">
                  {t('common.bookingPage')}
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
                <p className="muted small">{formatWhen(a.starts_at, locale)}</p>
                <p className="muted small">
                  {a.customer_name || t('common.client')}
                  {a.customer_phone ? ` · ${a.customer_phone}` : ''}
                </p>
              </div>
              <span className="chip">{tm(`status.${a.status}`) ?? a.status_label}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
