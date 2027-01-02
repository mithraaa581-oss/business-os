import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, CircleAlert, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { TaskResult } from '@/components/agents/TaskResult'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { DISCLOSURE } from '@/components/biziq/disclosure'
import { AgentPlan, PreparedForYou, ReplyStatus } from '@/components/biziq/Solution'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Listen } from '@/components/shared/Listen'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { TextAreaField } from '@/components/ui/field'
import { Skeleton } from '@/components/ui/skeleton'
import { t } from '@/i18n/translate'
import { useAskBiziq } from '@/hooks/useAskBiziq'
import { useEmailWatch } from '@/hooks/useEmailWatch'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { AiStatus, AssistantRequest } from '@/types/api'
import { formatTimestamp } from '@/utils/format'
import { spokenPart } from '@/utils/speak'

const EXAMPLES = [
  'What should I prioritise today?',
  'Which products need restocking, and can we afford it?',
  'Which customers are buying less, and do they owe us money?',
  'Why has my business health score changed?',
  'How do I add a stock item?',
]

function NotConnected({ status, onCheck, checking }: {
  status: AiStatus
  onCheck: () => void
  checking: boolean
}) {
  return (
    <section className="rounded-xl border bg-card p-5 sm:p-6">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <CircleAlert className="size-5 shrink-0 text-critical" aria-hidden />
        {status.state === 'not_configured'
          ? "The AI model isn't connected yet"
          : `${status.provider} can't be used right now`}
      </h2>
      <p className="mt-1 max-w-prose text-muted-foreground">
        {status.state === 'not_configured'
          ? 'BIZIQ needs a Gemini or Claude API key before it can answer. The nine agents work without it.'
          : status.message}
      </p>
      {status.state === 'not_configured' && (
        <ol className="mt-4 max-w-prose list-decimal space-y-2 pl-5">
          <li>
            Create one key, in{' '}
            <a
              href="https://aistudio.google.com/apikey"
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-primary-strong hover:underline"
            >
              Google AI Studio
            </a>{' '}
            for Gemini or the{' '}
            <a
              href="https://platform.claude.com/keys/api-keys"
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-primary-strong hover:underline"
            >
              Claude Console
            </a>{' '}
            for Claude.
          </li>
          <li>
            Open <code>backend/.env</code> and paste it after <code>GEMINI_API_KEY=</code> or{' '}
            <code>ANTHROPIC_API_KEY=</code>. Keep it only in that file.
          </li>
          <li>Save the file, then check the connection. No restart is needed.</li>
        </ol>
      )}
      <Button className="mt-5" disabled={checking} onClick={onCheck}>
        {checking ? 'Checking…' : 'Check connection'}
      </Button>
    </section>
  )
}

const PARTS = {
  Finding: 'What BIZIQ found',
  Evidence: 'Evidence',
  Problem: 'The problem',
  Action: 'What to do first',
  Impact: 'What to expect',
  Approval: 'Approval needed',
} as const
type Part = keyof typeof PARTS

/** The labelled parts of an answer, or null when it is plain text. */
function parts(answer: string) {
  const found: { part: Part; lines: string[] }[] = []
  for (const line of answer.split('\n')) {
    const label = /^\W*(Finding|Evidence|Problem|Action|Impact|Approval)\W*:\W*?\s*(.*)$/.exec(line)
    if (label) found.push({ part: label[1] as Part, lines: label[2] ? [label[2]] : [] })
    else if (!line.trim()) continue
    else if (found.length) found.at(-1)!.lines.push(line.trim())
    else return null
  }
  // The model sometimes leaves out the Evidence label and lists the facts straight after the finding.
  const first = found[0]
  if (first?.part === 'Finding' && !found.some((item) => item.part === 'Evidence')) {
    const facts = first.lines.filter((line) => line.startsWith('- '))
    if (facts.length && facts.length < first.lines.length) {
      first.lines = first.lines.filter((line) => !line.startsWith('- '))
      found.splice(1, 0, { part: 'Evidence', lines: facts })
    }
  }
  return found.length > 1 ? found : null
}

