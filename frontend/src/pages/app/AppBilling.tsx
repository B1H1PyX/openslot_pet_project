import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { fetchBilling, startCheckout } from '../../api/cabinet'
import type { BillingSummary, CheckoutRequest } from '../../api/cabinet'
import { useI18n } from '../../i18n'

export function AppBilling() {
  const { t, tm, locale } = useI18n()
  const formatMoney = (v: number | null | undefined) =>
    v == null ? t('common.byAgreement') : `${Number(v).toLocaleString(locale)} ₴`
  const formatDate = (iso: string) => new Date(iso).toLocaleDateString(locale)
  const [data, setData] = useState<BillingSummary | null>(null)
  const [error, setError] = useState('')
  const [plan, setPlan] = useState('')
  const [period, setPeriod] = useState<'monthly' | 'annual'>('monthly')
  const [topup, setTopup] = useState('300')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const billing = await fetchBilling()
        if (cancelled) return
        setData(billing)
        const paid = billing.plans.filter((p) => (p.price_uah ?? 0) > 0)
        const current = paid.find((p) => p.code === billing.plan_code)
        setPlan((current ?? paid[0])?.code ?? '')
        setPeriod(billing.period === 'annual' ? 'annual' : 'monthly')
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t('common.error'))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [t])

  async function pay(payload: CheckoutRequest) {
    setBusy(true)
    setError('')
    try {
      const res = await startCheckout(payload)
      // Hosted payment page is a full page, like a real PSP redirect.
      window.location.assign(res.redirect)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('billing.startFailed'))
      setBusy(false)
    }
  }

  function onPayPlan(e: FormEvent) {
    e.preventDefault()
    if (plan) void pay({ kind: 'plan', plan_code: plan, period })
  }

  function onTopup(e: FormEvent) {
    e.preventDefault()
    const amount = Number.parseInt(topup, 10)
    if (Number.isFinite(amount) && amount > 0) void pay({ kind: 'topup', amount_uah: amount })
  }

  const paidPlans = data ? data.plans.filter((p) => (p.price_uah ?? 0) > 0) : []
  const selected = paidPlans.find((p) => p.code === plan)
  const selectedPrice =
    selected && (period === 'annual' ? selected.due_annual_uah : selected.due_month_uah)

  return (
    <div className="stack">
      <header>
        <h1>{t('billing.title')}</h1>
        <p className="muted">{t('billing.lead')}</p>
      </header>

      {error ? <div className="error" role="alert">{error}</div> : null}
      {!data && !error ? <p className="muted">{t('common.loading')}</p> : null}

      {data ? (
        <>
          <div className="card">
            <p className="chip">{tm(`subStatus.${data.status}`) ?? data.status_label}</p>
            <h2 style={{ marginTop: '0.5rem' }}>{data.plan_name}</h2>
            <p className="muted">
              {data.period === 'annual' ? t('billing.annual') : t('billing.monthly')}
              {data.channel_label ? ` · ${data.channel_label}` : ''}
            </p>
            {data.status === 'trialing' && data.trial_ends_at ? (
              <p className="muted">{t('billing.trialUntil', { date: formatDate(data.trial_ends_at) })}</p>
            ) : null}
            {data.current_period_end ? (
              <p className="muted">
                {t('billing.paidUntil', { date: formatDate(data.current_period_end) })}
              </p>
            ) : null}
            <p className="muted">{t('billing.wallet', { amount: formatMoney(data.wallet_balance_uah) })}</p>
          </div>

          {data.card_checkout && paidPlans.length > 0 ? (
            <div className="card">
              <h2>{t('billing.payByCard')}</h2>
              <form onSubmit={onPayPlan}>
                <div className="field-row">
                  <div className="field">
                    <label htmlFor="pay-plan">{t('billing.plan')}</label>
                    <select id="pay-plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
                      {paidPlans.map((p) => (
                        <option key={p.code} value={p.code}>
                          {p.name} — {formatMoney(p.price_uah)}
                          {t('common.perMonth')}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="pay-period">{t('billing.period')}</label>
                    <select
                      id="pay-period"
                      value={period}
                      onChange={(e) => setPeriod(e.target.value === 'annual' ? 'annual' : 'monthly')}
                    >
                      <option value="monthly">{t('billing.periodMonth')}</option>
                      <option value="annual">{t('billing.periodYear')}</option>
                    </select>
                  </div>
                </div>
                <button className="btn" type="submit" disabled={busy || !plan}>
                  {busy
                    ? t('billing.opening')
                    : `${t('billing.pay')}${selectedPrice ? ` ${formatMoney(selectedPrice)}` : ''}`}
                </button>
                <p className="muted" style={{ marginTop: '0.6rem' }}>
                  {t('billing.payNote')}
                </p>
              </form>

              <form onSubmit={onTopup} style={{ marginTop: '1.25rem' }}>
                <div className="field">
                  <label htmlFor="pay-topup">{t('billing.topupLabel')}</label>
                  <input
                    id="pay-topup"
                    type="number"
                    min={1}
                    max={50000}
                    value={topup}
                    onChange={(e) => setTopup(e.target.value)}
                  />
                </div>
                <button className="btn secondary" type="submit" disabled={busy}>
                  {t('billing.topup')}
                </button>
              </form>
            </div>
          ) : data.payment_instructions ? (
            <div className="card">
              <h2>{t('billing.howToPay')}</h2>
              <p style={{ whiteSpace: 'pre-wrap' }}>{data.payment_instructions}</p>
            </div>
          ) : null}

          <div className="card">
            <h2>{t('billing.plans')}</h2>
            <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: '0.75rem' }}>
              {data.plans.map((p) => (
                <li
                  key={p.code}
                  style={{ padding: '0.75rem 0', borderBottom: '1px solid var(--line, #ddd5c8)' }}
                >
                  <strong>{p.name}</strong>
                  <span className="muted">
                    {' '}
                    · {formatMoney(p.price_uah)}
                    {t('common.perMonth')}
                  </span>
                  {p.tagline ? (
                    <p className="muted" style={{ margin: '0.25rem 0 0' }}>
                      {tm(`plan.${p.code}`) ?? p.tagline}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>

          {data.recent_payments.length > 0 ? (
            <div className="card">
              <h2>{t('billing.recent')}</h2>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {data.recent_payments.map((p) => (
                  <li key={p.id} className="muted" style={{ padding: '0.4rem 0' }}>
                    {formatMoney(p.amount_uah)} · {tm(`payment.${p.status}`) ?? p.status}
                    {p.kind === 'topup' ? ` · ${t('billing.kindTopup')}` : ` · ${p.plan_code}`}
                    {p.card_last4 ? ` · ${t('billing.card', { last4: p.card_last4 })}` : ''}
                    {p.status === 'rejected' && p.reject_reason ? ` · ${p.reject_reason}` : ''}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
