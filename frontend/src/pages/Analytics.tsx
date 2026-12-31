import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Minus, OctagonAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ChartPanel, Legend } from '@/components/charts/ChartPanel'
import { RankedBars, type RankedRow } from '@/components/charts/RankedBars'
import { ColumnChart, LineChart } from '@/components/charts/TimeCharts'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Analytics as Data } from '@/types/api'
import { cn } from '@/utils/cn'
import { formatDate, formatMoney, formatMoneyShort, formatNumber, plural } from '@/utils/format'

const PERIODS = [3, 6, 12]
const SHOWN = 8
const PRIMARY = 'var(--color-primary)'
const SECONDARY = 'var(--color-secondary)'
const COMPARISON = 'var(--color-comparison)'
const DAY: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }

const month = (value: string) => formatDate(value, { month: 'short' })
const longMonth = (value: string) => formatDate(value, { month: 'long', year: 'numeric' })

function Metrics({ data, currency }: { data: Data; currency: string }) {
  return (
    <section aria-label="Key figures" className="overflow-hidden rounded-xl border bg-card">
      <dl className="-mt-px -ml-px grid grid-cols-2 xl:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))]">
        {data.metrics.map((metric) => {
          const money = metric.format === 'money'
          const change = metric.previous === null ? null : Number(metric.value) - Number(metric.previous)
          const good = change !== null && change > 0 === (metric.better === 'up')
          const Arrow = !change ? Minus : change > 0 ? ArrowUp : ArrowDown
          const size =
            change === null || !change
              ? null
              : !money
                ? formatNumber(Math.abs(change))
                : Number(metric.previous) > 0
                  ? `${formatNumber(Math.round((Math.abs(change) / Number(metric.previous)) * 1000) / 10)}%`
                  : formatMoney(Math.abs(change), currency, true)
          return (
            <div key={metric.key} className="border-t border-l px-4 py-4 sm:px-6 sm:py-5">
              <dt className="text-sm text-muted-foreground">{metric.label}</dt>
              <dd className="mt-1 text-2xl font-semibold">
                {money ? formatMoney(metric.value, currency, true) : formatNumber(metric.value)}
              </dd>
              {change !== null && (
                <dd className="mt-1 flex items-center gap-1 text-sm">
                  <Arrow
                    aria-hidden
                    className={cn(
                      'size-4 shrink-0',
                      !change ? 'text-muted-foreground' : good ? 'text-success' : 'text-critical',
                    )}
                  />
                  {size ? (
                    <>
                      <span className="font-medium">{size}</span> {change > 0 ? 'more' : 'less'}
                    </>
                  ) : (
                    'No change'
                  )}
                </dd>
              )}
            </div>
          )
        })}
      </dl>
    </section>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-4">
      <h2 className="text-xl font-semibold">{title}</h2>
      {children}
    </section>
  )
}

/** The largest rows, with the rest added together so the bars still cover everything. */
function topRows<T>(rows: T[], name: (row: T) => string, value: (row: T) => number, currency: string): RankedRow[] {
  const shown: RankedRow[] = rows.slice(0, rows.length > SHOWN + 1 ? SHOWN : rows.length).map((row) => ({
    name: name(row),
    value: value(row),
    label: formatMoney(value(row), currency, true),
  }))
  const rest = rows.slice(shown.length)
  const total = rest.reduce((sum, row) => sum + value(row), 0)
  if (rest.length) {
    shown.push({ name: `${formatNumber(rest.length)} others`, value: total, label: formatMoney(total, currency, true) })
  }
  return shown
}

