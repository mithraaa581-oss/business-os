import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { api } from '@/services/api'

/** Looks for emailed problems while a page is open, and opens the agents at work when one arrives. */
export function useEmailWatch() {
  const navigate = useNavigate()
  // Also in the background, because the email is usually written in another tab.
  const email = useQuery({
    queryKey: ['problem-email'], queryFn: api.problemEmail, staleTime: 0,
    refetchInterval: 3_000, refetchIntervalInBackground: true,
  })
  // Some hosts do nothing between visits, so an open page asks them to look for new emails.
  const check = useQuery({
    queryKey: ['problem-email-check'], queryFn: api.checkEmail, enabled: !!email.data, refetchInterval: 20_000,
    refetchIntervalInBackground: true, retry: false,
  })
  // An email that arrives while this page is open takes the person to the agents at work on it.
  const loaded = email.isFetchedAfterMount
  const newest = email.data?.latest?.id ?? 0
  const before = useRef<number | null>(null)
  useEffect(() => {
    if (!loaded) return
    if (before.current === null) before.current = newest
    else if (newest > before.current) navigate(`/assistant?question=${newest}`)
  }, [loaded, newest, navigate])
  return { email, check, loaded }
}
