import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { Link } from 'react-router'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { AgentChain, agentOf } from '@/components/workflows/AgentChain'
import { RunStatus } from '@/components/workflows/RunStatus'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Workflow, WorkflowTemplate } from '@/types/api'
import { formatWhen, plural } from '@/utils/format'
import { describeSchedule } from '@/utils/schedule'

function WorkflowRow({ workflow, timezone }: { workflow: Workflow; timezone: string }) {
  const { last_run: last, next_run_at: next } = workflow
  const paused = workflow.schedule && !workflow.is_active
  return (
    <li className="relative grid items-center gap-x-8 gap-y-3 border-t p-5 first:border-t-0 hover:bg-background sm:px-6 lg:grid-cols-[minmax(0,1fr)_auto_15rem]">
      <div className="min-w-0">
        <h3 className="text-lg font-semibold">
          <Link to={`/workflows/${workflow.id}`} className="after:absolute after:inset-0">
            {workflow.name}
          </Link>
        </h3>
        <p className="text-muted-foreground">{paused ? 'Paused' : describeSchedule(workflow.schedule)}</p>
      </div>
      <AgentChain agents={workflow.steps.map((step) => step.agent_key)} className="overflow-hidden" />
      <div className="text-sm">
        {last ? <RunStatus status={last.status} /> : <span className="font-medium">Not run yet</span>}
        <p className="text-muted-foreground">
          {next
            ? `Next: ${formatWhen(next, timezone)}`
            : last
              ? formatWhen(last.started_at, timezone)
              : plural(workflow.steps.length, 'step')}
        </p>
      </div>
    </li>
  )
}

function TemplateCard({ template }: { template: WorkflowTemplate }) {
  return (
    <li className="relative flex flex-col rounded-xl border bg-card p-5 transition-[border-color,box-shadow] hover:border-primary/50 hover:shadow-[0_6px_20px_rgb(23_32_51/0.07)]">
      <AgentChain agents={template.steps.map((step) => agentOf(step.target))} />
      <h3 className="mt-4 text-lg font-semibold">
        <Link to={`/workflows/new?template=${template.key}`} className="after:absolute after:inset-0">
          {template.name}
        </Link>
      </h3>
      <p className="mt-1 mb-4 text-muted-foreground">{template.description}</p>
      <p className="mt-auto text-sm font-medium">{describeSchedule(template.schedule)}</p>
    </li>
  )
}

export function Workflows() {
  const { timezone } = useSession().organisation
  const workflows = useQuery({ queryKey: ['workflows'], queryFn: api.workflows, refetchInterval: 30_000 })
  const options = useQuery({ queryKey: ['workflow-options'], queryFn: api.workflowOptions })
  const items = workflows.data
  return (
    <div className="space-y-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Workflows</h1>
          <p className="mt-1 max-w-prose text-muted-foreground">
            Put agent tasks in order and choose when they run. Anything that needs a decision waits on
            the Approvals page.
          </p>
        </div>
        <Link to="/workflows/new" className={buttonVariants()}>
          <Plus aria-hidden />
          New workflow
        </Link>
      </header>

      {workflows.isPending ? (
        <div role="status">
          <span className="sr-only">Loading workflows</span>
          <Skeleton className="h-48" />
        </div>
      ) : !items ? (
        <ErrorPanel title="Workflows didn't load" error={workflows.error} onRetry={() => workflows.refetch()} />
      ) : (
        items.length > 0 && (
          <section aria-labelledby="yours">
            <h2 id="yours" className="mb-4 text-lg font-semibold">Your workflows</h2>
            <ul className="overflow-hidden rounded-xl border bg-card">
              {items.map((workflow) => (
                <WorkflowRow key={workflow.id} workflow={workflow} timezone={timezone} />
              ))}
            </ul>
          </section>
        )
      )}

      {options.data ? (
        options.data.templates.length > 0 && (
          <section aria-labelledby="ready-made">
            <h2 id="ready-made" className="text-lg font-semibold">
              {items?.length ? 'Add a ready-made one' : 'Start with a ready-made one'}
            </h2>
            <p className="mt-0.5 mb-4 text-muted-foreground">You can change the steps and times before saving.</p>
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {options.data.templates.map((template) => (
                <TemplateCard key={template.key} template={template} />
              ))}
            </ul>
          </section>
        )
      ) : options.isError ? (
        <ErrorPanel title="Ready-made workflows didn't load" error={options.error} onRetry={() => options.refetch()} />
      ) : (
        <Skeleton className="h-64" />
      )}
    </div>
  )
}
