/** Hosted payment page of the sandbox gateway, rebuilt in React for the static demo. */

import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/auth'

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
        if (!cancelled) setError(err instanceof Error ? err.message : 'Помилка')
      })
    return () => {
      cancelled = true
    }
  }, [orderId])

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
      setError(err instanceof Error ? err.message : 'Не вдалося провести оплату')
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
        {error ? <div className="error">{error}</div> : <p className="muted">Завантаження оплати…</p>}
      </main>
    )
  }

  const subtitle = order.kind === 'topup' ? '' : ` · ${order.period === 'annual' ? 'рік' : 'місяць'}`

  if (order.status !== 'pending') {
    const paid = order.status === 'confirmed'
    return (
      <main className="auth-shell">
        <div className="card auth-card" data-pay-result={order.status}>
          <p className="chip">{paid ? 'Оплачено' : 'Відхилено'}</p>
          <h1>{paid ? 'Оплата пройшла' : 'Платіж не пройшов'}</h1>
          <p className="muted">
            {order.title}
            {subtitle} · {order.amount_uah} грн
            {order.card_last4 ? ` · картка •••• ${order.card_last4}` : ''}
          </p>
          {!paid && order.reject_reason ? <div className="error">{order.reject_reason}</div> : null}
          <Link className="btn" to="/app/billing">
            Повернутися до підписки
          </Link>
        </div>
      </main>
    )
  }

  return (
    <main className="auth-shell">
      <div className="pay-grid">
        <form className="card auth-card" onSubmit={onPay} autoComplete="off" noValidate>
          <p className="chip">Безпечна оплата · тестовий режим</p>
          <h1>{order.title}</h1>
          <p className="muted">
            Замовлення <code>{order.order_id}</code>
            {subtitle}
          </p>
          <p>
            До сплати: <strong>{order.amount_uah} грн</strong>
          </p>
          {error ? (
            <div className="error" role="alert">
              {error}
            </div>
          ) : null}
          <div className="field">
            <label htmlFor="card_number">Номер картки</label>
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
              <label htmlFor="card_expiry">Термін дії</label>
              <input
                id="card_expiry"
                inputMode="numeric"
                placeholder="ММ/РР"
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
              {busy ? 'Обробляємо…' : `Сплатити ${order.amount_uah} грн`}
            </button>
            <Link className="btn secondary" to="/app/billing">
              Скасувати
            </Link>
          </div>
          <p className="muted small">
            Дані картки не зберігаються: у системі лишаються тільки останні 4 цифри.
          </p>
        </form>

        <div className="card auth-card">
          <h2>Тестові картки</h2>
          <p className="muted">
            Це демо-шлюз без реальних списань. Будь-який майбутній термін дії й будь-який CVV.
            Натисніть номер, щоб підставити його.
          </p>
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