function MoneyCharts({ data, money, currency }: {
  data: Data
  money: NonNullable<Data['money']>
  currency: string
}) {
  const exact = (value: number | string) => formatMoney(value, currency)
  const short = (value: number) => formatMoneyShort(value, currency)
  const compared = money.sales.some((row) => row.previous !== null)
  const best = money.sales.reduce((a, b) => (Number(b.sales) > Number(a.sales) ? b : a))
  const total = money.customers.reduce((sum, row) => sum + Number(row.sales), 0)
  const topThree = money.customers.slice(0, 3).reduce((sum, row) => sum + Number(row.sales), 0)
  const sums = money.cash.reduce(
    (sum, row) => ({ in: sum.in + Number(row.money_in), out: sum.out + Number(row.money_out) }),
    { in: 0, out: 0 },
  )
  const net = sums.in - sums.out
  const spendCompared = money.expenses.some((row) => row.previous !== null)

  return (
    <>
      <Section title="Sales">
        <ChartPanel
          title="Sales by month"
          description={`Best month: ${longMonth(best.month)}, ${formatMoney(best.sales, currency, true)}. ${longMonth(data.today)} is to date.`}
          empty={total === 0 && 'No sales were invoiced in this period.'}
          table={{
            columns: ['Month', 'Invoiced sales', ...(compared ? [`${data.months} months earlier`] : [])],
            rows: money.sales.map((row) => [
              longMonth(row.month),
              exact(row.sales),
              ...(row.previous !== null ? [exact(row.previous)] : []),
            ]),
          }}
        >
          <ColumnChart
            rows={money.sales.map((row) => ({
              name: month(row.month),
              sales: Number(row.sales),
              ...(row.previous !== null && { previous: Number(row.previous) }),
            }))}
            series={[
              { key: 'sales', label: 'Invoiced sales', color: PRIMARY },
              ...(compared ? [{ key: 'previous', label: `${data.months} months earlier`, color: COMPARISON }] : []),
            ]}
            format={exact}
            short={short}
          />
        </ChartPanel>
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <ChartPanel
            title="Sales by product"
            description="From orders placed in this period"
            empty={money.products.length === 0 && 'No products were ordered in this period.'}
            table={{
              columns: ['Product', 'Sold', 'Sales', 'Estimated margin'],
              rows: money.products.map((row) => [row.name, formatNumber(row.quantity), exact(row.sales), exact(row.margin)]),
            }}
          >
            <RankedBars color={PRIMARY} rows={topRows(money.products, (row) => row.name, (row) => Number(row.sales), currency)} />
          </ChartPanel>
          <ChartPanel
            title="Sales by customer"
            description={
              money.customers.length > 3
                ? `Your top 3 customers bring in ${Math.round((topThree / total) * 100)}% of sales`
                : 'From invoices in this period'
            }
            empty={money.customers.length === 0 && 'No customers were invoiced in this period.'}
            table={{
              columns: ['Customer', 'Invoices', 'Sales'],
              rows: money.customers.map((row) => [row.name, formatNumber(row.invoices), exact(row.sales)]),
            }}
          >
            <RankedBars color={PRIMARY} rows={topRows(money.customers, (row) => row.name, (row) => Number(row.sales), currency)} />
          </ChartPanel>
        </div>
      </Section>

      <Section title="Money">
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <ChartPanel
            title="Profit by month"
            description="An estimate, before wages and tax: sales less goods at today's recorded cost, less operating expenses"
            empty={money.profit.length === 0 && 'This needs orders with items on them.'}
            table={{
              columns: ['Month', 'Margin on sales', 'Expenses', 'Profit'],
              rows: money.profit.map((row) => [longMonth(row.month), exact(row.margin), exact(row.expenses), exact(row.profit)]),
            }}
          >
            <ColumnChart
              rows={money.profit.map((row) => ({ name: month(row.month), profit: Number(row.profit) }))}
              series={[{ key: 'profit', label: 'Profit', color: PRIMARY }]}
              format={exact}
              short={short}
            />
          </ChartPanel>
          <ChartPanel
            title="Owed by customers"
            description="Everything unpaid today, by how late it is"
            empty={!money.owed.some((row) => row.invoices) && 'No customer owes you anything.'}
            table={{
              columns: ['How late', 'Invoices', 'Owed'],
              rows: money.owed.map((row) => [row.label, formatNumber(row.invoices), exact(row.owed)]),
            }}
          >
            <RankedBars
              color={PRIMARY}
              rows={money.owed.map((row) => ({ name: row.label, value: Number(row.owed), label: formatMoney(row.owed, currency, true) }))}
            />
          </ChartPanel>
        </div>
        <div className="grid items-start gap-4 xl:grid-cols-[3fr_2fr]">
          <ChartPanel
            title="Money in and out"
            description={`${formatMoney(Math.abs(net), currency, true)} more came ${net >= 0 ? 'in than went out' : 'went out than came in'}. Expenses count on the day they were recorded.`.replace('came went', 'went')}
            empty={sums.in + sums.out === 0 && 'No payments or expenses were recorded in this period.'}
            table={{
              columns: ['Month', 'Money in', 'Money out', 'Difference'],
              rows: money.cash.map((row) => [
                longMonth(row.month),
                exact(row.money_in),
                exact(row.money_out),
                exact(Number(row.money_in) - Number(row.money_out)),
              ]),
            }}
          >
            <ColumnChart
              rows={money.cash.map((row) => ({
                name: month(row.month),
                in: Number(row.money_in),
                out: Number(row.money_out),
              }))}
              series={[
                { key: 'in', label: 'Money in', color: PRIMARY },
                { key: 'out', label: 'Money out', color: SECONDARY },
              ]}
              format={exact}
              short={short}
            />
          </ChartPanel>
          <ChartPanel
            title="Expenses by category"
            description="Stock purchases are not included"
            empty={money.expenses.length === 0 && 'No expenses were recorded in this period.'}
            table={{
              columns: ['Category', 'This period', ...(spendCompared ? ['Period before'] : [])],
              rows: money.expenses.map((row) => [
                row.category,
                exact(row.current),
                ...(row.previous !== null ? [exact(row.previous)] : []),
              ]),
            }}
          >
            {spendCompared && (
              <Legend
                items={[
                  { label: 'This period', color: SECONDARY },
                  { label: 'Period before', color: COMPARISON },
                ]}
              />
            )}
            <RankedBars
              color={SECONDARY}
              rows={money.expenses.map((row) => ({
                name: row.category,
                value: Number(row.current),
                previous: row.previous === null ? undefined : Number(row.previous),
                label: formatMoney(row.current, currency, true),
              }))}
            />
          </ChartPanel>
        </div>
      </Section>
    </>
  )
}

