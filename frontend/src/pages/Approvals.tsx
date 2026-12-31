import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { TextAreaField, TextField } from '@/components/ui/field'
import { Skeleton } from '@/components/ui/skeleton'
import { useOpenDemo, useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Approval } from '@/types/api'
import { formatMoney, formatNumber, formatTimestamp } from '@/utils/format'

/** What approving does, said before the button is pressed. */
const EFFECT: Record<Approval['kind'], string> = {
  purchase_order: 'Approving creates a draft purchase order. Nothing is sent until you choose to send it.',
  payment_reminder: 'Approving makes the message ready. Nothing is sent until you choose to send it.',
  complaint_reply: 'Approving makes the reply ready. Nothing is sent until you choose to send it.',
  supplier_query: 'Approving makes the question ready. Nothing is sent until you choose to send it. The bill stays on record until you hear back.',
  delivery_chase: 'Approving makes the message ready. Nothing is sent until you choose to send it.',
  leave_request: 'Your decision is recorded on the leave request with your name.',
}

const SENT: Record<Approval['kind'], string> = {
  purchase_order: 'Once you have sent it, mark it as sent. The order then counts as stock on the way.',
  payment_reminder: 'Once you have sent it, mark it as sent.',
  complaint_reply: 'Once you have sent it, mark it as sent. The complaint then shows as in progress.',
  supplier_query: 'Once you have sent it, mark it as sent. Hold the bill until the supplier replies.',
  delivery_chase: 'Once you have sent it, mark it as sent. Record the delivery when it arrives.',
  leave_request: '',
}

function outcome(item: Approval) {
  if (item.status === 'rejected') return item.kind === 'leave_request' ? 'Declined' : 'Rejected'
  return item.kind === 'leave_request' ? 'Approved' : 'Sent'
}

