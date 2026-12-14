/** Theme preference only — never store session/secrets here. Same key as the Jinja pages. */
const KEY = 'openslot-theme'

export type Theme = 'light' | 'dark'

/** Saved choice, else the system preference (matches backend/app/templates/base.html). */
export function getStoredTheme(): Theme {
  try {
    const v = localStorage.getItem(KEY)
    if (v === 'dark' || v === 'light') return v
  } catch {
    // Storage blocked: follow the system.
  }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function currentTheme(): Theme {
  return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light'
}

export function applyTheme(theme: Theme, persist = false) {
  document.documentElement.setAttribute('data-theme', theme)
  const meta = document.querySelector('meta[name="theme-color"]')
  meta?.setAttribute('content', theme === 'dark' ? '#1a1714' : '#0f6b5c')
  if (persist) {
    try {
      localStorage.setItem(KEY, theme)
    } catch {
      // Not persisted; still applied for this page view.
    }
  }
}

export function toggleTheme(): Theme {
  const next: Theme = currentTheme() === 'dark' ? 'light' : 'dark'
  applyTheme(next, true)
  return next
}
