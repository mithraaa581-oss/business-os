import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/services/api'
import type { Alert } from '@/types/api'
import { plural } from '@/utils/format'

export function AgentRoster({ alerts }: { alerts: Alert[] }) {
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  if (agents.isError && !agents.data) {
    return (
      <ErrorPanel title="Agents didn't load" error={agents.error} onRetry={() => agents.refetch()} />
    )
  }
  return (
    <Panel title="Agents" description="Open an agent to give it a task">
      <ul>
        {!agents.data &&
          Array.from({ length: 9 }, (_, i) => (
            <li key={i} className="border-t px-5 py-3">
              <Skeleton className="h-6" />
            </li>
          ))}
        {agents.data?.map((agent) => {
          const count = alerts.filter((alert) => alert.agent_key === agent.key).length
          return (
            <li key={agent.key} className="border-t last:[&>a]:rounded-b-xl">
              <Link
                to={`/agents/${agent.key}`}
                className="flex items-center gap-3 px-5 py-3 hover:bg-background"
              >
                <AgentIcon agent={agent.key} />
                <span className="min-w-0 flex-1 font-medium">{agent.name}</span>
                {count > 0 && (
                  <span className="shrink-0 text-sm text-muted-foreground">
                    {plural(count, 'item')}
                  </span>
                )}
              </Link>
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}
