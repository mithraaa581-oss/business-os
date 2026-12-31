import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, LoaderCircle, Pencil, Play, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button, buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { RunStatus } from '@/components/workflows/RunStatus'
import { StepTrail } from '@/components/workflows/StepTrail'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { WorkflowDetail } from '@/types/api'
import { cn } from '@/utils/cn'
import { formatWhen } from '@/utils/format'
import { describeSchedule } from '@/utils/schedule'

const POLL_WHILE_RUNNING = 700

export function WorkflowDetails() {
  const id = Number(useParams().id)
  const { timezone } = useSession().organisation
  const navigate = useNavigate()
  const client = useQueryClient()
  const key = ['workflow', id]
  const [chosen, setChosen] = useState<number | null>(null)
  const [deleting, setDeleting] = useState(false)
  const query = useQuery({
    queryKey: key,
    queryFn: () => api.workflow(id),
    refetchInterval: ({ state }) =>
      state.data?.last_run?.status === 'running' ? POLL_WHILE_RUNNING : 30_000,
  })
  const store = (found: WorkflowDetail) => {
    client.setQueryData(key, found)
    client.invalidateQueries({ queryKey: ['workflows'] })
  }
  const run = useMutation({
    mutationFn: () => api.runWorkflow(id),
    onSuccess: (found) => {
      setChosen(null)
      store(found)
    },
  })
  const active = useMutation({ mutationFn: (on: boolean) => api.setWorkflowActive(id, on), onSuccess: store })
  const remove = useMutation({
    mutationFn: () => api.deleteWorkflow(id),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['workflows'] })
      navigate('/workflows')
    },
  })
  const running = query.data?.last_run?.status === 'running'
  useEffect(() => {
    if (running) return
    // A finished run may have added approvals, tasks and activity.
    for (const name of ['approvals', 'agents', 'agent', 'tasks', 'activity', 'workflows']) {
      client.invalidateQueries({ queryKey: [name] })
    }
  }, [running, client])

  if (query.isPending) {
    return (
      <div role="status" className="space-y-6">
        <span className="sr-only">Loading workflow</span>
        <Skeleton className="h-20 max-w-xl" />
        <Skeleton className="h-96" />
      </div>
    )
  }
  if (!query.data) {
    return <ErrorPanel title="This workflow didn't load" error={query.error} onRetry={() => query.refetch()} />
  }

  const workflow = query.data
  const { runs, schedule } = workflow
  const shown = runs.find((item) => item.id === chosen) ?? runs[0]
  const error = run.error ?? active.error ?? remove.error

  return (
    <div className="space-y-6">
      <header>
        <nav aria-label="Breadcrumb" className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground">
          <Link to="/workflows" className="hover:text-foreground hover:underline">Workflows</Link>
          <ChevronRight className="size-3.5" aria-hidden />
          <span aria-current="page" className="truncate">{workflow.name}</span>
        </nav>
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
          <div className="min-w-0">
            <h1 className="page-title break-words">{workflow.name}</h1>
            <p className="mt-1 text-muted-foreground">
              {describeSchedule(schedule)}. Made by {workflow.owner}
              {!workflow.can_edit && ', who is the only person who can run or edit it'}.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {workflow.can_edit && (
              <>
                <Link to={`/workflows/${id}/edit`} className={buttonVariants({ variant: 'outline' })}>
                  <Pencil aria-hidden />
                  Edit
                </Link>
                <Button disabled={running || run.isPending} onClick={() => run.mutate()}>
                  {running ? <LoaderCircle className="animate-spin" aria-hidden /> : <Play aria-hidden />}
                  {running ? 'Running…' : 'Run now'}
                </Button>
              </>
            )}
          </div>
        </div>
        {error && <p role="alert" className="mt-3 text-critical">{error.message}</p>}
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-labelledby="steps" className="rounded-xl border bg-card p-5 sm:p-6">
          <header className="mb-6 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
            <h2 id="steps" className="text-lg font-semibold">
              {!shown ? 'Steps' : shown === runs[0] ? 'Latest run' : 'Earlier run'}
            </h2>
            {shown && (
              <p aria-live="polite" className="flex flex-wrap gap-x-4 text-sm">
                <RunStatus status={shown.status} />
                <span className="text-muted-foreground">
                  {formatWhen(shown.started_at, timezone)},{' '}
                  {shown.trigger === 'schedule' ? 'on schedule' : 'started by hand'}
                </span>
              </p>
            )}
          </header>
          <StepTrail steps={shown?.steps ?? workflow.steps} />
        </section>

        <div className="space-y-6">
          {schedule && (
            <section aria-labelledby="schedule" className="rounded-xl border bg-card p-5">
              <div className="flex items-center justify-between gap-4">
                <h2 id="schedule" className="text-lg font-semibold">Run on schedule</h2>
                <Switch
                  aria-labelledby="schedule"
                  checked={workflow.is_active}
                  disabled={active.isPending || !workflow.can_stop || (!workflow.is_active && !workflow.can_edit)}
                  onCheckedChange={(on) => active.mutate(on)}
                />
              </div>
              <p className="mt-2 text-muted-foreground">
                {workflow.next_run_at ? 'Next run' : 'Paused. Turn it on to start again.'}
              </p>
              {workflow.next_run_at && (
                <p className="text-xl font-semibold">{formatWhen(workflow.next_run_at, timezone)}</p>
              )}
            </section>
          )}
          {runs.length > 0 && (
            <Panel title="Runs">
              <ul>
                {runs.map((item) => (
                  <li key={item.id} className="border-t">
                    <button
                      type="button"
                      aria-current={item === shown || undefined}
                      onClick={() => setChosen(item.id)}
                      className={cn(
                        'w-full px-5 py-3 text-left hover:bg-background',
                        item === shown && 'bg-primary-soft hover:bg-primary-soft',
                      )}
                    >
                      <RunStatus status={item.status} />
                      <span className="block pl-5.5 text-sm text-muted-foreground">
                        {formatWhen(item.started_at, timezone)},{' '}
                        {item.trigger === 'schedule' ? 'on schedule' : 'by hand'}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
          {workflow.can_stop &&
            (deleting ? (
              <div className="rounded-xl border bg-card p-5">
                <p className="font-medium">Delete this workflow and its run history?</p>
                <p className="mt-1 text-muted-foreground">
                  Results stay with the agents, and approvals stay where they are.
                </p>
                <div className="mt-4 flex gap-3">
                  <Button
                    className="bg-critical hover:bg-critical/90"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate()}
                  >
                    Delete workflow
                  </Button>
                  <Button variant="outline" onClick={() => setDeleting(false)}>Keep it</Button>
                </div>
              </div>
            ) : (
              <Button variant="ghost" className="text-muted-foreground" onClick={() => setDeleting(true)}>
                <Trash2 aria-hidden />
                Delete workflow
              </Button>
            ))}
        </div>
      </div>
    </div>
  )
}
