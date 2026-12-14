import { useState } from 'react'
import { useI18n } from '../../i18n'
import { currentTheme, toggleTheme } from '../../lib/theme'

export function AppSettings() {
  const { t, lang, setLang } = useI18n()
  const [theme, setTheme] = useState(currentTheme)

  return (
    <div className="stack">
      <header>
        <h1>{t('nav.settings')}</h1>
        <p className="muted">{t('settings.lead')}</p>
      </header>
      <div className="card" data-app-settings-theme>
        <h2>{t('settings.theme')}</h2>
        <p className="muted">{t('settings.themeLead')}</p>
        <button
          type="button"
          className="btn secondary"
          data-theme-toggle
          aria-label={t('theme.toggle')}
          aria-pressed={theme === 'dark'}
          onClick={() => setTheme(toggleTheme())}
        >
          {theme === 'dark' ? `☀ ${t('theme.light')}` : `☾ ${t('theme.dark')}`}
        </button>
      </div>
      <div className="card">
        <h2>{t('settings.language')}</h2>
        <p className="muted">{t('settings.languageLead')}</p>
        <div className="btn-row" role="group" aria-label={t('lang.label')}>
          <button
            type="button"
            className={lang === 'uk' ? 'btn' : 'btn secondary'}
            aria-pressed={lang === 'uk'}
            onClick={() => setLang('uk')}
          >
            Українська
          </button>
          <button
            type="button"
            className={lang === 'en' ? 'btn' : 'btn secondary'}
            aria-pressed={lang === 'en'}
            onClick={() => setLang('en')}
          >
            English
          </button>
        </div>
      </div>
    </div>
  )
}
