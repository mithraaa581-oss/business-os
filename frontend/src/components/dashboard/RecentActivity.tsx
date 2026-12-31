import { useQuery } from '@tanstack/react-query'
import { Bot, Trash2, UserRound, Workflow } from 'lucide-react'
import { useState } from 'react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatWhen } from '@/utils/format'

const ICONS: Record<string, typeof Bot> = { user: UserRound, agent: Bot, system: Workflow }

/**
 * Clearing empties this list for one person on this browser. The entries stay in the audit log,
 * which nobody can delete from, because it records who approved what.
 */
export function RecentActivity({ timeZone }: { timeZone: string }) {
  const activity = useQuery({ queryKey: ['activity'], queryFn: () => api.activity(6) })
  const store = `business-os-activity-cleared:${useSession().email}`
  const [cleared, setCleared] = useState(() => Number(localStorage.getItem(store)) || 0)
  const clearTo = (id: number) => {
    if (id) localStorage.setItem(store, String(id))
    else localStorage.removeItem(store)
    setCleared(id)
  }
  if (activity.isError) {
    return (
      <ErrorPanel
        title="Recent activity didn't load"
        error={activity.error}
        onRetry={() => activity.refetch()}
      />
    )
  }
  const items = activity.data?.items.filter((entry) => entry.id > cleared) ?? []
  return (
    <Panel
      title="Recent activity"
      action={
        items.length > 0 ? (
          <Button variant="ghost" size="sm" onClick={() => clearTo(items[0]?.id ?? 0)}>
            <Trash2 aria-hidden />
            Clear
          </Button>
        ) : cleared > 0 ? (
          <Button variant="ghost" size="sm" onClick={() => clearTo(0)}>
            Show earlier activity
          </Button>
        ) : undefined
      }
    >
      {activity.isPending ? (
        <div className="px-5 pb-5">
          <Skeleton className="h-24" />
        </div>
      ) : items.length === 0 ? (
        <p className="px-5 pb-5 text-muted-foreground">{cleared > 0
            ? 'Cleared from your view. The permanent record is kept, and new activity appears here.'
            : 'Nothing yet. What people and agents do appears here.'}
        </p>
      ) : (
        <ul>
          {items.map((entry) => {
            const Icon = ICONS[entry.actor_type] ?? Workflow
            return (
              <li key={entry.id} className="flex items-start gap-3 border-t px-5 py-3">
                <Icon className="mt-0.5 size-4.5 shrink-0 text-muted-foreground" aria-hidden />
                <div className="flex min-w-0 flex-1 flex-wrap justify-between gap-x-6">
                  <span>{entry.summary}</span>
                  <time dateTime={entry.created_at} className="text-sm text-muted-foreground">
                    {formatWhen(entry.created_at, timeZone)}
                  </time>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}
