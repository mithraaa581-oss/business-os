import { AgentIcon } from '@/components/shared/AgentIcon'
import { cn } from '@/utils/cn'

/** The agents a workflow passes through, in order. Decorative: the steps are named nearby. */
export function AgentChain({ agents, className }: { agents: string[]; className?: string }) {
  return (
    <div aria-hidden className={cn('flex items-center', className)}>
      {agents.map((agent, i) => (
        <span key={i} className="flex min-w-0 items-center">
          {i > 0 && <span className="h-0.5 w-4 shrink bg-border" />}
          <AgentIcon agent={agent} tile className="size-9" />
        </span>
      ))}
    </div>
  )
}

export const agentOf = (target: string) => target.split('.', 1).join()
