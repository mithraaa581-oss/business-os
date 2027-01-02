import { useSyncExternalStore } from 'react'

export type Language = 'en' | 'ta' | 'hi'

/** Each in its own script, so people can find theirs. */
export const LANGUAGES: Record<Language, string> = { en: 'English', ta: 'தமிழ்', hi: 'हिन्दी' }

const STORE = 'business-os-language'
const listeners = new Set<() => void>()

function remembered(): Language {
  const found = localStorage.getItem(STORE)
  return found === 'ta' || found === 'hi' ? found : 'en'
}

let current = remembered()

export const language = () => current

/** For numbers and dates. English follows the browser, as before. */
export const locale = () => (current === 'en' ? undefined : `${current}-IN`)

export function remember(next: Language) {
  current = next
  localStorage.setItem(STORE, next)
  document.documentElement.lang = next
  listeners.forEach((tell) => tell())
}

export function useLanguage() {
  return useSyncExternalStore((tell) => {
    listeners.add(tell)
    return () => listeners.delete(tell)
  }, language)
}

/** The language something is written in, going by its script. */
export function languageOf(text: string): Language {
  return /[\u0b80-\u0bff]{2}/.test(text) ? 'ta' : /[\u0900-\u097f]{2}/.test(text) ? 'hi' : 'en'
}
