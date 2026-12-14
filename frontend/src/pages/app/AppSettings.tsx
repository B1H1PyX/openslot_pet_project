import { useState } from 'react'
import { getStoredTheme, toggleTheme } from '../../lib/theme'

export function AppSettings() {
  const [theme, setTheme] = useState(getStoredTheme())

  return (
    <div className="stack">
      <header>
        <h1>Налаштування</h1>
        <p className="muted">Профіль кабінету записів. Тема сайту лише тут — не в бічній панелі.</p>
      </header>
      <div className="card" data-app-settings-theme>
        <h2>Тема сайту</h2>
        <p className="muted">Світла чи темна — ті самі токени OpenSlot.</p>
        <button
          type="button"
          className="btn ghost"
          data-theme-toggle
          aria-label="Перемкнути тему сайту"
          onClick={() => setTheme(toggleTheme())}
        >
          Тема: {theme === 'dark' ? 'темна' : 'світла'}
        </button>
      </div>
    </div>
  )
}
