import { useInfiniteQuery } from '@tanstack/react-query'
import { CircleAlert } from 'lucide-react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { TaskSummary } from '@/types/api'
import { formatTimestamp } from '@/utils/format'

export function TaskHistory({
  agent,
  current,
  onOpen,
}: {
  agent: string
  current: number | null
  onOpen: (task: TaskSummary) => void
}) {
  const { timezone } = useSession().organisation
  const tasks = useInfiniteQuery({
    queryKey: ['tasks', agent],
    queryFn: ({ pageParam }) => api.tasks(agent, pageParam),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next_before,
  })
  if (tasks.isError && !tasks.data) {
    return (
      <ErrorPanel title="Earlier tasks didn't load" error={tasks.error} onRetry={() => tasks.refetch()} />
    )
  }
  const items = tasks.data?.pages.flatMap((page) => page.items)
  return (
    <Panel title="Earlier tasks">
      {!items ? (
        <div className="px-5 pb-5">
          <Skeleton className="h-24" />
        </div>
      ) : items.length === 0 ? (
        <p className="px-5 pb-5 text-muted-foreground">
          Nothing yet. Each task you run is kept here with its result.
        </p>
      ) : (
        <ul>
          {items.map((task) => (
            <li key={task.id} className="border-t">
              <button
                type="button"
                aria-current={task.id === current || undefined}
                onClick={() => onOpen(task)}
                className="grid w-full gap-x-6 gap-y-0.5 px-5 py-3 text-left hover:bg-background aria-[current]:bg-primary-soft sm:grid-cols-[1fr_auto]"
              >
                <span className="font-medium">{task.title}</span>
                <span className="text-sm text-muted-foreground">
                  {task.requested_by}, {formatTimestamp(task.created_at, timezone)}
                </span>
                <span className="flex items-center gap-1.5 text-muted-foreground sm:col-span-2">
                  {task.status === 'failed' && (
                    <CircleAlert className="size-4 shrink-0 text-critical" aria-label="Failed" />
                  )}
                  {task.summary}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {tasks.hasNextPage && (
        <div className="border-t px-5 py-3">
          <Button
            variant="link"
            size="inline"
            disabled={tasks.isFetchingNextPage}
            onClick={() => tasks.fetchNextPage()}
          >
            {tasks.isFetchingNextPage ? 'Loading…' : 'Show older tasks'}
          </Button>
        </div>
      )}
    </Panel>
  )
}
