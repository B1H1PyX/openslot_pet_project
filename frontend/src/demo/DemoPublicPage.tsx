/** Client-facing booking page (/b/:slug), a compact React take on the Jinja page for the demo. */

import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/auth'
import { useI18n } from '../i18n'

type Service = { id: number; name: string; description: string; price: number; duration_minutes: number }
type PageData = { ok: boolean; business_name: string; services: Service[] }

const DAYS_AHEAD = 7
const LAST_BOOKING_HOUR = 18

function isoDate(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function nextDays(): Date[] {
  return Array.from({ length: DAYS_AHEAD }, (_, i) => {
    const d = new Date()
    d.setDate(d.getDate() + i)
    return d
  })
}

// Late in the evening today has no free windows left, so start from tomorrow.
function firstDay(): string {
  const d = new Date()
  if (d.getHours() >= LAST_BOOKING_HOUR) d.setDate(d.getDate() + 1)
  return isoDate(d)
}

function timeLabel(iso: string, locale: string) {
  return new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })
}

export default function DemoPublicPage() {
  const { t, locale } = useI18n()
  const { slug = '' } = useParams()
  const [page, setPage] = useState<PageData | null>(null)
  const [error, setError] = useState('')
  const [serviceId, setServiceId] = useState<number | null>(null)
  const [day, setDay] = useState(firstDay)
  const [refresh, setRefresh] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; slots: string[] } | null>(null)
  const [slot, setSlot] = useState('')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('+380')
  const [busy, setBusy] = useState(false)
  const [booked, setBooked] = useState<{ starts_at: string; service_name: string } | null>(null)

  useEffect(() => {
    api<PageData>(`/api/demo/public/${encodeURIComponent(slug)}`)
      .then((data) => {
        setPage(data)
        setServiceId(data.services[0]?.id ?? null)
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t('common.error')))
  }, [slug, t])

  // Slots belong to one (service, day) pair; a stale answer reads as "still loading".
  const slotsKey = `${serviceId}|${day}|${refresh}`
  const slots = loaded?.key === slotsKey ? loaded.slots : null

  useEffect(() => {
    if (serviceId == null) return
    let cancelled = false
    const key = `${serviceId}|${day}|${refresh}`
    const q = new URLSearchParams({ service: String(serviceId), date: day })
    api<{ slots: string[] }>(`/api/demo/public/${encodeURIComponent(slug)}/slots?${q}`)
      .then((data) => {
        if (!cancelled) setLoaded({ key, slots: data.slots })
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : t('common.error'))
      })
    return () => {
      cancelled = true
    }
  }, [slug, serviceId, day, refresh, t])

  async function onBook(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await api<{ starts_at: string; service_name: string }>(
        `/api/demo/public/${encodeURIComponent(slug)}/book`,
        {
          method: 'POST',
          body: JSON.stringify({
            service_id: serviceId,
            starts_at: slot,
            customer_name: name,
            customer_phone: phone,
          }),
        },
      )
      setBooked(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('public.failed'))
    } finally {
      setBusy(false)
    }
  }

  if (!page) {
    return (
      <main className="auth-shell">
        {error ? <div className="error">{error}</div> : <p className="muted">{t('common.loading')}</p>}
      </main>
    )
  }

  if (booked) {
    return (
      <main className="auth-shell">
        <div className="card auth-card" data-booked>
          <p className="chip">{t('public.confirmed')}</p>
          <h1>{t('public.thanks', { name })}</h1>
          <p className="muted">
            {booked.service_name} ·{' '}
            {new Date(booked.starts_at).toLocaleString(locale, {
              weekday: 'long',
              day: 'numeric',
              month: 'long',
              hour: '2-digit',
              minute: '2-digit',
            })}
          </p>
          <p className="muted small">{t('public.visibleInCabinet')}</p>
          <div className="btn-row">
            <Link className="btn" to="/app/appointments">
              {t('public.openCabinet')}
            </Link>
            <button type="button" className="btn secondary" onClick={() => {
                setBooked(null)
                setSlot('')
                setRefresh((n) => n + 1)
              }}>
              {t('public.again')}
            </button>
          </div>
        </div>
      </main>
    )
  }

  return (
    <main className="auth-shell">
      <form className="card auth-card public-card" onSubmit={onBook}>
        <p className="chip">{t('public.chip')}</p>
        <h1>{page.business_name}</h1>
        {error ? (
          <div className="error" role="alert">
            {error}
          </div>
        ) : null}
        {page.services.length === 0 ? (
          <p className="muted">{t('public.noServices')}</p>
        ) : (
          <>
            <div className="field">
              <label htmlFor="pub-service">{t('public.service')}</label>
              <select
                id="pub-service"
                value={serviceId ?? ''}
                onChange={(e) => {
                  setServiceId(Number(e.target.value))
                  setSlot('')
                }}
              >
                {page.services.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} — {s.price} ₴ · {s.duration_minutes} {t('common.minutes')}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="pub-day">{t('public.day')}</label>
              <select id="pub-day" value={day} onChange={(e) => {
                  setDay(e.target.value)
                  setSlot('')
                }}>
                {nextDays().map((d) => (
                  <option key={isoDate(d)} value={isoDate(d)}>
                    {d.toLocaleDateString(locale, { weekday: 'short', day: 'numeric', month: 'long' })}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <span className="field-label">{t('public.freeTime')}</span>
              {slots == null ? <p className="muted small">{t('public.searching')}</p> : null}
              {slots && slots.length === 0 ? (
                <p className="muted small">{t('public.noSlots')}</p>
              ) : null}
              <div className="slot-grid">
                {slots?.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={s === slot ? 'btn' : 'btn secondary'}
                    aria-pressed={s === slot}
                    onClick={() => setSlot(s)}
                  >
                    {timeLabel(s, locale)}
                  </button>
                ))}
              </div>
            </div>
            <div className="field">
              <label htmlFor="pub-name">{t('public.name')}</label>
              <input id="pub-name" value={name} onChange={(e) => setName(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="pub-phone">{t('public.phone')}</label>
              <input
                id="pub-phone"
                inputMode="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
            </div>
            <button className="btn" type="submit" disabled={busy || !slot}>
              {busy
                ? t('public.booking')
                : slot
                  ? t('public.book', { time: timeLabel(slot, locale) })
                  : t('public.pickTime')}
            </button>
          </>
        )}
      </form>
    </main>
  )
}
