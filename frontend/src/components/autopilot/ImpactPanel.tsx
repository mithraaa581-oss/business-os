import { useState } from 'react'
import { Panel } from '@/components/shared/Panel'
import { useSession } from '@/hooks/useSession'
import type { Impact } from '@/types/api'
import { formatMoney, formatNumber, plural } from '@/utils/format'

function duration(minutes: number) {
  if (minutes < 1) return 'Under 1 minute'
  return minutes < 90 ? plural(Math.round(minutes), 'minute') : plural(Math.round(minutes / 60), 'hour')
}

/** `onlyCounted` leaves out what is still zero. Counts come from records. Time saved is the only estimate, and the reader sets its basis. */
export function ImpactPanel({ impact, onlyCounted = false }: { impact: Impact; onlyCounted?: boolean }) {
  const { currency } = useSession().organisation
  const [minutes, setMinutes] = useState(15)
  const decided = impact.accepted + impact.rejected
  const figures: { label: string; value: string; detail: string }[] = [
    {
      label: 'Problems worked on',
      value: formatNumber(impact.problems),
      detail: impact.seconds_to_solution === null
        ? 'none described yet'
        : `typically ${formatNumber(Math.max(1, Math.round(impact.seconds_to_solution)))} seconds to an answer`,
    },
    {
      label: 'Warnings looked into',
      value: formatNumber(impact.warnings),
      detail: 'by Autopilot',
    },
    {
      label: 'Prepared for approval',
      value: formatNumber(impact.prepared),
      detail: `${formatNumber(impact.by_autopilot)} by Autopilot`,
    },
    {
      label: 'Accepted by a person',
      value: decided ? `${Math.round((impact.accepted / decided) * 100)}%` : '–',
      detail: decided ? `${formatNumber(impact.accepted)} of ${formatNumber(decided)} decided` : 'none decided yet',
    },
    {
      label: 'Time to prepare',
      value: impact.minutes_to_ready === null ? '–' : duration(impact.minutes_to_ready),
      detail: 'typical, from the start of an investigation',
    },
  ]
  if (impact.money) {
    figures.push(
      {
        label: 'Overdue money chased',
        value: formatMoney(impact.money.chased, currency, true),
        detail: `${plural(impact.reminders_sent, 'reminder')} sent`,
      },
      {
        label: 'Paid after a reminder',
        value: formatMoney(impact.money.collected, currency, true),
        detail: 'the reminder may not be the only reason',
      },
      {
        label: 'Possible double payments questioned',
        value: formatMoney(impact.money.questioned, currency, true),
        detail: 'bills that looked like duplicates',
      },
      {
        label: 'Stock ordered',
        value: formatMoney(impact.money.ordered, currency, true),
        detail: `${plural(impact.orders_sent, 'order')} sent`,
      },
    )
  }
  figures.push({
    label: 'Late deliveries chased',
    value: formatNumber(impact.deliveries_chased),
    detail: 'with a message to the supplier',
  }, {
    label: 'Complaints answered',
    value: formatNumber(impact.replies_sent),
    detail: 'with a reply an agent prepared',
  })
  return (
    <Panel title="What it has led to" description="Counted from your records, for everything agents have prepared.">
      <dl className="grid grid-cols-1 gap-x-6 gap-y-5 border-t px-5 py-5 sm:grid-cols-2 lg:grid-cols-4">
        {figures.filter((figure) => !onlyCounted || /[1-9]/.test(figure.value)).map((figure) => (
          <div key={figure.label}>
            <dt className="text-sm text-muted-foreground">{figure.label}</dt>
            <dd className="mt-0.5 text-xl font-semibold tabular-nums">{figure.value}</dd>
            <dd className="text-sm text-muted-foreground">{figure.detail}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2 border-t px-5 py-4">
        <label htmlFor="by-hand">If preparing one of these by hand takes</label>
        <input
          id="by-hand"
          type="number"
          min={1}
          max={240}
          value={minutes || ''}
          onChange={(event) => setMinutes(Math.min(240, Math.max(0, Number(event.target.value))))}
          className="h-8 w-16 rounded-md border border-input bg-card px-2 tabular-nums"
        />
        <span>
          minutes, the accepted ones saved about{' '}
          <strong className="font-semibold">{formatNumber(Math.round((impact.accepted * minutes) / 6) / 10)} hours</strong>{' '}
          (estimate).
        </span>
      </div>
    </Panel>
  )
}