function Charts({ data, currency }: { data: Data; currency: string }) {
  const { money } = data
  const counted = data.complaints.some((row) => row.opened || row.resolved)
  const moving = data.stock_cover.filter((row) => row.days !== null)
  return (
    <>
      {money && <MoneyCharts data={data} money={money} currency={currency} />}
      <Section title="Stock and suppliers">
        <div className="grid items-start gap-4 xl:grid-cols-2">
          {money && (
            <ChartPanel
              title="Stock value"
              description={`At each month end and today, at today's recorded cost.${
                money.turnover === null ? '' : ` At this rate it sells through ${formatNumber(money.turnover)} times a year.`
              }`}
              className="xl:col-span-2"
              empty={money.stock_value.length === 0 && 'No stock has been recorded yet.'}
              table={{
                columns: ['Date', 'Stock at cost'],
                rows: money.stock_value.map((row) => [formatDate(row.on), formatMoney(row.value, currency)]),
              }}
            >
              <LineChart
                rows={money.stock_value.map((row) => ({
                  name: formatDate(row.on, { day: 'numeric', month: 'short' }),
                  value: Number(row.value),
                }))}
                series={{ key: 'value', label: 'Stock at cost', color: PRIMARY }}
                format={(value) => formatMoney(value, currency)}
                short={(value) => formatMoneyShort(value, currency)}
              />
            </ChartPanel>
          )}
          <ChartPanel
            title="Days of stock left"
            description={`Lowest first, at the rate of the last ${data.usage_days} days`}
            empty={moving.length === 0 && 'Nothing has sold recently, so this can’t be worked out yet.'}
            table={{
              columns: ['Item', 'On hand', 'Days left'],
              rows: data.stock_cover.map((row) => [
                row.item,
                formatNumber(row.on_hand),
                row.days === null ? 'No recent sales' : formatNumber(row.days),
              ]),
            }}
          >
            <RankedBars
              color={PRIMARY}
              rows={moving.slice(0, SHOWN).map((row) => ({
                name: row.item,
                value: row.days!,
                label: row.days ? plural(row.days, 'day') : Number(row.on_hand) > 0 ? 'Under a day' : 'Out of stock',
                mark: row.low && (
                  <OctagonAlert className="size-4 shrink-0 text-critical" aria-label="At or below its reorder point" />
                ),
              }))}
            />
          </ChartPanel>
          <ChartPanel
            title="Suppliers on time"
            description="Share of orders due in this period that arrived by the expected date"
            empty={data.suppliers.length === 0 && 'No supplier orders were due in this period.'}
            table={{
              columns: ['Supplier', 'Orders due', 'On time', 'Share'],
              rows: data.suppliers.map((row) => [
                row.name,
                formatNumber(row.orders),
                formatNumber(row.on_time),
                `${row.percent}%`,
              ]),
            }}
          >
            <RankedBars
              color={PRIMARY}
              max={100}
              rows={data.suppliers.map((row) => ({
                name: row.name,
                value: row.percent,
                label: `${row.on_time} of ${row.orders}`,
              }))}
            />
          </ChartPanel>
        </div>
      </Section>
      <Section title="Customer service">
        <ChartPanel
          title="Complaints"
          description={
            data.days_to_resolve === null
              ? 'By the month they were opened and resolved'
              : `Resolved in ${formatNumber(data.days_to_resolve)} days on average`
          }
          empty={!counted && 'No complaints were recorded in this period.'}
          table={{
            columns: ['Month', 'Opened', 'Resolved'],
            rows: data.complaints.map((row) => [longMonth(row.month), formatNumber(row.opened), formatNumber(row.resolved)]),
          }}
        >
          <ColumnChart
            whole
            rows={data.complaints.map((row) => ({ name: month(row.month), opened: row.opened, resolved: row.resolved }))}
            series={[
              { key: 'opened', label: 'Opened', color: PRIMARY },
              { key: 'resolved', label: 'Resolved', color: SECONDARY },
            ]}
            format={formatNumber}
          />
        </ChartPanel>
      </Section>
      <Section title="Agents and workflows">
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <ChartPanel
            title="Tasks by agent"
            description="Finished in this period, including tasks agents gave each other"
            empty={!data.agents.some((row) => row.completed || row.failed) && 'No agent has run in this period.'}
            table={{
              columns: ['Agent', 'Finished', 'Failed'],
              rows: data.agents.map((row) => [row.name, formatNumber(row.completed), formatNumber(row.failed)]),
            }}
          >
            <RankedBars
              color={PRIMARY}
              rows={data.agents.map((row) => ({
                name: row.name,
                value: row.completed,
                label: row.failed ? `${formatNumber(row.completed)} (${formatNumber(row.failed)} failed)` : formatNumber(row.completed),
              }))}
            />
          </ChartPanel>
          <section aria-label="Workflow runs" className="rounded-xl border bg-card p-5">
            <h3 className="text-lg font-semibold">Workflow runs</h3>
            <dl className="mt-3 divide-y">
              {([
                ['Finished', data.workflows.completed],
                ['Partly finished', data.workflows.partial],
                ['Failed', data.workflows.failed],
                ['Agent collaborations', data.workflows.collaborations],
              ] as const).map(([label, count]) => (
                <div key={label} className="flex justify-between py-2.5">
                  <dt>{label}</dt>
                  <dd className="font-semibold tabular-nums">{formatNumber(count)}</dd>
                </div>
              ))}
            </dl>
          </section>
        </div>
      </Section>
    </>
  )
}

