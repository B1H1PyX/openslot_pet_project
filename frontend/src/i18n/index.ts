/**
 * Tiny i18n store: Ukrainian or English, saved in localStorage.
 *
 * A module-level store with useSyncExternalStore instead of a context provider, so
 * non-React code (the demo mock API) can read the same language through translate().
 */

import { useCallback, useSyncExternalStore } from 'react'
import { en, uk } from './messages'
import type { MessageKey, Messages } from './messages'

export type Lang = 'uk' | 'en'

const KEY = 'openslot-lang'
const DICTS: Record<Lang, Messages> = { uk, en }
const listeners = new Set<() => void>()

function detect(): Lang {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'uk' || saved === 'en') return saved
  } catch {
    // Storage blocked (private mode): fall back to the browser language.
  }
  const langs = navigator.languages?.length ? navigator.languages : [navigator.language]
  return langs.some((l) => /^(uk|ru)\b/i.test(l)) ? 'uk' : 'en'
}

let current: Lang = detect()

export function getLang(): Lang {
  return current
}

export function setLang(lang: Lang) {
  current = lang
  try {
    localStorage.setItem(KEY, lang)
  } catch {
    // Not persisted; the choice still applies to this page view.
  }
  // Server-rendered pages (Jinja) read the same choice from this cookie.
  document.cookie = `openslot_lang=${lang}; path=/; max-age=31536000; samesite=lax`
  document.documentElement.lang = lang
  listeners.forEach((fn) => fn())
}

/** Locale for Intl date and number formatting. */
export function localeOf(lang: Lang): string {
  return lang === 'en' ? 'en-GB' : 'uk-UA'
}

export function translate(key: MessageKey, vars?: Record<string, string | number>, lang = current) {
  const text = DICTS[lang][key] ?? uk[key] ?? key
  if (!vars) return text
  return text.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  )
}

/** Translation of an optional key (e.g. built from a server code), or null when unknown. */
export function translateMaybe(key: string, lang = current): string | null {
  return key in uk ? translate(key as MessageKey, undefined, lang) : null
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useI18n() {
  const lang = useSyncExternalStore(subscribe, getLang, getLang)
  const t = useCallback(
    (key: MessageKey, vars?: Record<string, string | number>) => translate(key, vars, lang),
    [lang],
  )
  const tm = useCallback((key: string) => translateMaybe(key, lang), [lang])
  return { lang, setLang, t, tm, locale: localeOf(lang) }
}

document.documentElement.lang = current
