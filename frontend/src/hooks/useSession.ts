import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '@/services/api'
import type { Session } from '@/types/api'

const SESSION_KEY = ['session']
const KNOWN = 'business-os-has-account'

/** Whether someone has signed in to their own business in this browser before. */
export function hasAccountHere() {
  try {
    return localStorage.getItem(KNOWN) === 'yes'
  } catch {
    return false // storage is blocked
  }
}

function rememberAccount(session: Session) {
  if (session.organisation.is_demo) return
  try {
    localStorage.setItem(KNOWN, 'yes')
  } catch {
    // Storage is blocked. They start at the welcome page instead.
  }
}

/** The signed-in session, or null when signed out. */
export function useSessionQuery() {
  return useQuery<Session | null>({
    queryKey: SESSION_KEY,
    queryFn: () =>
      api.me().catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }),
    staleTime: 5 * 60_000,
  })
}

/** For screens that only render when signed in. */
export function useSession(): Session {
  const { data } = useSessionQuery()
  if (!data) throw new Error('useSession was used outside the signed-in area')
  return data
}

export function useSignIn<Input>(action: (input: Input) => Promise<Session>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: action,
    onSuccess: (session) => {
      rememberAccount(session)
      // Someone signing in from the front page goes to their business, not back to that page.
      if (!session.organisation.is_demo && window.location.pathname === '/welcome') {
        window.history.replaceState(null, '', '/')
      }
      client.setQueryData(SESSION_KEY, session)
    },
  })
}

/** Loads the site afresh, so nothing from the business being left stays on screen.
 *  A reload, because opening `/` as a new visit shows the welcome page (see main.tsx). */
const startAt = (path: string) => {
  window.history.pushState(null, '', path)
  window.location.reload()
}

/** Visit the demo shop while signed in. The page to open is passed to `mutate`. */
export function useOpenDemo() {
  return useMutation({
    mutationFn: (_path: string) => api.exploreDemo(),
    onSuccess: (_, path) => startAt(path),
  })
}

/** Go back from the demo shop to the visitor's own business. */
export function useLeaveDemo() {
  return useMutation({ mutationFn: api.leaveDemo, onSuccess: () => startAt('/') })
}

export function useSignOut() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: api.logout,
    onSuccess: () => {
      // Drop everything the previous user could see.
      client.removeQueries({ predicate: (query) => query.queryKey[0] !== SESSION_KEY[0] })
      client.setQueryData(SESSION_KEY, null)
    },
  })
}

/** Opens the form for a new organisation, or for signing in. One browser holds one sign-in, so it signs out first. */
export function useCreateOrganisation(form: 'register' | 'sign-in' = 'register') {
  const signOut = useSignOut()
  return {
    isPending: signOut.isPending,
    error: signOut.error,
    // Not an onSuccess, which is skipped once signing out has removed the page.
    start: () => void signOut.mutateAsync().then(() => window.location.assign(`/#${form}`), () => {}),
  }
}