function Answer({ text }: { text: string }) {
  const found = parts(text)
  if (!found) return <p translate="no" className="mt-3 max-w-prose leading-relaxed break-words whitespace-pre-wrap">{text}</p>
  return (
    <dl className="mt-4 max-w-3xl space-y-4">
      {found.map(({ part, lines }, i) => {
        const bullets = lines.length > 0 && lines.every((line) => line.startsWith('- '))
        return (
          <div key={i} className={part === 'Action' ? 'rounded-lg bg-primary-soft px-4 py-3' : undefined}>
            <dt className="text-sm font-semibold text-muted-foreground">{PARTS[part]}</dt>
            <dd translate="no" className={part === 'Finding' ? 'mt-0.5 text-lg leading-snug font-semibold' : 'mt-0.5 leading-relaxed break-words'}>
              {bullets ? (
                <ul className="list-disc space-y-1 pl-5">{lines.map((line) => <li key={line}>{line.slice(2)}</li>)}</ul>
              ) : (
                lines.map((line) => <p key={line}>{line}</p>)
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/** Where BIZIQ is: the question is in, agents are working, or the answer is ready. */
function Stages({ request }: { request: AssistantRequest }) {
  const { reply } = request
  const stages = reply ? ['Email arrived', 'Agents at work', 'Your approval', 'Reply sent']
    : request.solve ? ['Problem', 'Agents at work', 'Ready for you'] : ['Ask', 'Investigate', 'Recommend']
  const at = request.status === 'running' ? 1
    : reply ? { working: 2, waiting: 2, sent: 4, failed: 3 }[reply]
      : request.status === 'completed' ? 3 : 1
  const active = request.status === 'running' || reply === 'waiting'
  return (
    <ol className="mb-4 flex flex-wrap gap-2 text-sm">
      {stages.map((stage, i) => (
        <li
          key={stage}
          aria-current={i === at ? 'step' : undefined}
          className={
            i < at ? 'rounded-full bg-primary-soft px-3 py-1 font-medium text-primary-strong'
              : i === at && active ? 'rounded-full bg-primary px-3 py-1 font-medium text-white'
                : 'rounded-full bg-muted px-3 py-1 text-muted-foreground'
          }
        >
          {stage}
        </li>
      ))}
    </ol>
  )
}

const NEXT = ['Why is that happening?', 'Which one should I do first?', 'What happens if I wait a week?']

function FollowUp({ request }: { request: AssistantRequest }) {
  const [question, setQuestion] = useState('')
  const ask = useAskBiziq(() => setQuestion(''))
  const send = (text: string) => {
    if (!ask.isPending) ask.mutate({ question: text, follows_id: request.id })
  }
  return (
    <form
      className="border-t p-5 sm:px-6"
      onSubmit={(event) => {
        event.preventDefault()
        send(question)
      }}
    >
      <label htmlFor="follow-up" className="font-semibold">Ask a follow-up</label>
      <div className="mt-2 flex gap-2">
        <input
          id="follow-up"
          required
          minLength={2}
          maxLength={2000}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="BIZIQ remembers this conversation"
          className="h-10 min-w-0 flex-1 rounded-md border border-input bg-card px-3 text-[1rem] sm:text-base"
        />
        <Button type="submit" disabled={ask.isPending}>{ask.isPending ? 'Sending…' : 'Ask'}</Button>
      </div>
      <ul aria-label="Suggested follow-ups" className="mt-3 flex flex-wrap gap-2">
        {NEXT.map((text) => (
          <li key={text}>
            <button type="button" disabled={ask.isPending} onClick={() => send(t(text))} className="rounded-md border px-3 py-1.5 text-sm hover:bg-muted">
              {text}
            </button>
          </li>
        ))}
      </ul>
      {ask.error && <p role="alert" className="mt-2 text-critical">{ask.error.message}</p>}
    </form>
  )
}

/** Sends a question that failed once more, as part of the same conversation. */
function AskAgain({ request }: { request: AssistantRequest }) {
  const ask = useAskBiziq()
  return (
    <div className="mt-3 space-y-3">
      <p className="max-w-prose text-muted-foreground">
        {request.tasks.some((task) => task.result)
          ? 'BIZIQ has no answer to show, but agents finished some of the work. Their results are below.'
          : 'No answer was made up, and nothing was changed.'}
      </p>
      <Button
        disabled={ask.isPending}
        onClick={() => ask.mutate({ question: request.question, follows_id: request.earlier.at(-1)?.id, solve: request.solve })}
      >
        {ask.isPending ? 'Sending…' : request.solve ? 'Try again' : 'Ask again'}
      </Button>
      {ask.error && <p role="alert" className="text-critical">{ask.error.message}</p>}
    </div>
  )
}

function Conversation({ request }: { request: AssistantRequest }) {
  const running = request.status === 'running'
  return (
    <article className="rounded-xl border bg-card">
      <div className="p-5 sm:p-6" aria-live="polite">
        <Stages request={request} />
        {request.earlier.length > 0 && (
          <p className="mb-1 text-sm text-muted-foreground">
            Follows{' '}
            {request.earlier.map((item, i) => (
              <span key={item.id}>
                {i > 0 && ', then '}
                <Link to={`/assistant?question=${item.id}`} className="font-medium text-primary-strong hover:underline" translate="no">
                  {item.question.length > 60 ? `${item.question.slice(0, 60)}…` : item.question}
                </Link>
              </span>
            ))}
          </p>
        )}
        <h2 translate="no" className="max-w-prose text-lg font-semibold whitespace-pre-wrap">{request.question}</h2>
        {running && (
          <p role="status" className="mt-3 text-muted-foreground">
            {request.solve && !request.plan.length
              ? 'BIZIQ is choosing which agents to put on this…'
              : request.tasks.length ? 'Working through the results…' : 'Choosing which agents to ask…'}
          </p>
        )}
        {request.solve && <AgentPlan request={request} />}
        {request.answer && <Answer text={request.answer} />}
        {request.answer && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Listen id={`answer-${request.id}`} text={spokenPart(request.answer)} label="Listen to the answer" />
          </div>
        )}
        {request.solve && <PreparedForYou request={request} />}
        {request.reply && <ReplyStatus request={request} />}
        {request.error && <p className="mt-3 text-critical">{request.error}</p>}
        {request.status === 'failed' && <AskAgain request={request} />}
        {request.answer && (
          <p className="mt-4 text-sm text-muted-foreground">
            {!request.model
              ? 'Put together by simple rules, without AI, from the agent results below.'
              : request.tasks.length
              ? `Written by ${request.model} from the agent results below. Check them before you act.`
              : `Written by ${request.model}. No agent was asked, so this isn't based on your records.`}
          </p>
        )}
      </div>
      {request.tasks.length > 0 && (
        <section className="border-t">
          <h3 className="px-5 pt-4 pb-2 font-semibold sm:px-6">Agents that worked on this</h3>
          <ul>
            {request.tasks.map((task) => (
              <li key={task.id} className="border-t first:border-t-0">
                <details className="group/task">
                  <summary className="flex list-none items-start gap-4 px-5 py-3 hover:bg-background sm:px-6 [&::-webkit-details-marker]:hidden">
                    <AgentIcon agent={task.agent_key} tile />
                    <span className="min-w-0 flex-1">
                      <span className="block font-medium">
                        {task.agent_name}: {task.title}
                      </span>
                      <span className={task.error ? 'text-critical' : 'text-muted-foreground'}>
                        {task.error ?? task.result?.summary}
                      </span>
                    </span>
                    <ChevronDown
                      aria-hidden
                      className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-open/task:rotate-180"
                    />
                  </summary>
                  <div className="border-t bg-background p-5 sm:p-6">
                    <TaskResult task={task} />
                  </div>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {request.status === 'completed' && <FollowUp request={request} />}
    </article>
  )
}

/** Asks once more, because cleared questions can't be brought back. */
function ClearHistory({ disabled, onCleared }: { disabled: boolean; onCleared: () => void }) {
  const client = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const clear = useMutation({
    mutationFn: api.clearQuestions,
    onSuccess: () => {
      client.removeQueries({ queryKey: ['question'] })
      client.invalidateQueries({ queryKey: ['questions'] })
      setConfirming(false)
      onCleared()
    },
  })
  if (!confirming) {
    return (
      <Button variant="ghost" size="sm" disabled={disabled} onClick={() => setConfirming(true)}>
        <Trash2 aria-hidden />
        Clear history
      </Button>
    )
  }
  return (
    <div role="group" aria-label="Clear history" className="flex flex-wrap items-center gap-2">
      <span role="status" className={clear.error ? 'text-critical' : undefined}>
        {clear.error ? clear.error.message : "Delete all your questions? You can't undo this."}
      </span>
      <Button size="sm" className="bg-critical hover:bg-critical/90" disabled={clear.isPending} onClick={() => clear.mutate()}>
        {clear.isPending ? 'Deleting…' : 'Delete'}
      </Button>
      <Button size="sm" variant="outline" autoFocus disabled={clear.isPending} onClick={() => setConfirming(false)}>
        Keep
      </Button>
    </div>
  )
}

export function Assistant() {
  const { timezone } = useSession().organisation
  const [params, setParams] = useSearchParams()
  const [question, setQuestion] = useState(params.get('ask') ?? '')
  const id = Number(params.get('question')) || null

  const status = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })
  const history = useQuery({ queryKey: ['questions'], queryFn: api.questions })
  const current = useQuery({
    queryKey: ['question', id],
    queryFn: () => api.question(id!),
    enabled: id !== null,
    refetchInterval: ({ state: { data } }) =>
      data?.status === 'running' ? 1500 : data?.reply === 'waiting' || data?.reply === 'working' ? 3000 : false,
  })
  useEmailWatch() // so the next email opens here too
  const client = useQueryClient()
  const sent = current.data?.actions.length ?? 0
  useEffect(() => {
    if (sent) client.invalidateQueries({ queryKey: ['approvals'] })
  }, [client, sent])
  const ask = useAskBiziq(() => setQuestion(''))
  const busy = ask.isPending || current.data?.status === 'running'
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!busy) ask.mutate({ question })
  }

  return (
    <div className="max-w-4xl space-y-6">
      <header className="flex items-start gap-4">
        <BiziqIcon follow mood={busy ? 'thinking' : 'idle'} className="size-14 text-primary" />
        <div>
          <h1 className="page-title">BIZIQ assistant</h1>
          <p className="mt-1 max-w-prose text-muted-foreground">
            Ask about your business. BIZIQ gives the work to the right agents and explains what they
            found. For a problem you describe on the Overview, it also puts what they prepare on the
            Approvals page. It can't change records, send or approve anything.
          </p>
        </div>
      </header>

      {status.isPending ? (
        <div role="status">
          <span className="sr-only">Checking the connection to the AI model</span>
          <Skeleton className="h-56" />
        </div>
      ) : !status.data ? (
        <ErrorPanel
          title="The connection couldn't be checked"
          error={status.error}
          onRetry={() => status.refetch()}
        />
      ) : current.data?.solve ? null : status.data.state !== 'connected' ? ( // the work on a problem comes first; it has its own follow-up box
        <NotConnected
          status={status.data}
          checking={status.isFetching}
          onCheck={() => status.refetch()}
        />
      ) : (
        <form onSubmit={submit} className="rounded-xl border bg-card p-5 sm:p-6">
          <TextAreaField
            label="Your question"
            rows={3}
            required
            minLength={2}
            maxLength={2000}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            error={ask.error?.message}
            hint={DISCLOSURE[status.data.provider]}
          />
          {!question && (
            <ul aria-label="Example questions" className="mt-4 flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <button
                    type="button"
                    onClick={() => setQuestion(t(example))}
                    className="rounded-md border px-3 py-1.5 text-left text-sm hover:bg-muted"
                  >
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Button type="submit" className="mt-4" disabled={busy}>
            {busy ? 'Working…' : 'Ask BIZIQ'}
          </Button>
        </form>
      )}

      {id !== null &&
        (current.data ? (
          <Conversation key={current.data.id} request={current.data} />
        ) : current.isError ? (
          <ErrorPanel
            title="This question didn't load"
            error={current.error}
            onRetry={() => current.refetch()}
          />
        ) : (
          <Skeleton className="h-48" />
        ))}

      {history.isError && !history.data && (
        <ErrorPanel
          title="Your earlier questions didn't load"
          error={history.error}
          onRetry={() => history.refetch()}
        />
      )}
      {history.data && history.data.length > 0 && (
        <Panel
          title="Your questions"
          description="Only you can see these. Agent results and approvals stay if you clear them."
          action={<ClearHistory disabled={busy} onCleared={() => setParams({})} />}
        >
          <ul>
            {history.data.map((item) => (
              <li key={item.id} className="border-t">
                <button
                  type="button"
                  aria-current={item.id === id || undefined}
                  onClick={() => setParams({ question: String(item.id) })}
                  className="grid w-full gap-x-6 gap-y-0.5 px-5 py-3 text-left hover:bg-background aria-[current]:bg-primary-soft sm:grid-cols-[1fr_auto]"
                >
                  <span translate="no" className="line-clamp-2 font-medium">{item.question}</span>
                  <span className="text-sm text-muted-foreground">
                    {formatTimestamp(item.created_at, timezone)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  )
}
