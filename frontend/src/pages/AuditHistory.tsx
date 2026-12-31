import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Bot, Server, ShieldAlert, ShieldCheck, UserRound } from 'lucide-react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatNumber, formatTimestamp } from '@/utils/format'

const ACTOR = {
  user: { icon: UserRound, label: 'Person' },
  agent: { icon: Bot, label: 'Agent' },
  system: { icon: Server, label: 'System' },
}

const useIntegrity = () => useQuery({ queryKey: ['audit-integrity'], queryFn: api.auditIntegrity, staleTime: 0 })

function Integrity() {
  const check = useIntegrity()
  if (check.isError) return <ErrorPanel title="The history couldn't be checked" error={check.error} onRetry={() => check.refetch()} />
  const { data } = check
  const Icon = data && !data.intact ? ShieldAlert : ShieldCheck
  return (
    <section aria-label="Integrity" className="flex flex-wrap items-center gap-4 rounded-xl border bg-card p-5">
      <Icon aria-hidden className={`size-8 shrink-0 ${!data ? 'text-muted-foreground' : data.intact ? 'text-success' : 'text-critical'}`} />
      <div className="min-w-0 flex-1 basis-64" role="status">
        <p className="font-semibold">
          {!data ? 'Checking every entry…' : data.intact
            ? `All ${formatNumber(data.entries)} entries fit together`
            : `Something was changed or removed at entry ${data.first_problem}`}
        </p>
        <p className="max-w-prose text-sm text-muted-foreground">
          The database refuses edits to this history. Each entry also carries a code worked out from the
          one before it, so a changed or missing entry in between shows up here.
        </p>
      </div>
      <Button variant="outline" size="sm" disabled={check.isFetching} onClick={() => check.refetch()}>
        {check.isFetching ? 'Checking…' : 'Check again'}
      </Button>
    </section>
  )
}

export function AuditHistory() {
  // Numbers are shared by every organisation, so they skip. Show them only to find a problem.
  const problem = useIntegrity().data?.intact === false
  const { timezone } = useSession().organisation
  const pages = useInfiniteQuery({
    queryKey: ['audit'],
    queryFn: ({ pageParam }) => api.audit(pageParam),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next_before,
  })
  const items = pages.data?.pages.flatMap((page) => page.items) ?? []
  return (
    <div className="max-w-4xl space-y-6">
      <header>
        <h1 className="page-title">Audit history</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">Who did what, and when. People, agents and the system are all recorded.</p>
      </header>
      <Integrity />
      {pages.isPending ? <Skeleton className="h-96" /> : pages.isError && !pages.data ? (
        <ErrorPanel title="The history didn't load" error={pages.error} onRetry={() => pages.refetch()} />
      ) : (
        <ol className="overflow-hidden rounded-xl border bg-card">
          {items.map((item) => {
            const { icon: Icon, label } = ACTOR[item.actor_type as keyof typeof ACTOR] ?? ACTOR.system
            return (
              <li key={item.id} className="flex items-start gap-4 border-t px-5 py-3.5 first:border-t-0">
                <Icon className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="font-medium break-words">{item.summary}</p>
                  <p className="text-sm text-muted-foreground">
                    {label === item.actor_name ? label : `${label}: ${item.actor_name}`}. {formatTimestamp(item.created_at, timezone)}
                  </p>
                </div>
                {problem && <span className="text-sm text-muted-foreground tabular-nums">Entry {item.id}</span>}
              </li>
            )
          })}
        </ol>
      )}
      {pages.hasNextPage && (
        <Button variant="outline" disabled={pages.isFetchingNextPage} onClick={() => pages.fetchNextPage()}>
          {pages.isFetchingNextPage ? 'Loading…' : 'Show older entries'}
        </Button>
      )}
    </div>
  )
}
