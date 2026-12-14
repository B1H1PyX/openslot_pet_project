import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { fetchBot, saveBot } from '../../api/cabinet'
import type { BotSettings } from '../../api/cabinet'
import { useI18n } from '../../i18n'

export function AppBot() {
  const { t } = useI18n()
  const [data, setData] = useState<BotSettings | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const [token, setToken] = useState('')
  const [username, setUsername] = useState('')
  const [ownerId, setOwnerId] = useState('')
  const [requireGate, setRequireGate] = useState(false)
  const [channelId, setChannelId] = useState('')
  const [channelLink, setChannelLink] = useState('')

  async function reload() {
    const bot = await fetchBot()
    setData(bot)
    setUsername(bot.username || '')
    setOwnerId(bot.owner_telegram_id || '')
    setRequireGate(Boolean(bot.require_channel_sub))
    setChannelId(bot.required_channel_id || '')
    setChannelLink(bot.required_channel_link || '')
    setToken('')
  }

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        await reload()
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t('common.error'))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [t])

  async function onSave(e: FormEvent) {
    e.preventDefault()
    setError('')
    setMessage('')
    setSaving(true)
    try {
      const saved = await saveBot({
        token,
        username,
        owner_telegram_id: ownerId,
        require_channel_sub: requireGate,
        required_channel_id: channelId,
        required_channel_link: channelLink,
      })
      setData(saved)
      setUsername(saved.username || '')
      setOwnerId(saved.owner_telegram_id || '')
      setRequireGate(Boolean(saved.require_channel_sub))
      setChannelId(saved.required_channel_id || '')
      setChannelLink(saved.required_channel_link || '')
      setToken('')
      setMessage(saved.message || t('bot.saved'))
    } catch (err) {
      setError(err instanceof Error ? err.message : t('bot.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="stack">
      <header>
        <h1>{t('nav.bot')}</h1>
        <p className="muted">{t('bot.lead')}</p>
      </header>

      {error ? <div className="error">{error}</div> : null}
      {message ? (
        <div className="card" style={{ borderColor: 'var(--accent, #0f6b5c)' }}>
          <p>{message}</p>
        </div>
      ) : null}

      {!data && !error ? <p className="muted">{t('common.loading')}</p> : null}

      {data ? (
        <>
          <div className="card">
            <p className="chip">{data.has_bot_token ? t('bot.connected') : t('bot.notConnected')}</p>
            {data.token_masked ? (
              <p className="muted" style={{ marginTop: '0.5rem' }}>
                {t('bot.tokenStored')} <strong>{data.token_masked}</strong>
              </p>
            ) : (
              <p className="muted" style={{ marginTop: '0.5rem' }}>
                {t('bot.noToken')}
              </p>
            )}
            {!data.can_connect_bot ? (
              <p className="muted" style={{ marginTop: '0.75rem' }}>
                {t('bot.needChannel')} <Link to="/app/billing">{t('bot.needChannelLink')}</Link>.
              </p>
            ) : null}
          </div>

          <form className="card" onSubmit={onSave}>
            <h2>{t('bot.settings')}</h2>
            <div className="field">
              <label htmlFor="bot-token">{t('bot.token')}</label>
              <input
                id="bot-token"
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder={data.has_bot_token ? t('bot.tokenKeep') : '123456:ABC…'}
              />
            </div>
            <div className="field">
              <label htmlFor="bot-user">{t('bot.username')}</label>
              <input
                id="bot-user"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="my_booking_bot"
              />
            </div>
            <div className="field">
              {data.owner_link ? (
                <p className="muted" style={{ margin: '0 0 0.5rem' }}>
                  <a href={data.owner_link} target="_blank" rel="noreferrer">
                    {t('bot.ownerLink')}
                  </a>{' '}
                  {t('bot.ownerLinkHint')}
                </p>
              ) : null}
              <label htmlFor="owner-tg">{t('bot.ownerId')}</label>
              <input
                id="owner-tg"
                value={ownerId}
                onChange={(e) => setOwnerId(e.target.value)}
                placeholder={t('bot.ownerIdPlaceholder')}
                inputMode="numeric"
              />
            </div>

            {data.can_channel_gate ? (
              <div className="field">
                <label>
                  <input
                    type="checkbox"
                    checked={requireGate}
                    onChange={(e) => setRequireGate(e.target.checked)}
                  />{' '}
                  {t('bot.gate')}
                </label>
              </div>
            ) : null}

            {data.can_channel_gate && requireGate ? (
              <>
                <div className="field">
                  <label htmlFor="ch-id">{t('bot.channel')}</label>
                  <input
                    id="ch-id"
                    value={channelId}
                    onChange={(e) => setChannelId(e.target.value)}
                    required={requireGate}
                  />
                </div>
                <div className="field">
                  <label htmlFor="ch-link">{t('bot.channelLink')}</label>
                  <input
                    id="ch-link"
                    value={channelLink}
                    onChange={(e) => setChannelLink(e.target.value)}
                    placeholder="https://t.me/…"
                  />
                </div>
              </>
            ) : null}

            <button className="btn" type="submit" disabled={saving}>
              {saving ? t('bot.saving') : t('bot.save')}
            </button>
          </form>
        </>
      ) : null}
    </div>
  )
}
