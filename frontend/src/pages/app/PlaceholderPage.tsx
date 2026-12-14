import { Link } from 'react-router-dom'
import { useI18n } from '../../i18n'
import type { MessageKey } from '../../i18n/messages'

type Props = { title: MessageKey; hint?: MessageKey }

export function PlaceholderPage({ title, hint }: Props) {
  const { t } = useI18n()
  return (
    <div className="stack">
      <h1>{t(title)}</h1>
      <div className="card">
        <p className="muted">{t(hint ?? 'placeholder.default')}</p>
        <div className="btn-row">
          <Link className="btn" to="/app/appointments">
            {t('nav.appointments')}
          </Link>
          <Link className="btn secondary" to="/app/services">
            {t('common.toServices')}
          </Link>
        </div>
      </div>
    </div>
  )
}
