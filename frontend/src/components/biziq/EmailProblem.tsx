import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Mail } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useNavigate } from 'react-router'
import { buttonVariants } from '@/components/ui/button'
import { api } from '@/services/api'

const STATUS = {
  running: 'Your email arrived. The agents are working on it now.',
  completed: 'The agents worked on your last email and replied. Check your inbox and Spam.',
  failed: "The agents couldn't finish your last email.",
}

/** The address for sending a problem by email. Hidden when that isn't set up for this person. */
export function EmailProblem({ problem }: { problem: string }) {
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
  if (!email.data) return null
  const { to, sender, subject, latest } = email.data
  const body = problem.trim() || 'Describe your problem here.'
  const mailto = `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
  const gmail = `https://mail.google.com/mail/?${new URLSearchParams({
    ...(sender && { authuser: sender }), view: 'cm', fs: '1', to, su: subject, body,
  })}`
  const usesGmail = !sender || sender.endsWith('@gmail.com')
  return (
    <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3 border-t pt-5">
      <div className="min-w-0 flex-1 basis-72">
        <h3 className="flex items-center gap-2 font-semibold">
          <Mail aria-hidden className="size-4 text-primary-strong" />
          Or email your problem
        </h3>
        <p className="mt-1 text-sm break-words text-muted-foreground">
          Send it to <span className="font-medium text-foreground">{to}</span> from{' '}
          {sender ? <span className="font-medium text-foreground">{sender}</span> : 'your own email'}. Keep
          this page open: when your email arrives, it shows you the agents at work. They reply with the evidence.
        </p>
        {check.data?.refused && (
          <p role="alert" className="mt-2 rounded-md border border-critical/40 bg-critical/5 px-3 py-2 text-sm">
            Emails can't be read right now: the mailbox refused this site's password. Use the box above instead.
            If you run this site, correct INBOX_PASSWORD and deploy again.
          </p>
        )}
        {sender && (
          <p className="mt-2 text-sm text-muted-foreground">Emails from any other address are not read.</p>
        )}
        {!sender && (
          <p className="mt-2 text-sm break-words text-muted-foreground">
            Keep this subject, so the agents know it's about this demo shop:{' '}
            <span className="font-medium text-foreground">{subject}</span>
          </p>
        )}
        <p className="mt-2 text-sm">
          <strong className="font-semibold">Can't see the reply?</strong> It may be in your Spam folder. Open it there and
          choose “Report not spam”.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <a
          href={usesGmail ? gmail : mailto}
          {...(usesGmail && { target: '_blank', rel: 'noreferrer' })}
          className={buttonVariants({ variant: 'outline' })}
        >
          {usesGmail ? 'Write it in Gmail' : 'Write the email'}
        </a>
        {usesGmail && (
          <a href={mailto} className="text-sm font-medium text-primary-strong hover:underline">Use another email app</a>
        )}
      </div>
      <div role="status" className="w-full empty:hidden">
        {latest && (
          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-lg bg-primary-soft px-4 py-3">
            <div className="min-w-0 flex-1 basis-64">
              <p className="flex items-center gap-2 font-medium">
                {latest.status === 'running' && (
                  <span aria-hidden className="size-2.5 shrink-0 animate-pulse rounded-full bg-gold motion-reduce:animate-none" />
                )}
                {STATUS[latest.status]}
              </p>
              <p className="mt-0.5 truncate text-sm text-muted-foreground">{latest.question}</p>
            </div>
            <Link
              to={`/assistant?question=${latest.id}`}
              className="flex items-center gap-1.5 font-semibold text-primary-strong hover:underline"
            >
              {latest.status === 'running' ? 'Watch them work' : 'See how they worked'}
              <ArrowRight aria-hidden className="size-4" />
            </Link>
          </div>
        )}
      </div>
    </div>
  )
}
