import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowUp, Mic, Square } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { Listen } from '@/components/shared/Listen'
import { canListen, useListen } from '@/hooks/useListen'
import { language, languageOf } from '@/i18n/language'
import { t } from '@/i18n/translate'
import { ApiError, api } from '@/services/api'
import type { AssistantRequest } from '@/types/api'
import { cn } from '@/utils/cn'
import { allowSound, speak, spokenPart } from '@/utils/speak'

interface Turn {
  question: string
  request?: AssistantRequest
  error?: string
}

/** The model writes its labels in English, so they are shown in the language of the answer. */
const labelled = (answer: string) =>
  answer.replace(/^(Finding|Evidence|Problem|Action|Impact|Approval):/gm, (_, label: string) =>
    languageOf(answer) === language() ? `${t(label)}:` : `${label}:`)

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))

/** A conversation with BIZIQ that lasts while the site is open. Each question follows the last answer. */
export function useBiziqChat() {
  const client = useQueryClient()
  const [turns, setTurns] = useState<Turn[]>([])
  const settle = (found: Partial<Turn>) =>
    setTurns((all) => all.map((turn, i) => (i === all.length - 1 ? { ...turn, ...found } : turn)))
  const ask = useMutation({
    // `aloud`: it was asked by voice, so it is answered by voice too.
    mutationFn: async ({ question }: { question: string; aloud: boolean }) => {
      const follows_id = turns.findLast((turn) => turn.request?.status === 'completed')?.request?.id
      let request = await api.ask({ question, follows_id }).catch((error: unknown) => {
        // The history was cleared, so there is nothing to follow up any more.
        if (follows_id && error instanceof ApiError && error.status === 404) return api.ask({ question })
        throw error
      })
      while (request.status === 'running') {
        await wait(1000)
        request = await api.question(request.id)
      }
      return request
    },
    onMutate: ({ question }) => setTurns((all) => [...all, { question }]),
    onSuccess: (request, { aloud }) => {
      client.setQueryData(['question', request.id], request)
      client.invalidateQueries({ queryKey: ['questions'] })
      settle({ request })
      if (aloud && request.answer) void speak(`answer-${request.id}`, spokenPart(request.answer))
    },
    onError: (error) => {
      client.invalidateQueries({ queryKey: ['ai-status'] })
      settle({ error: error.message })
    },
  })
  return { turns, busy: ask.isPending, send: (question: string, aloud = false) => ask.mutate({ question, aloud }), clear: () => setTurns([]) }
}

export function BiziqChat({ chat, onLeave }: { chat: ReturnType<typeof useBiziqChat>; onLeave: () => void }) {
  const { turns, busy, send } = chat
  const [question, setQuestion] = useState('')
  const voice = useListen((heard) => {
    if (!busy && heard.length >= 2) send(heard, true)
  })
  const end = useRef<HTMLLIElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' }) // in braces: newer browsers return a promise
  }, [turns])
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (busy || question.trim().length < 2) return
    send(question.trim())
    setQuestion('')
  }
  return (
    <>
      {turns.length > 0 && (
        <ol aria-label="Conversation" aria-live="polite" className="min-h-0 flex-1 space-y-4 overflow-y-auto border-t px-4 py-4">
          {turns.map(({ question: asked, request, error }, i) => (
            <li key={i} ref={i === turns.length - 1 ? end : undefined} className="space-y-2">
              <p translate="no" className="ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm bg-primary px-3 py-2 break-words whitespace-pre-wrap text-white">{asked}</p>
              <div className="w-fit max-w-[95%] rounded-xl rounded-bl-sm bg-muted px-3 py-2 break-words">
                {error || request?.error ? (
                  <p className="text-critical">{error ?? request?.error}</p>
                ) : request ? (
                  <p translate="no" className="whitespace-pre-wrap">{labelled(request.answer ?? '')}</p>
                ) : (
                  <p className="animate-pulse text-muted-foreground motion-reduce:animate-none">BIZIQ is checking…</p>
                )}
                {request?.answer && (
                  <span className="mt-1.5 flex flex-wrap items-center gap-2">
                    <Listen id={`answer-${request.id}`} text={spokenPart(request.answer)} variant="ghost" />
                  </span>
                )}
                {request && request.tasks.length > 0 && (
                  <Link to={`/assistant?question=${request.id}`} onClick={onLeave} className="mt-2 block text-sm font-medium text-primary-strong hover:underline">
                    See how the agents worked
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
      {voice.error && <p role="alert" className="border-t px-4 pt-3 text-sm text-critical">{voice.error}</p>}
      <form onSubmit={submit} className="flex shrink-0 items-center gap-2 border-t p-3">
        {canListen && (
          <button
            type="button"
            disabled={busy}
            aria-pressed={voice.listening}
            aria-label={voice.listening ? 'Stop listening' : 'Ask by voice'}
            onClick={() => {
              if (voice.listening) return voice.stop()
              allowSound()
              voice.start(language())
            }}
            className={cn('relative grid size-10 shrink-0 place-items-center rounded-full disabled:opacity-60',
              voice.listening ? 'voice-ring bg-critical text-white' : 'bg-primary-soft text-primary hover:bg-muted')}
          >
            {voice.listening ? <Square aria-hidden className="size-4 fill-current" /> : <Mic aria-hidden className="size-4.5" />}
          </button>
        )}
        <input
          aria-label="Ask BIZIQ"
          placeholder={voice.listening ? 'Listening. Speak now.' : turns.length ? 'Ask a follow-up' : 'Ask about your business'}
          required
          minLength={2}
          maxLength={2000}
          readOnly={voice.listening}
          value={voice.listening ? voice.words : question}
          onChange={(event) => setQuestion(event.target.value)}
          className="h-10 min-w-0 flex-1 rounded-md border border-input bg-card px-3 text-[1rem] sm:text-base"
        />
        <Button type="submit" size="icon" aria-label="Ask" disabled={busy}>
          <ArrowUp aria-hidden />
        </Button>
      </form>
    </>
  )
}
