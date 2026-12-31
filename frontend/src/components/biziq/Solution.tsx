import { Check, Circle, Minus } from 'lucide-react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { buttonVariants } from '@/components/ui/button'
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
                <span className="block text-sm break-words text-muted-foreground">{step.why}</span>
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
            <p className="mt-1 max-w-prose text-sm break-words">{action.reason}</p>
            {action.already_there && (
              <p className="mt-1 text-sm text-muted-foreground">This was already on the Approvals page.</p>
            )}
          </li>
        ))}
      </ul>
      <Link to={`/approvals?first=${actions.map((action) => action.approval_id).join(',')}`} className={`${buttonVariants()} mt-4`}>Go to Approvals</Link>
    </section>
  )
}
