import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createService, fetchServices } from '../../api/cabinet'
import type { ServiceItem } from '../../api/cabinet'
import { useI18n } from '../../i18n'

function formatPrice(price: number, locale: string) {
  return `${Number(price).toLocaleString(locale)} ₴`
}

export function AppServices() {
  const { t, locale } = useI18n()
  const [services, setServices] = useState<ServiceItem[]>([])
  const [maxServices, setMaxServices] = useState<number | null>(null)
  const [publicUrl, setPublicUrl] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [name, setName] = useState('')
  const [price, setPrice] = useState('350')
  const [duration, setDuration] = useState('60')
  const [description, setDescription] = useState('')

  async function reload() {
    const data = await fetchServices()
    setServices(data.services)
    setMaxServices(data.max_services)
    setPublicUrl(data.public_url)
  }

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        await reload()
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

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setError('')
    setSaving(true)
    try {
      await createService({
        name,
        price,
        duration_minutes: Number(duration) || 60,
        description,
      })
      setName('')
      setDescription('')
      await reload()
    } catch (err) {
      setError(err instanceof Error ? err.message : t('services.createFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="stack">
      <header>
        <h1>{t('nav.services')}</h1>
        <p className="muted">{t('services.lead')}</p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      <div className="card">
        <h2>{t('services.new')}</h2>
        <form onSubmit={onCreate}>
          <div className="field">
            <label htmlFor="svc-name">{t('services.name')}</label>
            <input
              id="svc-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={255}
              placeholder={t('services.namePlaceholder')}
            />
          </div>
          <div className="field-row">
            <div className="field">
              <label htmlFor="svc-price">{t('services.price')}</label>
              <input
                id="svc-price"
                inputMode="decimal"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="svc-duration">{t('services.minutes')}</label>
              <input
                id="svc-duration"
                type="number"
                min={5}
                max={1440}
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
                required
              />
            </div>
          </div>
          <div className="field">
            <label htmlFor="svc-desc">{t('services.description')}</label>
            <input
              id="svc-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={2000}
            />
          </div>
          <button className="btn" type="submit" disabled={saving}>
            {saving ? t('services.saving') : t('services.add')}
          </button>
          {maxServices != null ? (
            <p className="muted small">
              {t('services.limit', { used: services.length, max: maxServices })}
            </p>
          ) : null}
        </form>
      </div>

      <div className="card">
        <h2>{t('services.list')}</h2>
        {loading ? <p className="muted">{t('common.loading')}</p> : null}
        {!loading && services.length === 0 ? (
          <div className="empty-state" data-empty="services">
            <p className="muted">{t('services.empty')}</p>
            {publicUrl ? (
              <a className="btn secondary" href={publicUrl} target="_blank" rel="noreferrer">
                {t('common.bookingPage')}
              </a>
            ) : null}
          </div>
        ) : null}
        <ul className="list">
          {services.map((s) => (
            <li key={s.id} className="list-item">
              <div>
                <strong>{s.name}</strong>
                <p className="muted small">
                  {formatPrice(s.price, locale)} · {s.duration_minutes} {t('common.minutes')}
                  {!s.is_active ? ` · ${t('services.disabled')}` : ''}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
