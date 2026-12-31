import { ArrowUp, ClipboardCheck, Compass, OctagonAlert, Send, X } from 'lucide-react'
import { Popover } from 'radix-ui'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { Button } from '@/components/ui/button'
import { useGuide } from '@/components/guide/GuideProvider'
import { useAskBiziq } from '@/hooks/useAskBiziq'
import { useAttention } from '@/hooks/useAttention'
import { useSession } from '@/hooks/useSession'
import { formatNumber, plural } from '@/utils/format'
import { BiziqIcon } from './BiziqIcon'

const SHOWN_ALERTS = 3

function Row({ to, icon, children, onOpen }: {
  to: string
  icon: ReactNode
  children: ReactNode
  onOpen: () => void
}) {
  return (
    <li>
      <Link to={to} onClick={onOpen} className="flex items-start gap-3 px-4 py-2.5 hover:bg-background">
        {icon}
        <span className="min-w-0">{children}</span>
      </Link>
    </li>
  )
}

/** BIZIQ on every page: shows what is waiting for you, and takes a question. */
export function BiziqLauncher() {
  const { permissions } = useSession()
  const { pathname } = useLocation()
  const attention = useAttention()
  const guide = useGuide()
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const ask = useAskBiziq(() => {
    setOpen(false)
    setQuestion('')
  })
  // On the workflow editor it would cover the step controls on a phone.
  if (guide.active || pathname === '/assistant' || /^\/workflows\/(new|\d+\/edit)$/.test(pathname)) return null

  const { alerts, toDecide, toSend, count } = attention
  const close = () => setOpen(false)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!ask.isPending) ask.mutate({ question })
  }
  const greeting = count
    ? `${plural(count, 'thing')} ${count === 1 ? 'needs' : 'need'} you`
    : attention.failed
      ? "I couldn't check what needs you"
      : attention.known
        ? 'Nothing urgent right now'
        : 'Checking what needs you…'

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        aria-label={count ? `BIZIQ: ${greeting}` : 'BIZIQ'}
        className="fixed right-4 bottom-4 z-30 grid print:hidden size-15 place-items-center rounded-full bg-card text-primary shadow-[0_2px_6px_rgb(23_32_51/0.12),0_10px_28px_rgb(23_32_51/0.18)] transition-transform hover:scale-105 sm:right-6 sm:bottom-6"
      >
        <BiziqIcon
          follow
          mood={ask.isPending ? 'thinking' : count ? 'attentive' : 'idle'}
          className="size-9"
        />
        {count > 0 && (
          <span
            key={count}
            aria-hidden
            className="absolute -top-0.5 -right-0.5 grid h-5.5 min-w-5.5 place-items-center rounded-full bg-critical px-1.5 text-xs font-semibold text-white ring-2 ring-background"
          >
            {formatNumber(count)}
          </span>
        )}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="end"
          sideOffset={12}
          collisionPadding={16}
          aria-label="BIZIQ"
          className="z-40 flex max-h-(--radix-popover-content-available-height) w-[min(23rem,calc(100vw-2rem))] flex-col overflow-y-auto rounded-xl border bg-card shadow-[0_12px_40px_rgb(23_32_51/0.2)]"
        >
          <header className="flex items-center gap-3 px-4 pt-4 pb-3">
            <BiziqIcon mood={count ? 'attentive' : 'idle'} className="size-8 text-primary" />
            <h2 className="flex-1 text-lg font-semibold">{greeting}</h2>
            <Popover.Close
              aria-label="Close"
              className="grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-muted"
            >
              <X className="size-4" aria-hidden />
            </Popover.Close>
          </header>
          {count > 0 && (
            <ul className="border-t py-1.5">
              {toDecide.length > 0 && (
                <Row
                  to="/approvals"
                  onOpen={close}
                  icon={<ClipboardCheck className="mt-0.5 size-4.5 shrink-0 text-primary" aria-hidden />}
                >
                  {plural(toDecide.length, 'request')} waiting for your decision
                </Row>
              )}
              {toSend.length > 0 && (
                <Row
                  to="/approvals"
                  onOpen={close}
                  icon={<Send className="mt-0.5 size-4.5 shrink-0 text-primary" aria-hidden />}
                >
                  {plural(toSend.length, 'approved item')} for you to send
                </Row>
              )}
              {alerts.slice(0, SHOWN_ALERTS).map((alert) => (
                <Row
                  key={alert.id}
                  to={`/agents/${alert.agent_key}`}
                  onOpen={close}
                  icon={<OctagonAlert className="mt-0.5 size-4.5 shrink-0 text-critical" aria-hidden />}
                >
                  <span className="block">{alert.title}</span>
                  <span className="block text-sm text-muted-foreground">{alert.next_step}</span>
                </Row>
              ))}
              {alerts.length > SHOWN_ALERTS && (
                <li className="px-4 pt-1 pb-2 pl-11.5">
                  <Link to="/" onClick={close} className="font-medium text-primary-strong hover:underline">
                    See all {formatNumber(alerts.length)} critical items
                  </Link>
                </li>
              )}
            </ul>
          )}
          <ul className="border-t py-1.5">
            <Row
              to="/guide"
              onOpen={close}
              icon={<Compass className="mt-0.5 size-4.5 shrink-0 text-primary" aria-hidden />}
            >
              Show me how to do something
            </Row>
          </ul>
          {permissions.includes('agents.run') && (
            <form onSubmit={submit} className="border-t p-3">
              <div className="flex items-center gap-2">
                <input
                  aria-label="Ask BIZIQ"
                  placeholder="Ask about your business"
                  required
                  minLength={3}
                  maxLength={2000}
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  className="h-10 min-w-0 flex-1 rounded-md border border-input bg-card px-3 text-[1rem] sm:text-base"
                />
                <Button type="submit" size="icon" aria-label="Ask" disabled={ask.isPending}>
                  <ArrowUp aria-hidden />
                </Button>
              </div>
              {ask.error && (
                <p role="alert" className="mt-2 text-sm text-critical">
                  {ask.error.message}{' '}
                  <Link to="/assistant" onClick={close} className="font-medium underline">
                    Open BIZIQ
                  </Link>
                </p>
              )}
            </form>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
