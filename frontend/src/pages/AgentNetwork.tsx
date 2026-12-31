import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatNumber, formatTimestamp } from '@/utils/format'

export function AgentNetwork() {
  const { organisation } = useSession()
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const names = new Map(agents.data?.map((agent) => [agent.key, agent.name]))
  return (
    <div>
      <h1 className="page-title">Agent network</h1>
      <p className="mt-1 max-w-prose text-muted-foreground">
        Nine agents work from your records using fixed rules, and ask each other for figures when a
        task needs them. BIZIQ uses an AI model to choose the agents for a question and word the answer.
      </p>
      <div className="mt-6">
        {agents.isPending ? (
          <div role="status">
            <span className="sr-only">Loading agents</span>
            <Skeleton className="h-[36rem]" />
          </div>
        ) : !agents.data ? (
          <ErrorPanel
            title="The agents didn't load"
            error={agents.error}
            onRetry={() => agents.refetch()}
          />
        ) : (
          <div className="rounded-xl border bg-card">
            <table className="block w-full md:table">
              <thead className="hidden text-left text-sm text-muted-foreground md:table-header-group">
                <tr>
                  <th className="px-4 py-3 pl-5 font-medium">Agent</th>
                  <th className="px-4 py-3 font-medium">Works with</th>
                  <th className="px-4 py-3 text-right font-medium">Tasks done</th>
                  <th className="px-4 py-3 pr-5 font-medium">Last task</th>
                </tr>
              </thead>
              <tbody className="block md:table-row-group">
                {agents.data.map((agent) => (
                  <tr
                    key={agent.key}
                    className="relative block border-t p-5 first:border-t-0 hover:bg-background md:table-row md:p-0 md:first:border-t"
                  >
                    <td className="block align-top md:table-cell md:py-4 md:pr-4 md:pl-5">
                      <div className="flex gap-4">
                        <AgentIcon agent={agent.key} tile className="size-10" />
                        <div>
                          <Link
                            to={`/agents/${agent.key}`}
                            className="font-semibold after:absolute after:inset-0"
                          >
                            {agent.name}
                          </Link>
                          <p className="max-w-[65ch] text-muted-foreground">{agent.purpose}</p>
                        </div>
                      </div>
                    </td>
                    <td className="hidden px-4 py-4 align-top md:table-cell">
                      {agent.works_with.length ? (
                        <ul className="flex gap-2 pt-1">
                          {agent.works_with.map((key) => (
                            <li key={key} title={names.get(key)} className="relative z-10">
                              <AgentIcon agent={key} />
                              <span className="sr-only">{names.get(key)}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-muted-foreground">On its own</span>
                      )}
                    </td>
                    <td className="hidden px-4 py-4 text-right align-top tabular-nums md:table-cell">
                      {formatNumber(agent.completed)}
                      {agent.failed > 0 && (
                        <span className="block text-sm text-critical">
                          {formatNumber(agent.failed)} failed
                        </span>
                      )}
                    </td>
                    <td className="block pt-1 pl-14 align-top text-sm text-muted-foreground md:table-cell md:py-4 md:pr-5 md:pl-4 md:text-base md:whitespace-nowrap">
                      {agent.last_run_at
                        ? formatTimestamp(agent.last_run_at, organisation.timezone)
                        : 'No tasks yet'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
