import { useQuery } from '@tanstack/react-query'
import { Printer } from 'lucide-react'
import type { ReactNode } from 'react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatDate, formatMoney, formatNumber, formatTimestamp } from '@/utils/format'

const LEVEL = { critical: 'Critical', warning: 'Warning', info: 'Notice' }

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-8">
      <h2 className="break-after-avoid border-b pb-2 text-lg font-semibold">{title}</h2>
      <div className="mt-3">{children}</div>
    </section>
  )
}

/** One page to print, save as a PDF or bring to a meeting. */
export function Report() {
  const { organisation, full_name } = useSession()
  const { currency, timezone } = organisation
  const dashboard = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard })
  const analytics = useQuery({ queryKey: ['analytics', 3], queryFn: () => api.analytics(3) })
  const history = useQuery({ queryKey: ['health-history'], queryFn: api.healthHistory })
  const failed = [dashboard, analytics, history].find((query) => query.isError && !query.data)
  if (failed) return <ErrorPanel title="The report didn't load" error={failed.error!} onRetry={() => failed.refetch()} />
  if (!dashboard.data || !analytics.data || !history.data) {
    return <div role="status"><span className="sr-only">Preparing the report</span><Skeleton className="h-[40rem]" /></div>
  }
  const { health, alerts, today, generated_at } = dashboard.data
  const { metrics, money } = analytics.data
  const weekAgo = history.data.at(-2)
  const change = weekAgo && health.score !== null ? health.score - weekAgo.score : null
  const open = alerts.filter((alert) => alert.severity !== 'info')
  const advice = health.parts.filter((part) => part.advice).sort((a, b) => a.score! - b.score!)
  const value = (v: string | number, format: string) => (format === 'money' ? formatMoney(v, currency, true) : formatNumber(v))
  return (
    <div className="max-w-4xl">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4 print:hidden">
        <h1 className="page-title">Weekly report</h1>
        <Button onClick={() => window.print()}><Printer aria-hidden />Print or save as PDF</Button>
      </div>
      <article className="rounded-xl border bg-card p-6 sm:p-10 print:border-0 print:p-0">
        <header>
          <p className="text-sm text-muted-foreground">{formatDate(today, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
          <p className="mt-1 font-display text-3xl font-semibold">{organisation.name}</p>
          {organisation.is_demo && <p className="mt-1 font-semibold text-warning-strong">DEMO: every record in this report is made up.</p>}
        </header>
        <Section title="Business health">
          <p>
            <span className="text-3xl font-semibold tabular-nums">{health.score ?? '–'}</span> out of 100
            {change !== null && (change === 0 ? ', the same as a week ago' : `, ${formatNumber(Math.abs(change))} ${change > 0 ? 'higher' : 'lower'} than a week ago`)}
          </p>
          <table className="mt-3 w-full">
            <tbody>
              {health.parts.filter((part) => part.score !== null).map((part) => (
                <tr key={part.key} className="border-b last:border-0">
                  <th scope="row" className="py-1.5 pr-4 text-left font-medium">{part.label}</th>
                  <td className="py-1.5 pr-6 text-right font-semibold tabular-nums">{part.score}</td>
                  <td className="py-1.5 text-muted-foreground">{part.finding}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
        <Section title={`Key figures, ${formatDate(analytics.data.first_day)} to ${formatDate(today)}`}>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {metrics.map((metric) => (
              <div key={metric.key}>
                <dt className="text-sm text-muted-foreground">{metric.label}</dt>
                <dd className="text-xl font-semibold">{value(metric.value, metric.format)}</dd>
              </div>
            ))}
            {money && (
              <div>
                <dt className="text-sm text-muted-foreground">Overdue from customers</dt>
                <dd className="text-xl font-semibold">
                  {formatMoney(money.owed.slice(1).reduce((sum, band) => sum + Number(band.owed), 0), currency, true)}
                </dd>
              </div>
            )}
          </dl>
        </Section>
        <Section title={`What needs attention (${formatNumber(open.length)})`}>
          {open.length === 0 ? <p>Nothing right now.</p> : (
            <ul className="space-y-2.5">
              {open.slice(0, 12).map((alert) => (
                <li key={alert.id} className="grid grid-cols-[5rem_1fr] break-inside-avoid">
                  <span className={alert.severity === 'critical' ? 'font-semibold text-critical' : 'font-medium text-warning-strong'}>{LEVEL[alert.severity]}</span>
                  <span>
                    <span className="font-medium">{alert.title}</span>
                    <span className="block text-sm text-muted-foreground">{alert.next_step}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {open.length > 12 && <p className="mt-2 text-sm text-muted-foreground">And {formatNumber(open.length - 12)} more on the overview.</p>}
        </Section>
        {advice.length > 0 && (
          <Section title="Suggested next steps">
            <ol className="list-decimal space-y-1 pl-5">{advice.map((part) => <li key={part.key}>{part.advice}</li>)}</ol>
          </Section>
        )}
        <footer className="mt-10 border-t pt-3 text-sm text-muted-foreground">
          Prepared for {full_name}, {formatTimestamp(generated_at, timezone)}. Figures come from recorded data, without AI.
        </footer>
      </article>
    </div>
  )
}