function OrderLines({ item, currency }: { item: Approval; currency: string }) {
  const priced = item.total !== null
  return (
    <div className="overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label="Order lines">
      <table className="w-full">
        <thead className="bg-background text-left text-sm text-muted-foreground">
          <tr>
            <th scope="col" className="px-4 py-2 font-medium">Item</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Quantity</th>
            {priced && <th scope="col" className="px-4 py-2 text-right font-medium">Cost</th>}
          </tr>
        </thead>
        <tbody>
          {item.lines.map((line) => (
            <tr key={line.item} className="border-t">
              <td className="px-4 py-2 font-medium">{line.item}</td>
              <td className="px-4 py-2 text-right tabular-nums">{formatNumber(line.quantity)}</td>
              {priced && (
                <td className="px-4 py-2 text-right tabular-nums">{formatMoney(line.cost ?? 0, currency)}</td>
              )}
            </tr>
          ))}
        </tbody>
        {priced && (
          <tfoot>
            <tr className="border-t bg-background font-semibold">
              <td className="px-4 py-2" colSpan={2}>Total at recorded cost</td>
              <td className="px-4 py-2 text-right tabular-nums">{formatMoney(item.total!, currency)}</td>
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  )
}

function OpenItem({ item }: { item: Approval }) {
  const { currency, timezone } = useSession().organisation
  const client = useQueryClient()
  const [body, setBody] = useState(item.body ?? '')
  const [note, setNote] = useState('')
  const [rejecting, setRejecting] = useState(false)
  const [copied, setCopied] = useState<'idle' | 'copied' | 'failed'>('idle')
  const refresh = () => client.invalidateQueries()
  const decide = useMutation({
    mutationFn: (approve: boolean) =>
      api.decide(item.id, {
        approve,
        note: note.trim() || undefined,
        body: approve && item.body ? body : undefined,
      }),
    onSuccess: refresh,
  })
  const sent = useMutation({ mutationFn: () => api.markSent(item.id), onSuccess: refresh })
  const [to, setTo] = useState(item.to ?? '')
  const email = useMutation({ mutationFn: () => api.sendEmail(item.id, to.trim()), onSuccess: refresh })
  const busy = decide.isPending || sent.isPending || email.isPending
  const error = decide.error ?? sent.error ?? email.error
  const ready = item.status === 'approved'
  const leave = item.kind === 'leave_request'
  const canEmail = ready && item.email_mode !== 'off'
  const refuse = ready ? 'Cancel it' : leave ? 'Decline' : 'Reject'

  return (
    <article data-guide="approval" aria-labelledby={`approval-${item.id}`} className="rounded-xl border bg-card p-5 sm:p-6">
      <header className="flex gap-4">
        <AgentIcon agent={item.agent_key} tile className="size-10" />
        <div className="min-w-0">
          <h3 id={`approval-${item.id}`} className="text-lg font-semibold">{item.title}</h3>
          <p className="text-sm text-muted-foreground">
            {item.kind_label}, {item.suggested_by ? `suggested by ${item.suggested_by} for` : 'asked for by'} {item.requested_by} on {formatTimestamp(item.created_at, timezone)}
          </p>
        </div>
      </header>
      <div className="mt-5 space-y-5">
        {item.reason && (
          <section className="rounded-lg bg-primary-soft px-4 py-3">
            <h4 className="font-semibold">Why BIZIQ suggests this</h4>
            <p className="mt-0.5 max-w-prose break-words">{item.reason}</p>
            <p className="mt-1 text-sm text-muted-foreground">Written by AI. Check it before you decide.</p>
          </section>
        )}
        <dl className="flex flex-wrap gap-x-10 gap-y-3">
          {item.facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        <section>
          <h4 className="font-semibold">Expected impact</h4>
          <p className="mt-0.5 max-w-prose">{item.impact}</p>
          <Link
            to={`/agents/${item.agent_key}?do=${item.capability}&task=${item.task_id}`}
            className="mt-1 inline-block font-medium text-primary-strong hover:underline"
          >
            See the records behind it
          </Link>
        </section>
        {item.lines.length > 0 && <OrderLines item={item} currency={currency} />}
        {item.body !== null &&
          (ready || !item.can_decide ? (
            <section className="rounded-lg border">
              <header className="flex items-center justify-between gap-3 border-b px-4 py-2">
                <p className="min-w-0 truncate">
                  <span className="text-muted-foreground">To </span>
                  <span className="font-medium">{item.to ?? 'no email on record'}</span>
                </p>
                {ready && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      navigator.clipboard.writeText(item.body!).then(
                        () => setCopied('copied'),
                        () => setCopied('failed'),
                      )
                    }
                  >
                    {copied === 'copied' ? <Check aria-hidden /> : <Copy aria-hidden />}
                    <span aria-live="polite">
                      {copied === 'copied' ? 'Copied' : copied === 'failed' ? 'Select and copy' : 'Copy message'}
                    </span>
                  </Button>
                )}
              </header>
              <p className="max-w-prose px-4 py-3 break-words whitespace-pre-wrap">{item.body}</p>
            </section>
          ) : (
            <TextAreaField
              label={`Message to ${item.to ?? 'send (no email on record)'}`}
              hint={
                item.body.includes('[order number]')
                  ? 'You can change it before you approve. [order number] is filled in when you approve.'
                  : 'You can change it before you approve.'
              }
              rows={Math.min(18, item.body.split('\n').length + 2)}
              maxLength={5000}
              value={body}
              onChange={(event) => setBody(event.target.value)}
            />
          ))}
        {item.can_decide ? (
          <div className="space-y-4 border-t pt-4">
            <p className="max-w-prose text-muted-foreground">{canEmail ? 'Check the address, then send it from here. If you have already sent it another way, say so.' : ready ? SENT[item.kind] : EFFECT[item.kind]}</p>
            {rejecting && (
              <TextField
                label="Reason (optional)"
                maxLength={500}
                autoFocus
                value={note}
                onChange={(event) => setNote(event.target.value)}
              />
            )}
            {canEmail && !rejecting && (
              <div className="max-w-md space-y-2">
                <TextField label="Email address" type="email" value={to} onChange={(event) => setTo(event.target.value)} />
                {item.email_mode === 'test' && (
                  <p className="rounded-md bg-warning/12 px-3 py-2 text-sm">
                    Test mode: the email goes to {item.email_test_to}, not to this address.
                  </p>
                )}
                {email.isSuccess && item.email_mode === 'test' && (
                  <p role="status" className="text-sm text-success-strong">
                    Test sent. This stays open, because the real person hasn't received it.
                  </p>
                )}
              </div>
            )}
            {error && <p role="alert" className="text-critical">{error.message}</p>}
            <div className="flex flex-wrap gap-3">
              {rejecting ? (
                <>
                  <Button disabled={busy} onClick={() => decide.mutate(false)}>
                    {ready ? 'Confirm cancellation' : leave ? 'Confirm decline' : 'Confirm rejection'}
                  </Button>
                  <Button variant="outline" disabled={busy} onClick={() => setRejecting(false)}>
                    Go back
                  </Button>
                </>
              ) : (
                <>
                  {canEmail && (
                    <Button disabled={busy || !to.trim()} onClick={() => email.mutate()}>
                      {email.isPending ? 'Sending…' : item.email_mode === 'test' ? 'Send test email' : 'Send email'}
                    </Button>
                  )}
                  {ready ? (
                    <Button variant={canEmail ? 'outline' : 'default'} disabled={busy} onClick={() => sent.mutate()}>{canEmail ? 'I sent it myself' : 'Mark as sent'}</Button>
                  ) : (
                    <Button
                      disabled={busy || (item.body !== null && !body.trim())}
                      onClick={() => decide.mutate(true)}
                    >
                      Approve
                    </Button>
                  )}
                  <Button variant="outline" disabled={busy} onClick={() => setRejecting(true)}>{refuse}</Button>
                </>
              )}
            </div>
          </div>
        ) : (
          <p className="border-t pt-4 text-muted-foreground">
            {ready ? 'Approved. An owner or manager still has to send it.' : 'Waiting for an owner or manager to decide.'}
          </p>
        )}
      </div>
    </article>
  )
}

export function Approvals() {
  const { timezone, is_demo } = useSession().organisation
  const openDemo = useOpenDemo()
  const approvals = useQuery({ queryKey: ['approvals'], queryFn: api.approvals, refetchInterval: 60_000 })
  // What BIZIQ just prepared comes first, then the newest.
  const [params] = useSearchParams()
  const first = (params.get('first') ?? '').split(',').map(Number)
  const items = approvals.data ?? []
  const open = items.toSorted((a, b) =>
    Number(first.includes(b.id)) - Number(first.includes(a.id)) || b.id - a.id)
  const groups = [
    { title: 'Waiting for a decision', items: open.filter((item) => item.status === 'pending') },
    { title: 'Approved, ready to send', items: open.filter((item) => item.status === 'approved') },
  ].filter((group) => group.items.length)
  const closed = items.filter((item) => item.status === 'done' || item.status === 'rejected')

  return (
    <div className="max-w-4xl space-y-8">
      <header>
        <h1 className="page-title">Approvals</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Agents prepare orders, messages and requests. Nothing happens until a person approves it.
        </p>
      </header>
      {approvals.isPending ? (
        <div role="status">
          <span className="sr-only">Loading approvals</span>
          <Skeleton className="h-72" />
        </div>
      ) : !approvals.data ? (
        <ErrorPanel title="Approvals didn't load" error={approvals.error} onRetry={() => approvals.refetch()} />
      ) : (
        <>
          {groups.length === 0 && (
            <section className="rounded-xl border bg-card p-5 sm:p-6">
              <h2 className="text-lg font-semibold">Nothing is waiting</h2>
              <p className="mt-1 mb-4 max-w-prose text-muted-foreground">
                Run one of these, then choose Send for approval on what the agent prepares.
              </p>
              <ul className="space-y-2">
                {([
                  ['inventory', 'reorder_plan', 'Purchase orders from the reorder plan'],
                  ['finance', 'draft_reminders', 'Payment reminders'],
                  ['customer_service', 'draft_replies', 'Replies to complaints'],
                  ['risk', 'duplicate_bills', 'Questions about duplicate bills'],
                  ['hr', 'leave_requests', 'Leave requests'],
                ] as const).map(([agent, task, label]) => (
                  <li key={task}>
                    <Link
                      to={`/agents/${agent}?do=${task}`}
                      className="inline-flex items-center gap-3 font-medium text-primary-strong hover:underline"
                    >
                      <AgentIcon agent={agent} />
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
              {!is_demo && (
                <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3 border-t pt-4">
                  <p className="text-muted-foreground">No records yet? See how approvals look in a shop with made-up records.</p>
                  <Button variant="outline" disabled={openDemo.isPending} onClick={() => openDemo.mutate('/approvals')}>
                    {openDemo.isPending ? 'Opening…' : 'Open the demo shop'}
                  </Button>
                  {openDemo.error && <p role="alert" className="text-critical">{openDemo.error.message}</p>}
                </div>
              )}
            </section>
          )}
          {groups.map((group) => (
            <section key={group.title} aria-label={group.title} className="space-y-4">
              <h2 className="text-lg font-semibold">
                {group.title} ({formatNumber(group.items.length)})
              </h2>
              {group.items.map((item) => (
                <OpenItem key={`${item.id}-${item.status}`} item={item} />
              ))}
            </section>
          ))}
          {closed.length > 0 && (
            <Panel title="Finished">
              <ul>
                {closed.map((item) => (
                  <li key={item.id} className="grid gap-x-6 gap-y-0.5 border-t px-5 py-3 sm:grid-cols-[1fr_auto]">
                    <span className="font-medium">{item.title}</span>
                    <span className="text-sm text-muted-foreground">
                      {outcome(item)} by {item.decided_by}
                      {item.decided_at && `, ${formatTimestamp(item.decided_at, timezone)}`}
                    </span>
                    {item.note && <span className="text-muted-foreground sm:col-span-2">{item.note}</span>}
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </>
      )}
    </div>
  )
}
