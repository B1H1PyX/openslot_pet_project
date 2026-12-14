import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import type { AuthSession } from '../../api/auth'
import { fetchHome } from '../../api/cabinet'
import type { HomeSummary } from '../../api/cabinet'
import { useI18n } from '../../i18n'

export function AppHome() {
  const { session } = useOutletContext<{ session: AuthSession }>()
  const { t, lang } = useI18n()
  const [home, setHome] = useState<HomeSummary | null>(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const name = session.user?.full_name || session.user?.email || t('home.defaultName')

  // Refetch on language change: the demo API localises its activation steps.
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const data = await fetchHome()
        if (!cancelled) setHome(data)
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t('home.loadError'))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [t, lang])

  const step = home?.next_step

  async function copyPublicUrl() {
    if (!home) return
    await navigator.clipboard.writeText(home.public_url)
    setCopied(true)
  }

  return (
    <div className="stack">
      <header>
        <h1>{t('home.title')}</h1>
        <p className="muted">{t('home.welcome', { name })}</p>
      </header>

      {error ? <div className="error">{error}</div> : null}

      {!home && !error ? <p className="muted">{t('home.loading')}</p> : null}

      {home && step ? (
        <div className="card" data-activation-next>
          <p className="chip">{t('home.nextStep', { percent: home.setup_percent })}</p>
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
          <h2>{t('home.ready')}</h2>
          <p className="muted">{t('home.readyLead')}</p>
          <div className="btn-row">
            <a className="btn" href={home.public_url} target="_blank" rel="noreferrer">
              {t('home.openPage')}
            </a>
            <button className="btn secondary" type="button" onClick={copyPublicUrl}>
              {copied ? t('home.copied') : t('home.copy')}
            </button>
          </div>
        </div>
      ) : null}

      {home ? (
        <div className="card card-soft" data-home-stats>
          <p className="muted small">
            {t('home.today')} <strong>{home.today_appointments_count}</strong>
            {' · '}
            {t('home.servicesCount')} <strong>{home.services_count}</strong>
          </p>
          <p className="muted small">
            {t('home.publicLink')}{' '}
            <a href={home.public_url} target="_blank" rel="noreferrer">
              {home.public_path}
            </a>
          </p>
        </div>
      ) : null}
    </div>
  )
}
