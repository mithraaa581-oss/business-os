import { Eye, LoaderCircle, Send, UserRound } from 'lucide-react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { useSession } from '@/hooks/useSession'
import type { AutopilotRun } from '@/types/api'
import { formatTimestamp, plural } from '@/utils/format'

const OUTCOME = {
  sent: { label: 'Sent for approval', icon: Send, className: 'text-primary-strong' },
  needs_person: { label: 'Needs a person', icon: UserRound, className: 'text-warning' },
  watch: { label: 'Keeping watch', icon: Eye, className: 'text-muted-foreground' },
}

const APPROVAL = {
  pending: 'Waiting for a decision',
  approved: 'Approved, ready to send',
  rejected: 'Rejected',
  done: 'Approved and sent',
}

/** One investigation: what set it off, which agents were asked and what was decided. */
export function Investigation({ run }: { run: AutopilotRun }) {
  const { timezone } = useSession().organisation
  const titles = new Map(run.alerts.map((alert) => [alert.id, alert.title]))
  const decided = new Set(run.decisions.flatMap((decision) => decision.alert_ids))
  const undecided = run.alerts.filter((alert) => !decided.has(alert.id))
  const running = run.status === 'running'
  return (
    <article className="rounded-xl border bg-card">
      <header className="p-5 sm:p-6" aria-live="polite">
        <p className="text-sm text-muted-foreground">
          {run.trigger === 'watch' ? 'Started by itself' : `Started by ${run.started_by}`},{' '}
          {formatTimestamp(run.started_at, timezone)}
        </p>
        <h3 className="mt-1 flex items-center gap-2 text-lg font-semibold">
          {running && <LoaderCircle aria-hidden className="size-4 animate-spin text-primary" />}
          {running ? 'Looking into' : run.status === 'failed' ? 'Could not finish' : 'Looked into'}{' '}
          {plural(run.alerts.length, 'warning')}
        </h3>
        {run.summary && (
          <p className="mt-2 max-w-prose leading-relaxed break-words whitespace-pre-wrap">{run.summary}</p>
        )}
        {run.error && <p className="mt-2 text-critical">{run.error}</p>}
      </header>

      {run.tasks.length > 0 && (
        <section className="border-t px-5 py-4 sm:px-6">
          <h4 className="font-semibold">Agents it asked</h4>
          <ol className="mt-3 space-y-3">
            {run.tasks.map((task) => (
              <li key={task.id} className="flex gap-3">
                <AgentIcon agent={task.agent_key} />
                <div className="min-w-0">
                  <Link
                    to={`/agents/${task.agent_key}?do=${task.capability}&task=${task.id}`}
                    className="font-medium text-primary-strong hover:underline"
                  >
                    {task.title}
                  </Link>
                  <p className="max-w-prose text-muted-foreground">{task.summary}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>
      )}

      {run.decisions.length > 0 && (
        <section className="border-t px-5 py-4 sm:px-6">
          <h4 className="font-semibold">What it decided</h4>
          <ul className="mt-3 space-y-5">
            {run.decisions.map((decision, i) => {
              const { label, icon: Icon, className } = OUTCOME[decision.outcome]
              return (
                <li key={i}>
                  <p className={`flex items-center gap-1.5 text-sm font-medium ${className}`}>
                    <Icon aria-hidden className="size-4" />
                    {label}
                  </p>
                  <p className="mt-0.5 font-medium">
                    {decision.title ?? decision.alert_ids.map((id) => titles.get(id)).join('; ')}
                  </p>
                  <p className="mt-0.5 max-w-prose break-words">{decision.reason}</p>
                  {decision.next_step && (
                    <p className="mt-0.5 max-w-prose break-words text-muted-foreground">Next: {decision.next_step}</p>
                  )}
                  {decision.title && (
                    <p className="mt-0.5 text-sm text-muted-foreground">
                      Because of: {decision.alert_ids.map((id) => titles.get(id)).join('; ')}
                    </p>
                  )}
                  {decision.approval_status && (
                    <Link to="/approvals" className="mt-1 inline-block font-medium text-primary-strong hover:underline">
                      {APPROVAL[decision.approval_status]}
                    </Link>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}

      {undecided.length > 0 && (
        <section className="border-t px-5 py-4 sm:px-6">
          <h4 className="font-semibold">{running ? 'Still to decide' : 'Nothing decided about these'}</h4>
          <ul className="mt-2 space-y-1 text-muted-foreground">
            {undecided.map((alert) => (
              <li key={alert.id}>{alert.title}</li>
            ))}
          </ul>
        </section>
      )}
      {run.model && !running && (
        <p className="border-t px-5 py-3 text-sm text-muted-foreground sm:px-6">
          Written by {run.model} from the agents' results. Check it before you act.
        </p>
      )}
    </article>
  )
}
