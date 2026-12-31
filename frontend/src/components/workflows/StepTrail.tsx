import { Check, LoaderCircle, Minus, X } from 'lucide-react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import type { RunStep, WorkflowStep } from '@/types/api'
import { cn } from '@/utils/cn'

const BADGE = {
  completed: { icon: Check, label: 'Finished', className: 'bg-success' },
  failed: { icon: X, label: 'Failed', className: 'bg-critical' },
  skipped: { icon: Minus, label: 'Skipped', className: 'bg-warning' },
  running: { icon: LoaderCircle, label: 'Working', className: 'bg-primary [&_svg]:animate-spin' },
  waiting: null,
}

/** The steps joined by a line, with what each one found once it has run. */
export function StepTrail({ steps }: { steps: (WorkflowStep | RunStep)[] }) {
  return (
    <ol>
      {steps.map((step, i) => {
        const run = 'status' in step ? step : null
        const badge = run && BADGE[run.status]
        const done = run?.status === 'completed'
        const days = step.inputs.days
        return (
          <li key={i} className="relative flex gap-4 pb-7 last:pb-0">
            {i < steps.length - 1 && (
              <span
                aria-hidden
                className={cn(
                  'absolute top-10 bottom-0 left-[1.1875rem] w-0.5 transition-colors duration-500',
                  done ? 'bg-primary' : 'bg-border',
                )}
              />
            )}
            <span className={cn('relative size-10 shrink-0', run?.status === 'waiting' && 'opacity-50')}>
              <AgentIcon agent={step.agent_key} tile className="size-10" />
              {badge && (
                <span
                  className={cn(
                    'absolute -right-1.5 -bottom-1.5 grid size-5 place-items-center rounded-full text-white ring-2 ring-card',
                    badge.className,
                  )}
                >
                  <badge.icon className="size-3" strokeWidth={3} aria-label={badge.label} />
                </span>
              )}
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <h3 className="font-semibold">
                {step.title}
                {typeof days === 'number' && (
                  <span className="font-normal text-muted-foreground"> for {days} days</span>
                )}
              </h3>
              {run?.summary ? (
                <p className="mt-0.5 max-w-prose">{run.summary}</p>
              ) : run?.status === 'running' ? (
                <p className="mt-0.5 text-muted-foreground">Working on it…</p>
              ) : (
                !run && step.send_for_approval && (
                  <p className="mt-0.5 text-muted-foreground">Sends what it prepares to Approvals</p>
                )
              )}
              {run?.note && (
                <p className={cn('mt-1 max-w-prose', done ? 'text-muted-foreground' : 'font-medium')}>
                  {run.note}
                </p>
              )}
              {run && (run.task_id !== null || run.sent > 0) && (
                <p className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1">
                  {run.sent > 0 && (
                    <Link to="/approvals" className="font-medium text-primary-strong hover:underline">
                      {run.sent} sent for approval
                    </Link>
                  )}
                  {run.task_id !== null && (
                    <Link
                      to={`/agents/${step.agent_key}?do=${step.target.split('.')[1]}&task=${run.task_id}`}
                      className="font-medium text-primary-strong hover:underline"
                    >
                      Open the full result
                    </Link>
                  )}
                </p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
