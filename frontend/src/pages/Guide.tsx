import { useQuery } from '@tanstack/react-query'
import { Check, ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { AGENT_HELP, GUIDES } from '@/components/guide/guides'
import { useGuide } from '@/components/guide/GuideProvider'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button, buttonVariants } from '@/components/ui/button'
import { useAttention } from '@/hooks/useAttention'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { GuideProgress } from '@/types/api'
import { cn } from '@/utils/cn'
import { plural } from '@/utils/format'

const SETUP: { key: keyof GuideProgress; label: string; why: string; guide: string }[] = [
  { key: 'suppliers', label: 'Add your suppliers', why: 'So agents know who to order from.', guide: 'import' },
  { key: 'stock', label: 'Add your stock', why: 'So you are warned before something runs out.', guide: 'add-stock' },
  { key: 'customers', label: 'Add your customers', why: 'So invoices and complaints have an owner.', guide: 'import' },
  { key: 'invoices', label: 'Add your invoices', why: 'So late payments and cash flow show up.', guide: 'import' },
  { key: 'task', label: 'Give an agent its first task', why: 'So you see what your records can tell you.', guide: 'late-payments' },
  { key: 'approval', label: 'Decide on something an agent prepared', why: 'So you see how orders and messages go out.', guide: 'reorder' },
  { key: 'autopilot', label: 'Turn on Autopilot', why: 'So problems are looked into without asking.', guide: 'autopilot' },
]

export function Guide() {
  const { permissions } = useSession()
  const { start } = useGuide()
  const attention = useAttention()
  const progress = useQuery({ queryKey: ['guide'], queryFn: api.guide })
  const allowed = (id: string) =>
    GUIDES.find((guide) => guide.id === id)!.needs.every((need) => permissions.includes(need))
  const setup = SETUP.filter((item) => allowed(item.guide))
  const done = setup.filter((item) => progress.data?.[item.key]).length
  const next = progress.data && setup.find((item) => !progress.data[item.key])
  const alert = attention.alerts[0]
  // Records come first, because nothing else works without them. After that, whatever is most urgent.
  const missingRecords = next && ['suppliers', 'stock', 'customers', 'invoices'].includes(next.key)

  const suggestion = missingRecords ? (
    <>
      <h2 className="text-lg font-semibold">I suggest: {next.label.toLowerCase()}</h2>
      <p className="mt-0.5">{next.why}</p>
      <Button className="mt-4" onClick={() => start(next.guide)}>Show me how</Button>
    </>
  ) : attention.waiting > 0 ? (
    <>
      <h2 className="text-lg font-semibold">I suggest: clear your approvals</h2>
      <p className="mt-0.5">{plural(attention.waiting, 'item')} can't move on without you.</p>
      <Link to="/approvals" className={cn(buttonVariants(), 'mt-4')}>Open Approvals</Link>
    </>
  ) : alert ? (
    <>
      <h2 className="text-lg font-semibold">I suggest: look at this first</h2>
      <p className="mt-0.5">{alert.title}. {alert.next_step}</p>
      <Link to={`/agents/${alert.agent_key}`} className={cn(buttonVariants(), 'mt-4')}>Open the agent</Link>
    </>
  ) : next ? (
    <>
      <h2 className="text-lg font-semibold">I suggest: {next.label.toLowerCase()}</h2>
      <p className="mt-0.5">{next.why}</p>
      <Button className="mt-4" onClick={() => start(next.guide)}>Show me how</Button>
    </>
  ) : (
    <>
      <h2 className="text-lg font-semibold">What would you like to do?</h2>
      <p className="mt-0.5">Pick a job below, or let me show you around.</p>
      <Button className="mt-4" onClick={() => start('tour')}>Show me around</Button>
    </>
  )

  return (
    <div className="max-w-6xl space-y-8">
      <header>
        <h1 className="page-title">Guide</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Pick a job and BIZIQ walks you through it on the real screens, one step at a time.
        </p>
      </header>

      <section aria-label="Suggested next step" aria-live="polite" className="flex gap-5 rounded-xl bg-primary-soft p-5 sm:p-6">
        <BiziqIcon follow className="size-14 text-primary" />
        <div className="max-w-prose">{suggestion}</div>
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Panel title="Show me how to">
          <ul>
            {GUIDES.filter((guide) => allowed(guide.id)).map((guide) => (
              <li key={guide.id} className="border-t">
                <button
                  type="button"
                  onClick={() => start(guide.id)}
                  className="flex w-full items-center gap-4 px-5 py-3 text-left hover:bg-background"
                >
                  {guide.agent ? (
                    <AgentIcon agent={guide.agent} tile className="size-10" />
                  ) : (
                    <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary-soft">
                      <BiziqIcon className="size-6 text-primary" />
                    </span>
                  )}
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{guide.title}</span>
                    <span className="block text-muted-foreground">{guide.summary}</span>
                  </span>
                  <span className="hidden text-sm text-muted-foreground sm:inline">{plural(guide.steps.length, 'step')}</span>
                  <ChevronRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        {progress.isError && !progress.data ? (
          <ErrorPanel title="Your progress didn't load" error={progress.error} onRetry={() => progress.refetch()} />
        ) : (
          setup.length > 0 && progress.data && (
            <Panel title="Getting set up" description={`${done} of ${setup.length} done`}>
              <ul className="border-t py-2">
                {setup.map((item) => {
                  const finished = progress.data[item.key]
                  return (
                    <li key={item.key}>
                      <button
                        type="button"
                        onClick={() => start(item.guide)}
                        className="flex w-full items-start gap-3 px-5 py-2 text-left hover:bg-background"
                      >
                        <span
                          className={cn(
                            'mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border',
                            finished ? 'border-success bg-success text-white' : 'border-input',
                          )}
                        >
                          {finished && <Check className="size-3" strokeWidth={3} aria-hidden />}
                        </span>
                        <span>
                          <span className={cn('block font-medium', finished && 'text-muted-foreground')}>
                            {item.label}
                            <span className="sr-only">{finished ? ', done' : ', not done'}</span>
                          </span>
                          {!finished && <span className="block text-sm text-muted-foreground">{item.why}</span>}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </Panel>
          )
        )}
      </div>

      <section aria-labelledby="who">
        <h2 id="who" className="text-lg font-semibold">Which agent do I ask?</h2>
        <ul className="mt-4 grid gap-x-10 gap-y-6 sm:grid-cols-2">
          {AGENT_HELP.map((agent) => (
            <li key={agent.key} className="flex gap-4">
              <AgentIcon agent={agent.key} tile className="size-10" />
              <div>
                <p className="font-medium">“{agent.when}”</p>
                <Link
                  to={`/agents/${agent.key}?do=${agent.task}`}
                  className="font-medium text-primary-strong hover:underline"
                >
                  {agent.label}
                </Link>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
