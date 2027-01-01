import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Mail } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Button, buttonVariants } from '@/components/ui/button'
import { useEmailWatch } from '@/hooks/useEmailWatch'
import { api } from '@/services/api'

const STATUS = {
  running: 'Your email arrived. The agents are working on it now.',
  completed: 'The agents worked on your last email and replied. Check your inbox and Spam.',
  failed: "The agents couldn't finish your last email.",
}
const REPLY = {
  working: null,
  waiting: 'The agents prepared something for you to approve. The reply goes out after you decide.',
  sent: null,
  failed: "The agents worked on your last email, but the reply couldn't be sent.",
}

const WRITES_FROM = 'business-os-writes-from'

function remembered() {
  try {
    return localStorage.getItem(WRITES_FROM)
  } catch {
    return null // storage is blocked, so they are asked each time
  }
}

function remember(address: string) {
  try {
    localStorage.setItem(WRITES_FROM, address)
  } catch {
    // Storage is blocked.
  }
}

/** The address for sending a problem by email. Hidden when that isn't set up for this person. */
export function EmailProblem({ problem }: { problem: string }) {
  const { email, check, loaded } = useEmailWatch()
  const [changing, setChanging] = useState(false)
  const client = useQueryClient()
  const name = useMutation({
    mutationFn: api.writeFrom,
    onSuccess: (found) => {
      if (found?.sender) remember(found.sender)
      client.setQueryData(['problem-email'], found)
      setChanging(false)
    },
  })
  // A new demo doesn't know the person, but this browser does.
  const unnamed = loaded && !!email.data && !email.data.sender
  const tried = useRef(false)
  const { mutate } = name
  useEffect(() => {
    const known = remembered()
    if (!unnamed || tried.current || !known) return
    tried.current = true
    mutate(known)
  }, [unnamed, mutate])
  if (!email.data) return null
  const { to, sender, subject, latest } = email.data
  const body = problem.trim() || 'Describe your problem here.'
  const mailto = `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
  const gmail = `https://mail.google.com/mail/?${new URLSearchParams({
    ...(sender && { authuser: sender }), view: 'cm', fs: '1', to, su: subject, body,
  })}`
  const usesGmail = !!sender?.endsWith('@gmail.com')
  return (
    <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3 border-t pt-5">
      <div className="min-w-0 flex-1 basis-72">
        <h3 className="flex items-center gap-2 font-semibold">
          <Mail aria-hidden className="size-4 text-primary-strong" />
          Or email your problem
        </h3>
        <p className="mt-1 text-sm break-words text-muted-foreground">
          {sender ? (
            <>
              Write to <span className="font-medium text-foreground">{to}</span> from{' '}
              <span className="font-medium text-foreground">{sender}</span>, with any subject. Keep this page open: when
              your email arrives, it shows you the agents at work and anything to approve. Then the reply is sent.
            </>
          ) : 'Which email address will you write from? The agents answer to it, and this page shows them at work.'}
        </p>
        {sender && !changing ? (
          <button type="button" onClick={() => setChanging(true)} className="mt-1 text-sm font-medium text-primary-strong hover:underline">
            Write from another address
          </button>
        ) : (
          <form
            className="mt-3 flex max-w-md flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              name.mutate(String(new FormData(event.currentTarget).get('address')))
            }}
          >
            <input
              name="address" type="email" required autoComplete="email" aria-label="Your email address"
              placeholder="you@gmail.com" defaultValue={sender ?? ''}
              className="h-10 min-w-0 flex-1 basis-52 rounded-md border border-input bg-card px-3"
            />
            <Button type="submit" variant="outline" disabled={name.isPending}>{name.isPending ? 'Saving…' : 'Use this address'}</Button>
            {name.error && <p role="alert" className="w-full text-sm text-critical">{name.error.message}</p>}
          </form>
        )}
        {check.data?.refused && (
          <p role="alert" className="mt-2 rounded-md border border-critical/40 bg-critical/5 px-3 py-2 text-sm">
            Emails can't be read right now: the mailbox refused this site's password. Use the box above instead.
            If you run this site, correct INBOX_PASSWORD and deploy again.
          </p>
        )}
        <p className="mt-2 text-sm">
          <strong className="font-semibold">Can't see the reply?</strong> It may be in your Spam folder. Open it there and
          choose “Report not spam”.
        </p>
      </div>
      {sender && <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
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
      </div>}
      <div role="status" className="w-full empty:hidden">
        {latest && (
          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-lg bg-primary-soft px-4 py-3">
            <div className="min-w-0 flex-1 basis-64">
              <p className="flex items-center gap-2 font-medium">
                {latest.status === 'running' && (
                  <span aria-hidden className="size-2.5 shrink-0 animate-pulse rounded-full bg-gold motion-reduce:animate-none" />
                )}
                {(latest.reply && REPLY[latest.reply]) ?? STATUS[latest.status]}
              </p>
              <p className="mt-0.5 truncate text-sm text-muted-foreground">{latest.question}</p>
            </div>
            <Link
              to={`/assistant?question=${latest.id}`}
              className="flex items-center gap-1.5 font-semibold text-primary-strong hover:underline"
            >
              {latest.status === 'running' ? 'Watch them work' : latest.reply === 'waiting' ? 'Decide now' : 'See how they worked'}
              <ArrowRight aria-hidden className="size-4" />
            </Link>
          </div>
        )}
      </div>
    </div>
  )
}
