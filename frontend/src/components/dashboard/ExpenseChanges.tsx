import { Panel } from '@/components/shared/Panel'
import type { ExpenseComparison } from '@/types/api'
import { formatDate, formatMoney } from '@/utils/format'

const DAY: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' }

export function ExpenseChanges({
  comparison,
  currency,
}: {
  comparison: ExpenseComparison
  currency: string
}) {
  const range = (from: string, to: string) => `${formatDate(from, DAY)} – ${formatDate(to, DAY)}`
  const current = range(comparison.current_from, comparison.current_to)
  const previous = range(comparison.previous_from, comparison.previous_to)
  const rows = comparison.categories.map((row) => ({
    name: row.category,
    current: Number(row.current),
    previous: Number(row.previous),
  }))
  const largest = Math.max(1, ...rows.flatMap((row) => [row.current, row.previous]))

  return (
    <Panel title="Expenses by category" description="The same days of each month">
      <div className="px-5 pb-5">
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No expenses recorded in this period.</p>
        ) : (
          <>
            <ul className="mb-4 flex flex-wrap gap-x-5 gap-y-1 text-sm">
              <li className="flex items-center gap-2">
                <span className="size-2.5 rounded-sm bg-secondary" />
                {current}
              </li>
              <li className="flex items-center gap-2">
                <span className="size-2.5 rounded-sm bg-comparison" />
                {previous}
              </li>
            </ul>
            <ul className="space-y-3.5">
              {rows.map((row) => {
                const change = row.current - row.previous
                return (
                  <li key={row.name} className="text-sm">
                    <div className="flex justify-between gap-3">
                      <span className="font-medium">{row.name}</span>
                      <span className="tabular-nums">
                        {formatMoney(row.current, currency, true)}
                        <span className="ml-2 inline-block min-w-16 text-right text-muted-foreground">
                          {Math.round(change) === 0
                            ? 'no change'
                            : (change > 0 ? '+' : '−') +
                              formatMoney(Math.abs(change), currency, true)}
                        </span>
                      </span>
                    </div>
                    <div aria-hidden className="mt-1.5 space-y-0.5">
                      <div
                        className="h-2 rounded-r bg-secondary"
                        style={{ width: `${(row.current / largest) * 100}%` }}
                      />
                      <div
                        className="h-1.5 rounded-r bg-comparison"
                        style={{ width: `${(row.previous / largest) * 100}%` }}
                      />
                    </div>
                  </li>
                )
              })}
            </ul>
          </>
        )}
      </div>
    </Panel>
  )
}
