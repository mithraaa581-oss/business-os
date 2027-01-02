import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, Circle, Mail, Minus } from 'lucide-react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { Button, buttonVariants } from '@/components/ui/button'
import { api } from '@/services/api'
import type { AssistantRequest, SolveAction } from '@/types/api'
import { useSession } from '@/hooks/useSession'
import { formatMoney, formatNumber, plural } from '@/utils/format'

/** The agents BIZIQ chose and why, with what each has really done so far. */
export function AgentPlan({ request }: { request: AssistantRequest }) {
  if (!request.plan.length) return null
  const running = request.status === 'running'
  return (
    <section className="mt-5">
      <h3 className="font-semibold">BIZIQ's plan</h3>
      <ul className="mt-2 divide-y rounded-lg border">
        {request.plan.map((step) => {
          const tasks = request.tasks.filter((task) => task.agent_key === step.agent)
          const failed = tasks.length > 0 && tasks.every((task) => task.error)
          const [Icon, label] = failed
            ? [Minus, "Couldn't finish"] as const
            : tasks.length
              ? [Check, 'Done'] as const
              : running ? [Circle, 'Waiting'] as const : [Minus, request.tasks.length ? 'Not used' : 'Needs your records'] as const
          return (
            <li key={step.agent} className="flex items-center gap-3 px-4 py-3">
              <AgentIcon agent={step.agent} tile />
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{step.name}</span>
                <span translate="no" className="block text-sm break-words text-muted-foreground">{step.why}</span>
              </span>
              <span
                className={`flex shrink-0 items-center gap-1.5 text-sm font-medium ${
                  label === 'Done' ? 'text-primary-strong' : 'text-muted-foreground'}`}
              >
                <Icon className="size-4" aria-hidden />
                {label}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

const STATUS: Record<SolveAction['status'], string> = {
  pending: 'Waiting for a decision',
  approved: 'Approved, ready to send',
  done: 'Done',
  rejected: 'Rejected',
}

/** Decides one item here, without leaving the agents' work. */
function Decide({ action }: { action: SolveAction }) {
  const client = useQueryClient()
  const decide = useMutation({
    mutationFn: (approve: boolean) => api.decide(action.approval_id, { approve }),
    onSettled: () => client.invalidateQueries(),
  })
  return (
    <div className="mt-3">
      {action.body && (
        <details className="mb-3 text-sm">
          <summary className="cursor-pointer font-medium text-primary-strong">Read the message</summary>
          <p className="mt-2 max-w-prose rounded-md border px-3 py-2 break-words whitespace-pre-wrap" translate="no">{action.body}</p>
        </details>
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate(true)} aria-label={`Approve: ${action.title}`}>
          {decide.isPending && decide.variables ? 'Approving…' : 'Approve'}
        </Button>
        <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate(false)} aria-label={`Reject: ${action.title}`}>
          {decide.isPending && !decide.variables ? 'Rejecting…' : 'Reject'}
        </Button>
      </div>
      {decide.error && <p role="alert" className="mt-2 text-sm text-critical">{decide.error.message}</p>}
    </div>
  )
}

/** For an emailed problem: whether the reply has gone, and what it waits for. */
export function ReplyStatus({ request }: { request: AssistantRequest }) {
  const client = useQueryClient()
  const send = useMutation({ mutationFn: () => api.sendReply(request.id), onSettled: () => client.invalidateQueries() })
  const text = request.status === 'running' ? 'The reply goes to your inbox when the agents finish and you have decided.'
    : {
        working: 'Sending the reply to your inbox…',
        waiting: 'Your reply is ready. It goes to your inbox after you decide on the items above.',
        sent: 'Reply sent. Check your inbox, and your Spam folder.',
        failed: "The reply couldn't be sent by email. The full answer is on this page.",
      }[request.reply!]
  return (
    <div role="status" className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border px-4 py-3">
      <p className="flex min-w-0 flex-1 basis-64 items-center gap-2 font-medium">
        <Mail aria-hidden className="size-4 shrink-0 text-primary-strong" />
        {text}
      </p>
      {request.reply === 'waiting' && (
        <Button size="sm" variant="outline" disabled={send.isPending} onClick={() => send.mutate()}>
          {send.isPending ? 'Sending…' : 'Send the reply now'}
        </Button>
      )}
      {send.error && <p role="alert" className="w-full text-sm text-critical">{send.error.message}</p>}
    </div>
  )
}

/** What BIZIQ put on the Approvals page. Counted from records, not taken from the model's words. */
export function PreparedForYou({ request }: { request: AssistantRequest }) {
  const { organisation: { currency }, permissions } = useSession()
  const { actions } = request
  // Without any records no agent runs, so what helps is adding some.
  if (request.status === 'completed' && !request.tasks.length) {
    return (
      <div className="mt-5 rounded-lg bg-primary-soft p-4 sm:p-5">
        <h3 className="font-semibold">The agents need your records to do the work</h3>
        <p className="mt-1 max-w-prose">Once they can read your records, they can check the cause and prepare messages and orders for you to approve.</p>
        {permissions.includes('records.import') && (
          <Link to="/agents/administration?do=import_records" className={`${buttonVariants()} mt-4`}>Add your records</Link>
        )}
      </div>
    )
  }
  if (!actions.length) {
    return request.status === 'completed' ? (
      <p className="mt-5 max-w-prose rounded-lg border px-4 py-3 text-muted-foreground">
        BIZIQ sent nothing for approval this time.
        {request.tasks.some((task) => task.result?.proposals?.length)
          && ' The agents did prepare something. Open their results below to send it yourself.'}
      </p>
    ) : null
  }
  const waiting = actions.filter((action) => action.status === 'pending').length
  return (
    <section className="mt-5 rounded-lg bg-primary-soft p-4 sm:p-5">
      <h3 className="text-lg font-semibold">
        {waiting ? `${plural(waiting, 'item')} ready for a decision` : 'What the agents prepared'}
      </h3>
      {request.worth.length > 0 && (
        <dl className="mt-3 flex flex-wrap gap-x-10 gap-y-3">
          {request.worth.map((item) => (
            <div key={item.label}>
              <dt className="text-sm">{item.label}</dt>
              <dd className="text-2xl leading-tight font-semibold tabular-nums">
                {item.format === 'money' ? formatMoney(item.value, currency) : formatNumber(Number(item.value))}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <ul className="mt-3 space-y-3">
        {actions.map((action) => (
          <li key={action.approval_id} className="rounded-md bg-card px-4 py-3">
            <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
              <span className="font-medium break-words">{action.title}</span>
              <span className="text-sm text-muted-foreground">{STATUS[action.status]}</span>
            </div>
            <p translate="no" className="mt-1 max-w-prose text-sm break-words">{action.reason}</p>
            {action.already_there && (
              <p className="mt-1 text-sm text-muted-foreground">This was already on the Approvals page.</p>
            )}
            {action.status === 'pending' && action.can_decide && <Decide action={action} />}
          </li>
        ))}
      </ul>
      <Link to={`/approvals?first=${actions.map((action) => action.approval_id).join(',')}`} className={`${buttonVariants()} mt-4`}>Go to Approvals</Link>
    </section>
  )
}
