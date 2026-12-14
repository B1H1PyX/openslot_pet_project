import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createService, fetchServices } from '../../api/cabinet'
import type { ServiceItem } from '../../api/cabinet'

function formatPrice(price: number) {
  return `${Number(price).toLocaleString('uk-UA')} ₴`
}

export function AppServices() {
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
        if (!cancelled) setError(err instanceof Error ? err.message : 'Помилка')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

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
      setError(err instanceof Error ? err.message : 'Не вдалося створити')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="stack">
      <header>
        <h1>Послуги</h1>
        <p className="muted">Назва, тривалість і ціна — основа онлайн-запису для майстрів.</p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      <div className="card">
        <h2>Нова послуга</h2>
        <form onSubmit={onCreate}>
          <div className="field">
            <label htmlFor="svc-name">Назва</label>
            <input
              id="svc-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={255}
              placeholder="Наприклад, манікюр з покриттям"
            />
          </div>
          <div className="field-row">
            <div className="field">
              <label htmlFor="svc-price">Ціна, ₴</label>
              <input
                id="svc-price"
                inputMode="decimal"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="svc-duration">Хвилин</label>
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
            <label htmlFor="svc-desc">Опис (необовʼязково)</label>
            <input
              id="svc-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={2000}
            />
          </div>
          <button className="btn" type="submit" disabled={saving}>
            {saving ? 'Збереження…' : 'Додати послугу'}
          </button>
          {maxServices != null ? (
            <p className="muted small">Ліміт тарифу: {services.length}/{maxServices}</p>
          ) : null}
        </form>
      </div>

      <div className="card">
        <h2>Список</h2>
        {loading ? <p className="muted">Завантаження…</p> : null}
        {!loading && services.length === 0 ? (
          <div className="empty-state" data-empty="services">
            <p className="muted">Поки немає послуг. Додайте першу — потім зробіть тестовий запис.</p>
            {publicUrl ? (
              <a className="btn secondary" href={publicUrl} target="_blank" rel="noreferrer">
                Сторінка запису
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
                  {formatPrice(s.price)} · {s.duration_minutes} хв
                  {!s.is_active ? ' · вимкнено' : ''}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
