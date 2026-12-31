import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { LineChart } from '@/components/charts/TimeCharts'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Health } from '@/types/api'
import { formatDate, formatNumber, formatTimestamp } from '@/utils/format'

function meterColor(score: number) {
  if (score < 50) return 'var(--color-critical)'
  if (score < 80) return 'var(--color-warning)'
  return 'var(--color-success)'
}

function word(score: number) {
  return score < 50 ? 'Needs action' : score < 80 ? 'Needs attention' : 'In good shape'
}

function Ring({ score }: { score: number | null }) {
  const length = 2 * Math.PI * 52
  return (
    <div className="relative size-36 shrink-0">
      <svg viewBox="0 0 120 120" className="size-full -rotate-90" aria-hidden>
        <circle cx="60" cy="60" r="52" fill="none" stroke="var(--color-border)" strokeWidth="10" />
        {score !== null && (
          <circle
            cx="60" cy="60" r="52" fill="none" stroke={meterColor(score)} strokeWidth="10" strokeLinecap="round"
            strokeDasharray={`${(score / 100) * length} ${length}`}
          />
        )}
      </svg>
      <p className="absolute inset-0 grid place-content-center text-center">
        <span className="text-[2.75rem] leading-none font-semibold tracking-tight tabular-nums">{score ?? '–'}</span>
        <span className="text-sm text-muted-foreground">out of 100</span>
      </p>
    </div>
  )
}

/** The score, how it moved, and for each area what the records say and what would help. */
export function HealthSummary({ health, calculatedAt }: { health: Health; calculatedAt: string }) {
  const { timezone } = useSession().organisation
  const history = useQuery({ queryKey: ['health-history'], queryFn: api.healthHistory, staleTime: 5 * 60_000 })
  const measured = health.parts.filter((part) => part.score !== null)
  const points = history.data ?? []
  const before = points.at(-5)
  const change = before && health.score !== null ? health.score - before.score : null
  return (
    <section aria-labelledby="health-title" className="overflow-hidden rounded-xl border bg-card">
      <div className="grid gap-8 p-5 sm:p-6 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
        <div className="flex items-center gap-6">
          <Ring score={health.score} />
          <div>
            <h2 id="health-title" className="text-lg font-semibold">Business health</h2>
            {health.score !== null && (
              <p className="font-semibold" style={{ color: `color-mix(in srgb, ${meterColor(health.score)} 75%, black)` }}>
                {word(health.score)}
              </p>
            )}
            {change !== null && (
              <p className="mt-1 text-sm">
                {change === 0 ? 'Unchanged in 4 weeks' : `${change > 0 ? 'Up' : 'Down'} ${formatNumber(Math.abs(change))} in 4 weeks`}
              </p>
            )}
            <p className="mt-2 text-sm text-muted-foreground">
              Plain average of {measured.length} areas, without AI. Calculated {formatTimestamp(calculatedAt, timezone)}.
            </p>
          </div>
        </div>
        <div className="min-w-0 [&_.h-64]:h-40">
          {points.length > 1 ? (
            <>
              <p className="mb-1 text-sm font-medium">Score each week, from the dates on your records</p>
              <LineChart
                rows={points.map((point) => ({ name: formatDate(point.on, { day: 'numeric', month: 'short' }), value: point.score }))}
                series={{ key: 'value', label: 'Health score', color: 'var(--color-primary)' }}
                format={formatNumber}
              />
            </>
          ) : (
            <p className="text-muted-foreground">
              {history.isPending ? 'Loading earlier scores…' : history.isError ? "Earlier scores didn't load." : 'The trend appears once your records go back further.'}
            </p>
          )}
        </div>
      </div>
      <ul className="-mr-px -mb-px grid border-t sm:grid-cols-2 xl:grid-cols-3">
        {health.parts.map((part) => (
          <li key={part.key} title={part.basis} className="border-b p-5 sm:border-r">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="font-semibold">{part.label}</h3>
              <span className="text-lg font-semibold tabular-nums">{part.score ?? '–'}</span>
            </div>
            <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-border">
              {part.score !== null && (
                <div className="h-full rounded-full" style={{ width: `${part.score}%`, background: meterColor(part.score) }} />
              )}
            </div>
            <p className="mt-2 text-sm">{part.finding ?? 'No records to measure yet'}</p>
            {part.advice && part.action && (
              <Link
                to={`/agents/${part.action.replace('.', '?do=')}`}
                className="mt-1 block text-sm font-medium text-primary-strong hover:underline"
              >
                {part.advice}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
