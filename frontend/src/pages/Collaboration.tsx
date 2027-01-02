import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, CircleDashed, LoaderCircle, Minus, Play, RotateCcw, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import { TaskResult } from '@/components/agents/TaskResult'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { locale } from '@/i18n/language'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Collaboration as Run, CollaborationStep, PlannedStep, Playbook } from '@/types/api'
import { cn } from '@/utils/cn'
import { formatNumber, formatTimestamp, plural } from '@/utils/format'

type Status = CollaborationStep['status']
const STATUS: Record<Status, { label: string; icon: typeof Check; className: string; border: string }> = {
  waiting: { label: 'Waiting', icon: CircleDashed, className: 'text-muted-foreground', border: 'border-dashed' },
  running: { label: 'Working', icon: LoaderCircle, className: 'text-primary-strong [&_svg]:animate-spin', border: 'border-primary ring-3 ring-primary/15' },
  completed: { label: 'Done', icon: Check, className: 'text-success-strong', border: 'border-success/60' },
  failed: { label: 'Failed', icon: X, className: 'text-critical', border: 'border-critical' },
  skipped: { label: 'Not run', icon: Minus, className: 'text-muted-foreground', border: '' },
}
const RUN_STATUS = { running: 'Working', completed: 'Finished', partial: 'Partly finished', failed: 'Did not finish' }
const REPLAY_MS = 1100
const ROW = 148

/** How many steps have to come before each one. Steps in the same column don't wait for each other. */
function columns(steps: PlannedStep[]) {
  const depth: number[] = []
  for (const step of steps) depth.push(step.needs.length ? 1 + Math.max(...step.needs.map((need) => depth[need]!)) : 0)
  return depth
}

function StatusLine({ status, time }: { status: Status; time?: string }) {
  const { label, icon: Icon, className } = STATUS[status]
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm font-medium', className)}>
      <Icon className="size-4" aria-hidden />
      {label}
      {time && <span className="font-normal text-muted-foreground">{time}</span>}
    </span>
  )
}

function took(step: CollaborationStep) {
  const ms = step.task?.duration_ms
  return ms === null || ms === undefined ? undefined : ms < 1000 ? `in ${formatNumber(Math.max(ms, 1))} ms` : `in ${formatNumber(Math.round(ms / 100) / 10)} s`
}

/** The steps as a network: lines show which results have to exist first. */
function Network({ steps, statuses }: { steps: PlannedStep[]; statuses: Status[] }) {
  const depth = columns(steps)
  const wide = Math.max(...depth) + 1
  const lanes = Array.from({ length: wide }, (_, column) => steps.flatMap((_, i) => (depth[i] === column ? [i] : [])))
  const tall = Math.max(...lanes.map((lane) => lane.length)) * ROW
  const middle = (i: number) => {
    const lane = lanes[depth[i]!]!
    return (tall / lane.length) * (lane.indexOf(i) + 0.5)
  }
  return (
    <div className="relative hidden lg:block" style={{ height: tall }}>
      <svg aria-hidden className="absolute inset-0 size-full" viewBox={`0 0 100 ${tall}`} preserveAspectRatio="none">
        {steps.flatMap((step, i) =>
          step.needs.map((need) => {
            const from = ((depth[need]! + 0.9) / wide) * 100
            const to = ((depth[i]! + 0.1) / wide) * 100
            const bend = (to - from) / 2
            const done = statuses[need] === 'completed'
            return (
              <path
                key={`${need}-${i}`}
                d={`M ${from} ${middle(need)} C ${from + bend} ${middle(need)}, ${to - bend} ${middle(i)}, ${to} ${middle(i)}`}
                fill="none"
                vectorEffect="non-scaling-stroke"
                stroke={done ? 'var(--color-primary)' : 'var(--color-comparison)'}
                strokeWidth={done ? 2 : 1.5}
                strokeDasharray={done ? undefined : '4 5'}
                className="transition-[stroke] duration-500"
              />
            )
          }),
        )}
      </svg>
      {steps.map((step, i) => (
        <div
          key={step.target}
          className="absolute -translate-y-1/2"
          style={{ left: `${((depth[i]! + 0.1) / wide) * 100}%`, width: `${80 / wide}%`, top: middle(i) }}
        >
          <div className={cn('rounded-xl border bg-card p-3 shadow-sm transition-[border-color,box-shadow] duration-500', STATUS[statuses[i]!].border)}>
            <div className="flex items-center gap-2.5">
              <AgentIcon agent={step.agent_key} tile className="size-8" />
              <p className="min-w-0 text-sm leading-tight text-muted-foreground">{step.agent_name}</p>
            </div>
            <p className="mt-2 leading-snug font-semibold">{step.title}</p>
            <div className="mt-1"><StatusLine status={statuses[i]!} /></div>
          </div>
        </div>
      ))}
    </div>
  )
}

