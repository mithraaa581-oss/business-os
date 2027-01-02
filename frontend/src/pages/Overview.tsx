import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { AgentRoster } from '@/components/dashboard/AgentRoster'
import { ImpactPanel } from '@/components/autopilot/ImpactPanel'
import { AlertList } from '@/components/dashboard/AlertList'
import { Briefing } from '@/components/dashboard/Briefing'
import { ExpenseChanges } from '@/components/dashboard/ExpenseChanges'
import { HealthSummary } from '@/components/dashboard/HealthSummary'
import { RecentActivity } from '@/components/dashboard/RecentActivity'
import { SalesTrend } from '@/components/dashboard/SalesTrend'
import { SolveBox } from '@/components/biziq/SolveBox'
import { buttonVariants } from '@/components/ui/button'
import { WelcomeCard } from '@/components/guide/WelcomeCard'
import { UpcomingRuns } from '@/components/dashboard/UpcomingRuns'
import { QuickSignInCard } from '@/components/shared/QuickSignInCard'
import { Listen } from '@/components/shared/Listen'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Skeleton } from '@/components/ui/skeleton'
import { t } from '@/i18n/translate'
import { useAttention } from '@/hooks/useAttention'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Alert } from '@/types/api'
import { formatDate, plural } from '@/utils/format'

function headline(alerts: Alert[]) {
  alerts = alerts.filter((alert) => !alert.review)
  const critical = alerts.filter((alert) => alert.severity === 'critical').length
  if (critical) return `${plural(critical, 'critical item')} to deal with today`
  if (alerts.length) return `Nothing critical, ${plural(alerts.length, 'item')} to review`
  return 'Nothing needs your attention today'
}

/** The morning in a few sentences, to hear while opening the shop. */
function aloud(alerts: Alert[], waiting: number) {
  const open = alerts.filter((alert) => !alert.review)
  return [
    headline(alerts),
    waiting && `${plural(waiting, 'request')} waiting for your decision`,
    ...open.slice(0, 3).flatMap((alert) => [alert.title, alert.next_step]),
  ].filter((line) => line !== 0).map((line) => t(line).replace(/[.।]?$/, '.')).join(' ').slice(0, 480)
}

export function Overview() {
  const { organisation, permissions } = useSession()
  const { currency, timezone } = organisation
  const waiting = useAttention().toDecide.length
  const dashboard = useQuery({
    queryKey: ['dashboard'],
    queryFn: api.dashboard,
    refetchInterval: 60_000,
  })

  const canSeeImpact = permissions.includes('agents.run') && permissions.includes('approvals.decide')
  const impact = useQuery({ queryKey: ['impact'], queryFn: api.impact, enabled: canSeeImpact })

  if (dashboard.isPending) {
    return (
      <div role="status" className="space-y-6">
        <span className="sr-only">Loading overview</span>
        <Skeleton className="h-40" />
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    )
  }
  if (dashboard.isError && !dashboard.data) {
    return (
      <ErrorPanel
        title="The overview didn't load"
        error={dashboard.error}
        onRetry={() => dashboard.refetch()}
      />
    )
  }

  const { today, generated_at, has_records, health, briefing, alerts, finance } = dashboard.data
  const date = formatDate(today, { weekday: 'long', day: 'numeric', month: 'long' })
  const canSeeActivity = permissions.includes('activity.view')

  return (
    <div className="space-y-6">
      {dashboard.isError && (
        <ErrorPanel
          title="These figures may be out of date"
          error={dashboard.error}
          onRetry={() => dashboard.refetch()}
        />
      )}
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4 border-b pb-6">
        <div>
          <p className="text-muted-foreground">{date}</p>
          <h1 className="headline mt-1 text-[2.125rem] leading-[1.1] font-semibold tracking-[-0.015em] sm:text-[2.75rem]">
            {has_records ? headline(alerts) : `${organisation.name} has no records yet`}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {has_records && permissions.includes('agents.run') && (
            <Listen id="briefing" size="default" label="Hear today's briefing" text={aloud(alerts, waiting)} />
          )}
          {has_records && permissions.includes('agents.run') && permissions.includes('finance.view') && (
            <Link to="/collaboration" className={buttonVariants({ variant: 'outline' })}>
              See agents work together
            </Link>
          )}
        </div>
      </header>
      <QuickSignInCard />
      {permissions.includes('agents.run') && <SolveBox hasRecords={has_records} />}
      <WelcomeCard />
      {has_records && <HealthSummary health={health} calculatedAt={generated_at} />}

      {has_records ? (
        <>
          {canSeeImpact && impact.data && impact.data.prepared > 0 && <ImpactPanel impact={impact.data} onlyCounted />}
          <Briefing facts={briefing} currency={currency} />
          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <AlertList alerts={alerts} currency={currency} />
            <div className="space-y-6">
              <AgentRoster alerts={alerts} />
              {permissions.includes('agents.run') && <UpcomingRuns />}
            </div>
          </div>
          {finance && (
            <div className="grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
              <SalesTrend trend={finance.trend} currency={currency} />
              <ExpenseChanges comparison={finance.expenses} currency={currency} />
            </div>
          )}
        </>
      ) : (
        <>
          <p className="max-w-prose rounded-lg border bg-card p-5">
            Health, alerts and charts appear here once there are invoices, stock or orders to
            measure.{' '}
            {permissions.includes('records.import') ? (
              <Link
                to="/agents/administration?do=import_records"
                className="font-medium text-primary-strong hover:underline"
              >
                Import records from a CSV file
              </Link>
            ) : (
              'An owner or manager can import them from a CSV file.'
            )}
          </p>
          <AgentRoster alerts={[]} />
        </>
      )}
      {canSeeActivity && <RecentActivity timeZone={timezone} />}
    </div>
  )
}
