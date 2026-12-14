/** Theme and language switches, shared by the cabinet sidebar and the auth pages. */

import { useState } from 'react'
import { useI18n } from '../i18n'
import { currentTheme, toggleTheme } from '../lib/theme'

type Props = { className?: string }

export function PrefsButtons({ className = 'side-prefs' }: Props) {
  const { t, lang, setLang } = useI18n()
  const [theme, setTheme] = useState(currentTheme)

  return (
    <div className={className}>
      <button
        type="button"
        className="btn ghost"
        data-theme-toggle
        aria-label={t('theme.toggle')}
        aria-pressed={theme === 'dark'}
        onClick={() => setTheme(toggleTheme())}
      >
        {theme === 'dark' ? `☀ ${t('theme.light')}` : `☾ ${t('theme.dark')}`}
      </button>
      <button
        type="button"
        className="btn ghost"
        lang={lang === 'uk' ? 'en' : 'uk'}
        aria-label={`${t('lang.label')}: ${t('lang.switch')}`}
        onClick={() => setLang(lang === 'uk' ? 'en' : 'uk')}
      >
        {lang === 'uk' ? 'EN' : 'UA'} · {t('lang.switch')}
      </button>
    </div>
  )
}
