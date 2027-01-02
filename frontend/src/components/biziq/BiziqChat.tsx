import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowUp } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { ApiError, api } from '@/services/api'
import type { AssistantRequest } from '@/types/api'

interface Turn {
  question: string
  request?: AssistantRequest
  error?: string
}

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))

/** A conversation with BIZIQ that lasts while the site is open. Each question follows the last answer. */
export function useBiziqChat() {
  const client = useQueryClient()
  const [turns, setTurns] = useState<Turn[]>([])
  const settle = (found: Partial<Turn>) =>
    setTurns((all) => all.map((turn, i) => (i === all.length - 1 ? { ...turn, ...found } : turn)))
  const ask = useMutation({
    mutationFn: async (question: string) => {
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
    onMutate: (question) => setTurns((all) => [...all, { question }]),
    onSuccess: (request) => {
      client.setQueryData(['question', request.id], request)
      client.invalidateQueries({ queryKey: ['questions'] })
      settle({ request })
    },
    onError: (error) => {
      client.invalidateQueries({ queryKey: ['ai-status'] })
      settle({ error: error.message })
    },
  })
  return { turns, busy: ask.isPending, send: (question: string) => ask.mutate(question), clear: () => setTurns([]) }
}

export function BiziqChat({ chat, onLeave }: { chat: ReturnType<typeof useBiziqChat>; onLeave: () => void }) {
  const { turns, busy, send } = chat
  const [question, setQuestion] = useState('')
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
              <p className="ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm bg-primary px-3 py-2 break-words whitespace-pre-wrap text-white">{asked}</p>
              <div className="w-fit max-w-[95%] rounded-xl rounded-bl-sm bg-muted px-3 py-2 break-words">
                {error || request?.error ? (
                  <p className="text-critical">{error ?? request?.error}</p>
                ) : request ? (
                  <p className="whitespace-pre-wrap">{request.answer}</p>
                ) : (
                  <p className="animate-pulse text-muted-foreground motion-reduce:animate-none">BIZIQ is checking…</p>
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
      <form onSubmit={submit} className="flex shrink-0 items-center gap-2 border-t p-3">
        <input
          aria-label="Ask BIZIQ"
          placeholder={turns.length ? 'Ask a follow-up' : 'Ask about your business'}
          required
          minLength={2}
          maxLength={2000}
          value={question}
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