function StepList({ steps, statuses, timezone }: { steps: CollaborationStep[]; statuses: Status[]; timezone: string }) {
  return (
    <ol className="border-t">
      {steps.map((step, i) => {
        const shown = statuses[i] === step.status
        const waitsFor = step.needs.map((need) => steps[need]!.title).join(', ')
        const head = (
          <>
            <AgentIcon agent={step.agent_key} tile />
            <span className="min-w-0 flex-1">
              <span className="block font-medium">{step.agent_name}: {step.title}</span>
              <span className="block text-sm text-muted-foreground">
                {step.why}{waitsFor && ` Comes after: ${waitsFor}.`}
              </span>
              {shown && step.task?.result && <span className="mt-1 block max-w-prose">{step.task.result.summary}</span>}
              {shown && step.note && <span className="mt-1 block text-critical">{step.note}</span>}
              <span className="mt-1 flex flex-wrap items-center gap-x-3">
                <StatusLine status={statuses[i]!} time={shown ? took(step) : undefined} />
                {shown && step.started_at && (
                  <span className="text-sm text-muted-foreground">
                    {new Intl.DateTimeFormat(locale(), { timeStyle: 'medium', timeZone: timezone }).format(new Date(step.started_at))}
                  </span>
                )}
              </span>
            </span>
          </>
        )
        return (
          <li key={step.target} className="border-t first:border-t-0">
            {shown && step.task?.result ? (
              <details className="group">
                <summary className="flex list-none items-start gap-4 px-5 py-4 hover:bg-background [&::-webkit-details-marker]:hidden">
                  {head}
                  <ChevronDown className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden />
                </summary>
                <div className="border-t bg-background p-5"><TaskResult task={step.task} /></div>
              </details>
            ) : (
              <div className="flex items-start gap-4 px-5 py-4">{head}</div>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function Report({ run }: { run: Run }) {
  const report = run.report!
  return (
    <Panel title="What the agents found together" description="Put together from their results by fixed rules. No AI wrote this, and nothing has been sent.">
      <div className="grid gap-8 border-t p-5 lg:grid-cols-2">
        <section>
          <h3 className="font-semibold">Findings</h3>
          <ul className="mt-3 space-y-3">
            {report.findings.map((item) => (
              <li key={item.text} className="flex gap-3"><AgentIcon agent={item.agent_key} />{item.text}</li>
            ))}
          </ul>
        </section>
        <section>
          <h3 className="font-semibold">What to do next</h3>
          <ul className="mt-3 space-y-3">
            {report.actions.map((item) => (
              <li key={item.text} className="flex gap-3">
                <AgentIcon agent={item.agent_key} />
                <span>
                  {item.text}
                  {item.needs_approval && <span className="block text-sm font-medium text-warning-strong">Needs a person's approval</span>}
                </span>
              </li>
            ))}
          </ul>
          {report.prepared.length > 0 && (
            <p className="mt-5 rounded-lg bg-primary-soft px-4 py-3">
              {plural(report.prepared.reduce((sum, item) => sum + item.count, 0), 'item is', 'items are')} ready to send
              for approval. Open that agent's step above to review them.
            </p>
          )}
        </section>
      </div>
      {report.missing.length > 0 && (
        <p className="border-t px-5 py-3 text-critical">Missing from this report: {report.missing.join(', ')}.</p>
      )}
    </Panel>
  )
}

function RunView({ run }: { run: Run }) {
  const { timezone } = useSession().organisation
  const client = useQueryClient()
  // A replay walks through the stored order again. It is labelled, and runs nothing.
  const [replay, setReplay] = useState<number | null>(null)
  useEffect(() => {
    if (replay === null) return
    const timer = setTimeout(() => setReplay(replay >= run.steps.length ? null : replay + 1), REPLAY_MS)
    return () => clearTimeout(timer)
  }, [replay, run.steps.length])
  const retry = useMutation({
    mutationFn: () => api.retryCollaboration(run.id),
    onSuccess: (next) => client.setQueryData(['collaboration', run.id], next),
  })
  const statuses = run.steps.map((step, i): Status =>
    replay === null || i < replay ? step.status : i === replay ? 'running' : 'waiting')
  const done = statuses.filter((status) => status === 'completed').length
  const busy = run.status === 'running' || replay !== null
  return (
    <div className="space-y-6">
      <section aria-label="Agents at work" className="rounded-xl border bg-card">
        <header className="flex flex-wrap items-start justify-between gap-4 p-5">
          <div className="flex min-w-0 items-start gap-4">
            <BiziqIcon mood={busy ? 'thinking' : 'idle'} className="size-11 shrink-0 text-primary" />
            <div>
              <h2 className="text-xl font-semibold">{run.name}</h2>
              <p className="max-w-prose text-muted-foreground">{run.problem}</p>
              <p role="status" className="mt-1 text-sm font-medium">
                {replay !== null ? 'Replay of the recorded run' : RUN_STATUS[run.status]}: {done} of {run.steps.length} steps done
                <span className="font-normal text-muted-foreground">, started {formatTimestamp(run.started_at, timezone)}</span>
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {(run.status === 'partial' || run.status === 'failed') && (
              <Button disabled={retry.isPending} onClick={() => retry.mutate()}>
                <RotateCcw aria-hidden />Run unfinished steps again
              </Button>
            )}
            {run.finished_at && (
              <Button variant="outline" onClick={() => setReplay(replay === null ? 0 : null)}>
                {replay === null ? <Play aria-hidden /> : <X aria-hidden />}
                {replay === null ? 'Replay step by step' : 'Stop replay'}
              </Button>
            )}
          </div>
          {retry.error && <p role="alert" className="w-full text-critical">{retry.error.message}</p>}
        </header>
        <div className="h-1 bg-muted" aria-hidden>
          <div className="h-full bg-primary transition-[width] duration-500" style={{ width: `${(done / run.steps.length) * 100}%` }} />
        </div>
        <div className="bg-background px-2 lg:py-4"><Network steps={run.steps} statuses={statuses} /></div>
        <StepList steps={run.steps} statuses={statuses} timezone={timezone} />
      </section>
      {run.report && replay === null && <Report run={run} />}
    </div>
  )
}

function PlaybookCard({ playbook, busy, onStart }: { playbook: Playbook; busy: boolean; onStart: () => void }) {
  const agents = [...new Set(playbook.steps.map((step) => step.agent_key))]
  return (
    <li className="flex flex-col rounded-xl border bg-card p-5">
      <h3 className="text-lg font-semibold">{playbook.name}</h3>
      <p className="mt-1 mb-4 text-muted-foreground">{playbook.problem}</p>
      <div className="mt-auto flex items-center justify-between gap-3">
        <span className="flex items-center gap-1.5">
          {agents.map((agent) => <AgentIcon key={agent} agent={agent} tile className="size-7" />)}
          <span className="sr-only">{plural(agents.length, 'agent')}</span>
        </span>
        <Button size="sm" disabled={busy} onClick={onStart}><Play aria-hidden />Start</Button>
      </div>
    </li>
  )
}

export function Collaboration() {
  const { timezone } = useSession().organisation
  const client = useQueryClient()
  const [params, setParams] = useSearchParams()
  const id = Number(params.get('run')) || null
  const playbooks = useQuery({ queryKey: ['playbooks'], queryFn: api.playbooks })
  const history = useQuery({ queryKey: ['collaborations'], queryFn: api.collaborations })
  const current = useQuery({
    queryKey: ['collaboration', id],
    queryFn: () => api.collaboration(id!),
    enabled: id !== null,
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 400 : false),
  })
  const status = current.data?.status
  useEffect(() => {
    if (status && status !== 'running') {
      client.invalidateQueries({ queryKey: ['collaborations'] })
      client.invalidateQueries({ queryKey: ['agents'] })
    }
  }, [status, client])
  const start = useMutation({
    mutationFn: api.startCollaboration,
    onSuccess: (run) => {
      client.setQueryData(['collaboration', run.id], run)
      setParams({ run: String(run.id) })
    },
  })
  return (
    <div className="space-y-8">
      <header>
        <h1 className="page-title">Agent collaboration</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Give the agents one business problem. Each does its part, in an order set by what the others
          need, and you see every step as it is recorded.
        </p>
      </header>
      {playbooks.isPending ? <Skeleton className="h-44" /> : !playbooks.data ? (
        <ErrorPanel title="The problems didn't load" error={playbooks.error} onRetry={() => playbooks.refetch()} />
      ) : playbooks.data.length === 0 ? (
        <p className="max-w-prose rounded-xl border bg-card p-5">
          These use financial records, so an owner or manager has to start them. You can still run single
          tasks in the agent network.
        </p>
      ) : (
        <section aria-label="Problems to give the agents">
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {playbooks.data.map((playbook) => (
              <PlaybookCard
                key={playbook.key}
                playbook={playbook}
                busy={start.isPending || status === 'running'}
                onStart={() => start.mutate(playbook.key)}
              />
            ))}
          </ul>
          {start.error && <p role="alert" className="mt-3 text-critical">{start.error.message}</p>}
        </section>
      )}
      {id !== null && (current.data ? <RunView key={current.data.id} run={current.data} /> : current.isError ? (
        <ErrorPanel title="This run didn't load" error={current.error} onRetry={() => current.refetch()} />
      ) : <Skeleton className="h-96" />)}
      {history.data && history.data.length > 0 && (
        <Panel title="Your earlier runs">
          <ul>
            {history.data.map((run) => (
              <li key={run.id} className="border-t">
                <button
                  type="button"
                  aria-current={run.id === id || undefined}
                  onClick={() => setParams({ run: String(run.id) })}
                  className="flex w-full flex-wrap justify-between gap-x-6 px-5 py-3 text-left hover:bg-background aria-[current]:bg-primary-soft"
                >
                  <span className="font-medium">{run.name}</span>
                  <span className="text-sm text-muted-foreground">{RUN_STATUS[run.status]}, {formatTimestamp(run.started_at, timezone)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  )
}
