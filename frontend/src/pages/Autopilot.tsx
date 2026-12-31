import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ImpactPanel } from '@/components/autopilot/ImpactPanel'
import { Investigation } from '@/components/autopilot/Investigation'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Autopilot as Data } from '@/types/api'
import { formatWhen } from '@/utils/format'

export function Autopilot() {
  const { timezone } = useSession().organisation
  const client = useQueryClient()
  const autopilot = useQuery({
    queryKey: ['autopilot'],
    queryFn: api.autopilot,
    refetchInterval: (query) => (query.state.data?.runs[0]?.status === 'running' ? 2000 : 20_000),
  })
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })
  const onSuccess = (data: Data) => client.setQueryData(['autopilot'], data)
  const toggle = useMutation({ mutationFn: api.setAutopilot, onSuccess })
  const start = useMutation({ mutationFn: api.runAutopilot, onSuccess })

  const { data } = autopilot
  const running = data?.runs[0]?.status === 'running'
  const connected = ai.data?.state === 'connected'
  const error = toggle.error ?? start.error

  return (
    <div className="max-w-5xl space-y-6">
      <header className="flex items-start gap-4">
        <BiziqIcon mood={running ? 'thinking' : 'idle'} className="size-14 text-primary" />
        <div>
          <h1 className="page-title">Autopilot</h1>
          <p className="mt-1 max-w-prose text-muted-foreground">
            BIZIQ watches for new warnings, asks the agents to find out why, and prepares what to do. A
            person still approves everything.
          </p>
        </div>
      </header>

      {autopilot.isPending ? (
        <div role="status">
          <span className="sr-only">Loading Autopilot</span>
          <Skeleton className="h-72" />
        </div>
      ) : !data ? (
        <ErrorPanel title="Autopilot didn't load" error={autopilot.error!} onRetry={() => autopilot.refetch()} />
      ) : (
        <>
          <section className="rounded-xl border bg-card p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <label className="flex items-center gap-3 text-lg font-semibold">
                <Switch
                  checked={data.is_active}
                  disabled={toggle.isPending || (!connected && !data.is_active)}
                  onCheckedChange={(on) => toggle.mutate(on)}
                />
                {data.is_active ? 'Watching your business' : 'Not watching'}
              </label>
              <Button
                variant="outline"
                disabled={running || start.isPending || !connected}
                onClick={() => start.mutate()}
              >
                {running ? 'Looking into it…' : 'Look into current warnings'}
              </Button>
            </div>
            <p className="mt-3 max-w-prose text-muted-foreground">
              {data.is_active && data.next_check_at
                ? `Turned on by ${data.owner}, and works with their permissions. Next check: ${formatWhen(data.next_check_at, timezone)}.`
                : `When on, it checks every ${data.check_minutes} minutes while the server is running. It works with your permissions.`}{' '}
              It uses the AI model only when something is new or more serious, at most {data.daily_limit}{' '}
              times in 24 hours.
            </p>
            {ai.data && (
              <p className="mt-2 max-w-prose text-sm text-muted-foreground">
                {connected ? (
                  <>
                    Warnings, recent approval decisions and the records agents read are sent to {ai.data.company}
                    {ai.data.provider === 'Gemini' &&
                      ". On Google's free tier, Google may use and review them, so use it only with sample data"}
                    .
                  </>
                ) : (
                  <>
                    {ai.data.message}{' '}
                    <Link to="/assistant" className="font-medium text-primary-strong hover:underline">
                      Connect an AI model
                    </Link>
                  </>
                )}
              </p>
            )}
            {error && <p role="alert" className="mt-3 text-critical">{error.message}</p>}
          </section>

          <ImpactPanel impact={data.impact} />

          <section aria-labelledby="investigations" className="space-y-4">
            <h2 id="investigations" className="text-lg font-semibold">Investigations</h2>
            {data.runs.length ? (
              data.runs.map((run) => <Investigation key={run.id} run={run} />)
            ) : (
              <p className="rounded-xl border bg-card p-5 text-muted-foreground">
                None yet. Turn Autopilot on, or have it look into the current warnings.
              </p>
            )}
          </section>
        </>
      )}
    </div>
  )
}