export function Analytics() {
  const { organisation, permissions } = useSession()
  const [params, setParams] = useSearchParams()
  const chosen = Number(params.get('months'))
  const months = PERIODS.includes(chosen) ? chosen : 6
  const query = useQuery({
    queryKey: ['analytics', months],
    queryFn: () => api.analytics(months),
    placeholderData: keepPreviousData,
  })
  const { data } = query
  const compared = data?.metrics.some((metric) => metric.previous !== null)
  return (
    <div className="space-y-8">
      <header>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="page-title">Analytics</h1>
          <Link to="/report" className={cn(buttonVariants({ variant: 'outline' }), 'print:hidden')}>Weekly report for PDF</Link>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-3">
          <div role="group" aria-label="Period" className="flex rounded-lg border bg-card p-1">
            {PERIODS.map((period) => (
              <button
                key={period}
                type="button"
                aria-pressed={period === months}
                onClick={() => setParams({ months: String(period) }, { replace: true })}
                className={cn(
                  'h-8 rounded-md px-3 text-sm font-medium transition-colors',
                  period === months ? 'bg-primary text-white' : 'hover:bg-muted',
                )}
              >
                {period} months
              </button>
            ))}
          </div>
          {data?.has_records && (
            <p className="max-w-sm text-muted-foreground">
              {formatDate(data.first_day, DAY)} to {formatDate(data.today, DAY)}
              {compared
                ? `, compared with ${formatDate(data.previous_first_day, DAY)} to ${formatDate(data.previous_last_day, DAY)}`
                : `. Your records don't go back far enough to compare.`}
            </p>
          )}
        </div>
      </header>
      {query.isPending ? (
        <div role="status" className="space-y-6">
          <span className="sr-only">Loading analytics</span>
          <Skeleton className="h-28" />
          <Skeleton className="h-96" />
        </div>
      ) : !data ? (
        <ErrorPanel title="Analytics didn't load" error={query.error!} onRetry={() => query.refetch()} />
      ) : !data.has_records ? (
        <div className="max-w-prose rounded-xl border bg-card p-6">
          <p className="font-semibold">There is nothing to chart yet</p>
          <p className="mt-1 text-muted-foreground">
            Charts appear once there are invoices, orders, expenses or stock.{' '}
            {permissions.includes('records.import')
              ? 'Start by adding stock items, or import records from a file.'
              : 'An owner or manager can add them.'}
          </p>
          {permissions.includes('records.import') && (
            <p className="mt-4 flex flex-wrap gap-x-6 gap-y-2 font-medium text-primary-strong">
              <Link to="/stock" className="hover:underline">Add stock</Link>
              <Link to="/agents/administration?do=import_records" className="hover:underline">Import records</Link>
            </p>
          )}
        </div>
      ) : (
        <div className={cn('space-y-10 transition-opacity', query.isPlaceholderData && 'opacity-60')}>
          <Metrics data={data} currency={organisation.currency} />
          <Charts data={data} currency={organisation.currency} />
        </div>
      )}
    </div>
  )
}
