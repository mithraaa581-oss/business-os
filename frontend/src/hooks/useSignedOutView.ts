import { useSyncExternalStore } from 'react'

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

/** Kept in the address, so the browser's Back button works before signing in. */
export function useSignedOutView(): 'welcome' | 'how' | 'sign-in' | 'register' | 'terms' {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash)
  if (hash === '#register') return 'register'
  if (hash === '#terms') return 'terms'
  if (hash === '#how-it-works') return 'how'
  if (hash === '#sign-in') return 'sign-in'
  // Someone who followed a link to a page inside, or whose session ended there, wants to sign in.
  return hash === '#welcome' || ['/', '/welcome'].includes(window.location.pathname) ? 'welcome' : 'sign-in'
}
