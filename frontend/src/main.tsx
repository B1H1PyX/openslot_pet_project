import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './styles/tokens.css'
import './styles/app.css'
import { applyTheme, getStoredTheme } from './lib/theme'

applyTheme(getStoredTheme())

if (import.meta.env.VITE_DEMO === '1') {
  // site/404.html turns /demo/app/billing into /demo/?p=app/billing (Pages has no SPA fallback).
  const redirected = new URLSearchParams(window.location.search).get('p')
  if (redirected != null) {
    window.history.replaceState(null, '', import.meta.env.BASE_URL + redirected.replace(/^\//, ''))
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
