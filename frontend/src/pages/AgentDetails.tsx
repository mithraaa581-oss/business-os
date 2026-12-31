import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Lock } from 'lucide-react'
import { useRef } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { CapabilityForm } from '@/components/agents/CapabilityForm'
import { TaskHistory } from '@/components/agents/TaskHistory'
import { TaskResult } from '@/components/agents/TaskResult'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/services/api'
import { cn } from '@/utils/cn'

export function AgentDetails() {
  const { key = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const workspace = useRef<HTMLElement>(null)
  const agent = useQuery({ queryKey: ['agent', key], queryFn: () => api.agent(key) })
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const taskId = Number(params.get('task')) || null
  const task = useQuery({
    queryKey: ['task', taskId],
    queryFn: () => api.task(taskId!),
    enabled: taskId !== null,
    staleTime: Infinity, // finished tasks never change
  })

  if (agent.isPending) {
    return (
      <div role="status" className="space-y-6">
        <span className="sr-only">Loading agent</span>
        <Skeleton className="h-16 max-w-xl" />
        <Skeleton className="h-96" />
      </div>
    )
  }
  if (!agent.data) {
    return (
      <ErrorPanel title="This agent didn't load" error={agent.error} onRetry={() => agent.refetch()} />
    )
  }

  const { name, purpose, capabilities } = agent.data
  const selected =
    capabilities.find((item) => item.key === params.get('do') && item.allowed) ??
    capabilities.find((item) => item.allowed)
  const open = (capability: string, id?: number) => {
    setParams(id ? { do: capability, task: String(id) } : { do: capability })
    // On small screens the workspace sits below the list that was tapped.
    requestAnimationFrame(() => workspace.current?.scrollIntoView({ block: 'nearest' }))
  }
  const names = new Map(agents.data?.map((item) => [item.key, item.name]))

  return (
    <div className="space-y-6">
      <header>
        <nav aria-label="Breadcrumb" className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground">
          <Link to="/agents" className="hover:text-foreground hover:underline">
            Agent network
          </Link>
          <ChevronRight className="size-3.5" aria-hidden />
          <span aria-current="page">{name}</span>
        </nav>
        <div className="flex items-center gap-4">
          <AgentIcon agent={key} tile className="size-12 rounded-xl" />
          <div>
            <h1 className="page-title">{name}</h1>
            <p className="text-muted-foreground">{purpose}</p>
          </div>
        </div>
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <nav aria-label={`What ${name} can do`}>
          <ul className="space-y-1">
            {capabilities.map((item) => (
              <li key={item.key}>
                <button
                  type="button"
                  disabled={!item.allowed}
                  aria-current={item === selected || undefined}
                  onClick={() => open(item.key)}
                  className={cn(
                    'flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left font-medium',
                    item === selected ? 'bg-primary-soft text-primary-strong' : 'enabled:hover:bg-muted',
                    !item.allowed && 'font-normal text-muted-foreground',
                  )}
                >
                  {item.title}
                  {!item.allowed && (
                    <span title="Your role doesn't include this">
                      <Lock className="size-4" aria-label="Your role doesn't include this" />
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <div className="min-w-0 space-y-6">
          {selected ? (
            <section
              ref={workspace}
              aria-labelledby="capability"
              className="scroll-mt-20 rounded-xl border bg-card"
            >
              <div className="p-5 sm:p-6">
                <h2 id="capability" className="text-lg font-semibold">
                  {selected.title}
                </h2>
                <p className="mt-0.5 mb-5 max-w-prose text-muted-foreground">{selected.description}</p>
                {selected.asks.length > 0 && (
                  <ul aria-label="Agents it asks" className="mb-5 flex flex-wrap gap-x-5 gap-y-2">
                    {selected.asks.map((other) => (
                      <li key={other} className="flex items-center gap-2">
                        <AgentIcon agent={other} />
                        {names.get(other)}
                      </li>
                    ))}
                  </ul>
                )}
                <CapabilityForm
                  key={`${key}.${selected.key}`}
                  agent={key}
                  capability={selected}
                  onDone={(done) => open(done.capability, done.id)}
                />
              </div>
              {taskId !== null && (
                <div data-guide="result" className="border-t p-5 sm:p-6" aria-live="polite">
                  {task.data ? (
                    <TaskResult key={task.data.id} task={task.data} />
                  ) : task.isError ? (
                    <ErrorPanel
                      title="This result didn't load"
                      error={task.error}
                      onRetry={() => task.refetch()}
                    />
                  ) : (
                    <Skeleton className="h-48" />
                  )}
                </div>
              )}
            </section>
          ) : (
            <p className="rounded-xl border bg-card p-6">
              Your role doesn't include this agent's work.
            </p>
          )}
          <TaskHistory agent={key} current={taskId} onOpen={(item) => open(item.capability, item.id)} />
        </div>
      </div>
    </div>
  )
}
