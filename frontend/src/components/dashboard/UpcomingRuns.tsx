import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { Panel } from '@/components/shared/Panel'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatWhen } from '@/utils/format'

/** The next few scheduled workflows. Left out if they can't be loaded, as Workflows shows them. */
export function UpcomingRuns() {
  const { timezone } = useSession().organisation
  const workflows = useQuery({ queryKey: ['workflows'], queryFn: api.workflows, refetchInterval: 60_000 })
  if (!workflows.data) return null
  const next = workflows.data
    .filter((workflow) => workflow.next_run_at)
    .sort((a, b) => a.next_run_at!.localeCompare(b.next_run_at!))
    .slice(0, 3)
  return (
    <Panel title="Next workflows">
      {next.length ? (
        <ul>
          {next.map((workflow) => (
            <li key={workflow.id} className="border-t">
              <Link to={`/workflows/${workflow.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-background">
                <AgentIcon agent={workflow.steps[0]?.agent_key ?? ''} />
                <span className="min-w-0 flex-1 truncate font-medium">{workflow.name}</span>
                <span className="text-sm whitespace-nowrap text-muted-foreground">
                  {formatWhen(workflow.next_run_at!, timezone)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-5 pb-5 text-muted-foreground">
          Nothing is scheduled.{' '}
          <Link to="/workflows" className="font-medium text-primary-strong hover:underline">
            Set up a workflow
          </Link>{' '}
          to have agents check things for you.
        </p>
      )}
    </Panel>
  )
}
