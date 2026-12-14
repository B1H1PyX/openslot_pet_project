/** Hosted payment page of the sandbox gateway, rebuilt in React for the static demo. */

import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/auth'
import { useI18n } from '../i18n'

type Order = {
  order_id: string
  kind: 'subscription' | 'topup'
  title: string
  period: 'monthly' | 'annual'
  amount_uah: number
  status: 'pending' | 'confirmed' | 'rejected'
  card_last4: string
  reject_reason: string
  business_name: string
  test_cards: Array<[string, string]>
}

type OrderResponse = { ok: boolean; order: Order; error?: string }

export default function DemoPayPage() {
  const { t, lang } = useI18n()
  const { orderId = '' } = useParams()
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [number, setNumber] = useState('')
  const [expiry, setExpiry] = useState('')
  const [cvv, setCvv] = useState('')

  useEffect(() => {
    let cancelled = false
    api<OrderResponse>(`/api/demo/pay/${encodeURIComponent(orderId)}`)
      .then((res) => {
        if (!cancelled) setOrder(res.order)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : t('common.error'))
      })
    return () => {
      cancelled = true
    }
  }, [orderId, lang, t])

  async function onPay(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await api<OrderResponse>(`/api/demo/pay/${encodeURIComponent(orderId)}`, {
        method: 'POST',
        body: JSON.stringify({ card_number: number, card_expiry: expiry, card_cvv: cvv }),
      })
      setOrder(res.order)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('pay.failed'))
    } finally {
      setBusy(false)
    }
  }

  function fillCard(value: string) {
    const next = new Date()
    next.setFullYear(next.getFullYear() + 2)
    setNumber(value)
    setExpiry(`${String(next.getMonth() + 1).padStart(2, '0')}/${String(next.getFullYear()).slice(2)}`)
    setCvv('123')
  }

  if (!order) {
    return (
      <main className="auth-shell">
        {error ? <div className="error">{error}</div> : <p className="muted">{t('pay.loading')}</p>}
      </main>
    )
  }

  const subtitle =
    order.kind === 'topup' ? '' : ` · ${order.period === 'annual' ? t('pay.year') : t('pay.month')}`

  if (order.status !== 'pending') {
    const paid = order.status === 'confirmed'
    return (
      <main className="auth-shell">
        <div className="card auth-card" data-pay-result={order.status}>
          <p className="chip">{paid ? t('pay.paidChip') : t('pay.rejectedChip')}</p>
          <h1>{paid ? t('pay.paidTitle') : t('pay.rejectedTitle')}</h1>
          <p className="muted">
            {order.title}
            {subtitle} · {order.amount_uah} {t('pay.currency')}
            {order.card_last4 ? ` · ${t('billing.card', { last4: order.card_last4 })}` : ''}
          </p>
          {!paid && order.reject_reason ? <div className="error">{order.reject_reason}</div> : null}
          <Link className="btn" to="/app/billing">
            {t('pay.back')}
          </Link>
        </div>
      </main>
    )
  }

  return (
    <main className="auth-shell">
      <div className="pay-grid">
        <form className="card auth-card" onSubmit={onPay} autoComplete="off" noValidate>
          <p className="chip">{t('pay.chip')}</p>
          <h1>{order.title}</h1>
          <p className="muted">
            {t('pay.order')} <code>{order.order_id}</code>
            {subtitle}
          </p>
          <p>
            {t('pay.due')}{' '}
            <strong>
              {order.amount_uah} {t('pay.currency')}
            </strong>
          </p>
          {error ? (
            <div className="error" role="alert">
              {error}
            </div>
          ) : null}
          <div className="field">
            <label htmlFor="card_number">{t('pay.cardNumber')}</label>
            <input
              id="card_number"
              inputMode="numeric"
              placeholder="4242 4242 4242 4242"
              maxLength={23}
              value={number}
              onChange={(e) => setNumber(e.target.value)}
              required
            />
          </div>
          <div className="field-row">
            <div className="field">
              <label htmlFor="card_expiry">{t('pay.expiry')}</label>
              <input
                id="card_expiry"
                inputMode="numeric"
                placeholder={t('pay.expiryPlaceholder')}
                maxLength={7}
                value={expiry}
                onChange={(e) => setExpiry(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="card_cvv">CVV</label>
              <input
                id="card_cvv"
                type="password"
                inputMode="numeric"
                placeholder="•••"
                maxLength={4}
                value={cvv}
                onChange={(e) => setCvv(e.target.value)}
                required
              />
            </div>
          </div>
          <div className="btn-row">
            <button className="btn" type="submit" disabled={busy}>
              {busy ? t('pay.busy') : t('pay.submit', { amount: order.amount_uah })}
            </button>
            <Link className="btn secondary" to="/app/billing">
              {t('pay.cancel')}
            </Link>
          </div>
          <p className="muted small">{t('pay.storageNote')}</p>
        </form>

        <div className="card auth-card">
          <h2>{t('pay.testCards')}</h2>
          <p className="muted">{t('pay.testCardsLead')}</p>
          <ul className="list">
            {order.test_cards.map(([card, outcome]) => (
              <li key={card} className="list-item">
                <button type="button" className="btn ghost" onClick={() => fillCard(card)}>
                  <code>{card}</code>
                </button>
                <span className="muted small">{outcome}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </main>
  )
}
