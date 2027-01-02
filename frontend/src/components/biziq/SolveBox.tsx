import { useQuery } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { useId, useState } from 'react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { Button } from '@/components/ui/button'
import { t } from '@/i18n/translate'
import { useAskBiziq } from '@/hooks/useAskBiziq'
import { useOpenDemo } from '@/hooks/useSession'
import { api } from '@/services/api'
import { BiziqIcon } from './BiziqIcon'
import { DISCLOSURE } from './disclosure'
import { EmailProblem } from './EmailProblem'
import { PhotoInput } from './PhotoInput'
import { VoiceInput } from './VoiceInput'

const EXAMPLES = [
  'My supplier is late and customers are complaining',
  'Customers owe us money and cash is getting tight',
  'Sales are falling and I need to know what to do first',
]

/** The nine agents, so it is plain who gets the problem. */
function Team() {
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  if (!agents.data) return null
  return (
    <div className="hidden w-64 shrink-0 border-l pl-8 xl:block">
      <p className="text-sm font-medium">The agents who can work on it</p>
      <ul className="mt-3 space-y-1.5">
        {agents.data.map((agent) => (
          <li key={agent.key} className="flex items-center gap-2.5 text-sm">
            <AgentIcon agent={agent.key} tile className="size-7" />
            {agent.name}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Describe a problem, and the agents start on it. What they prepare waits on Approvals. */
export function SolveBox({ hasRecords }: { hasRecords: boolean }) {
  const id = useId()
  const [problem, setProblem] = useState('')
  const status = useQuery({
    queryKey: ['ai-status'],
    queryFn: api.aiStatus,
    refetchInterval: (query) => (query.state.data?.state === 'error' ? 10_000 : false),
  })
  const ask = useAskBiziq()
  const openDemo = useOpenDemo()
  const offline = status.data && !status.data.can_solve
  return (
    <section aria-labelledby={`${id}-title`} className="flex gap-8 rounded-xl border bg-card p-5 shadow-[0_12px_36px_rgb(23_43_70/0.08)] sm:p-7">
      <div className="min-w-0 flex-1">
      <div className="flex items-start gap-4">
        <BiziqIcon follow mood={ask.isPending ? 'thinking' : 'idle'} className="size-12 text-primary" />
        <div className="min-w-0">
          <h2 id={`${id}-title`} className="font-display text-[1.75rem] leading-tight font-semibold">
            <label htmlFor={id}>What problem are you facing today?</label>
          </h2>
          <p className="mt-1 max-w-prose text-muted-foreground">
            {hasRecords
              ? 'Describe it in your own words. The agents look into it and get a solution ready. Nothing goes out until you approve it.'
              : "Describe it in your own words. You have no records yet, so BIZIQ picks the agents, suggests a first step and says which records they need to do the work."}
          </p>
        </div>
      </div>
      <form
        className="mt-5"
        onSubmit={(event) => {
          event.preventDefault()
          if (!ask.isPending) ask.mutate({ question: problem, solve: true })
        }}
      >
        <textarea
          id={id}
          rows={3}
          required
          minLength={3}
          maxLength={2000}
          value={problem}
          onChange={(event) => setProblem(event.target.value)}
          aria-describedby={`${id}-note`}
          placeholder="For example: my supplier is late and customers are complaining"
          className="block w-full resize-y rounded-md border border-input bg-card px-3 py-2.5 text-[1rem]"
        />
        <VoiceInput
          disabled={ask.isPending}
          onHeard={(text) => setProblem((typed) => [typed.trim(), text].filter(Boolean).join(' ').slice(0, 2000))}
        />
        <ul aria-label="Example problems" className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button
                type="button"
                onClick={() => setProblem(t(example))}
                className="rounded-md border px-3 py-1.5 text-left text-sm hover:bg-muted"
              >
                {example}
              </button>
            </li>
          ))}
        </ul>
        <PhotoInput
          disabled={offline || ask.isPending}
          onRead={(text) => setProblem((typed) => [typed.trim(), text].filter(Boolean).join('\n\n').slice(0, 2000))}
        />
        <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3">
          <Button type="submit" disabled={ask.isPending || offline}>
            {ask.isPending ? 'Starting…' : 'Put the agents to work'}
            <ArrowRight aria-hidden />
          </Button>
          <p id={`${id}-note`} className="min-w-0 flex-1 basis-72 text-sm text-muted-foreground">
            {offline ? (
              <>
                The AI model isn't available right now.{' '}
                <Link to="/assistant" className="font-medium text-primary-strong hover:underline">See why</Link>
              </>
            ) : (
              status.data && (
                <>
                  {status.data.state === 'error' &&
                    'The AI model may be slow to answer. If it fails, simple rules choose the agents. '}
                  {DISCLOSURE[status.data.provider]}
                </>
              )
            )}
          </p>
        </div>
        {ask.error && <p role="alert" className="mt-3 text-critical">{ask.error.message}</p>}
      </form>
      <EmailProblem problem={problem} />
      {!hasRecords && (
        <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-5">
          <p>Want to see the agents do the whole job now? Try it with made-up records.</p>
          <Button variant="outline" disabled={openDemo.isPending} onClick={() => openDemo.mutate('/')}>
            {openDemo.isPending ? 'Opening the demo shop…' : 'Open the demo shop'}
          </Button>
          {openDemo.error && <p role="alert" className="text-critical">{openDemo.error.message}</p>}
        </div>
      )}
      </div>
      <Team />
    </section>
  )
}
