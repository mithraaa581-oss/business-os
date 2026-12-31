import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Plus, RotateCcw, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { SelectField } from '@/components/ui/field'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Outcome, Scenario, ScenarioResult, Simulation } from '@/types/api'
import { cn } from '@/utils/cn'
import { formatDate, formatMoney, formatNumber, plural } from '@/utils/format'

const START: Scenario = {
  name: 'My scenario', demand: 0, supplier_prices: 0, operating_costs: 0, complaints: 0, unavailable_item_id: null,
}
const LEVERS = [
  { key: 'demand', label: 'Customer demand', min: -60, max: 100 },
  { key: 'supplier_prices', label: 'Supplier prices', min: -30, max: 60 },
  { key: 'operating_costs', label: 'Operating costs', min: -30, max: 60 },
  { key: 'complaints', label: 'Customer complaints', min: -50, max: 200 },
] as const
const MAX_SAVED = 2

const RISK = {
  low: { label: 'Low risk', className: 'bg-success/10 text-success-strong' },
  medium: { label: 'Medium risk', className: 'bg-warning/12 text-warning-strong' },
  high: { label: 'High risk', className: 'bg-critical/10 text-critical' },
}

function RiskBadge({ risk }: { risk: ScenarioResult['risk'] }) {
  return (
    <span className={cn('rounded-full px-2.5 py-0.5 text-sm font-semibold whitespace-nowrap', RISK[risk].className)}>
      {RISK[risk].label}
    </span>
  )
}

const signed = (value: number) => `${value > 0 ? '+' : ''}${formatNumber(value)}%`

function presets(items: Simulation['items']): Scenario[] {
  return [
    { ...START, name: 'Sales fall 20%', demand: -20 },
    { ...START, name: 'Supplier prices rise 10%', supplier_prices: 10 },
    { ...START, name: 'Demand grows 25%', demand: 25 },
    { ...START, name: 'Operating costs rise 15%', operating_costs: 15 },
    { ...START, name: 'Complaints rise 50%', complaints: 50 },
    ...(items[0] ? [{ ...START, name: `No ${items[0].name}`.slice(0, 60), unavailable_item_id: items[0].id }] : []),
  ]
}

const same = (a: Scenario, b: Scenario) => LEVERS.every(({ key }) => a[key] === b[key]) && a.unavailable_item_id === b.unavailable_item_id

function Comparison({ base, results, currency, onRemove }: {
  base: Outcome
  results: ScenarioResult[]
  currency: string
  onRemove: (index: number) => void
}) {
  const money = (value: string | null) => (value === null ? '–' : formatMoney(value, currency, true))
  const rows: { label: string; show: (o: Outcome) => string; value: (o: Outcome) => number; up: boolean; strong?: boolean }[] = [
    { label: 'Sales', show: (o) => money(o.sales), value: (o) => Number(o.sales), up: true },
    { label: 'Cost of goods', show: (o) => money(o.goods), value: (o) => Number(o.goods), up: false },
    { label: 'Operating costs', show: (o) => money(o.operating), value: (o) => Number(o.operating), up: false },
    ...(base.wages === null
      ? []
      : [{ label: 'Wages', show: (o: Outcome) => money(o.wages), value: (o: Outcome) => Number(o.wages), up: false }]),
    { label: 'Profit', show: (o) => money(o.profit), value: (o) => Number(o.profit), up: true, strong: true },
    { label: 'Items that run out too soon', show: (o) => formatNumber(o.items_at_risk), value: (o) => o.items_at_risk, up: false },
    { label: 'Orders to handle', show: (o) => formatNumber(o.orders), value: (o) => Number(o.orders), up: true },
    { label: 'Complaints', show: (o) => formatNumber(o.complaints), value: (o) => Number(o.complaints), up: false },
  ]
  const last = results.length - 1
  return (
    <div className="overflow-x-auto border-t" tabIndex={0} role="region" aria-label="Scenario comparison">
      <table className="w-full">
        <thead className="text-sm">
          <tr className="border-b bg-background align-bottom">
            <th scope="col" className="px-5 py-3 text-left font-medium text-muted-foreground">Average month</th>
            <th scope="col" className="px-4 py-3 text-right font-semibold">Now</th>
            {results.map((result, i) => (
              <th key={i} scope="col" className="px-4 py-3 text-right font-semibold">
                <span className="inline-flex items-center gap-1">
                  {result.scenario.name}
                  {i < last && (
                    <button
                      type="button"
                      aria-label={`Remove ${result.scenario.name}`}
                      onClick={() => onRemove(i)}
                      className="grid size-6 place-items-center rounded text-muted-foreground hover:bg-muted"
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  )}
                </span>
                <span className="mt-1.5 block"><RiskBadge risk={result.risk} /></span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {rows.map((row) => (
            <tr key={row.label} className={cn('border-b last:border-0', row.strong && 'bg-primary-soft font-semibold')}>
              <th scope="row" className={cn('px-5 py-2.5 text-left', row.strong ? 'font-semibold' : 'font-medium')}>{row.label}</th>
              <td className="px-4 py-2.5 text-right">{row.show(base)}</td>
              {results.map(({ outcome }, i) => {
                const change = row.value(outcome) - row.value(base)
                return (
                  <td key={i} className="px-4 py-2.5 text-right">
                    <span className={cn(change && (change > 0 === row.up ? 'text-success-strong' : 'text-critical'))}>
                      {row.show(outcome)}
                    </span>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Try a change on an average month. The backend does the sums, and no record is touched. */
export function Simulator() {
  const { currency } = useSession().organisation
  const [current, setCurrent] = useState<Scenario>({ ...START, name: 'Sales fall 20%', demand: -20 })
  const [saved, setSaved] = useState<Scenario[]>([])
  const wanted = [...saved, current]
  // Sliders move faster than the server needs to answer.
  const key = JSON.stringify(wanted)
  const [asked, setAsked] = useState(key)
  useEffect(() => {
    const timer = setTimeout(() => setAsked(key), 200)
    return () => clearTimeout(timer)
  }, [key])
  const query = useQuery({
    queryKey: ['simulator', asked],
    queryFn: () => api.simulate(JSON.parse(asked) as Scenario[]),
    placeholderData: keepPreviousData,
  })
  const { data } = query
  const change = (next: Partial<Scenario>) => setCurrent((now) => ({ ...now, ...next, name: 'My scenario' }))
  const result = data?.results.at(-1)
  const untouched = same(current, START)

  return (
    <div className="space-y-6">
      <header>
        <h1 className="page-title">What-if simulator</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          See what a change would do to an average month. These are hypothetical sums, not predictions,
          and nothing in your records changes.
        </p>
      </header>
      {query.isPending ? (
        <div role="status"><span className="sr-only">Loading the simulator</span><Skeleton className="h-96" /></div>
      ) : !data ? (
        <ErrorPanel title="The simulator didn't load" error={query.error!} onRetry={() => query.refetch()} />
      ) : !data.ready || !data.baseline ? (
        <section className="max-w-prose rounded-xl border bg-card p-6">
          <h2 className="text-lg font-semibold">There isn't enough to work with yet</h2>
          <p className="mt-1 text-muted-foreground">
            The simulator needs at least two weeks of invoices or orders.{' '}
            <Link to="/agents/administration?do=import_records" className="font-medium text-primary-strong hover:underline">
              Import records
            </Link>
          </p>
        </section>
      ) : (
        <div className="grid items-start gap-6 xl:grid-cols-[22rem_minmax(0,1fr)]">
          <section aria-label="Scenario" className="rounded-xl border bg-card p-5 xl:sticky xl:top-20">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">What changes?</h2>
              <Button variant="outline" size="sm" disabled={untouched && !saved.length} onClick={() => { setCurrent(START); setSaved([]) }}>
                <RotateCcw aria-hidden />
                Reset
              </Button>
            </div>
            <ul aria-label="Examples" className="mt-4 flex flex-wrap gap-2">
              {presets(data.items).map((preset) => (
                <li key={preset.name}>
                  <button
                    type="button"
                    aria-pressed={same(preset, current)}
                    onClick={() => setCurrent(preset)}
                    className="rounded-md border px-2.5 py-1 text-left text-sm hover:bg-muted aria-pressed:border-primary aria-pressed:bg-primary-soft aria-pressed:font-medium"
                  >
                    {preset.name}
                  </button>
                </li>
              ))}
            </ul>
            <div className="mt-6 space-y-5">
              {LEVERS.map(({ key: lever, label, min, max }) => (
                <div key={lever}>
                  <label htmlFor={lever} className="flex justify-between text-sm font-medium">
                    {label}
                    <output className="font-semibold tabular-nums">{signed(current[lever])}</output>
                  </label>
                  <input
                    id={lever}
                    type="range"
                    min={min}
                    max={max}
                    step={5}
                    value={current[lever]}
                    aria-valuetext={signed(current[lever])}
                    onChange={(event) => change({ [lever]: Number(event.target.value) })}
                    className="mt-2 w-full cursor-pointer accent-primary"
                  />
                </div>
              ))}
              <SelectField
                label="An item you can't get"
                value={current.unavailable_item_id ?? ''}
                onChange={(event) => change({ unavailable_item_id: Number(event.target.value) || null })}
              >
                <option value="">None</option>
                {data.items.map((item) => (
                  <option key={item.id} value={item.id}>{item.name} ({formatNumber(item.share)}% of sales)</option>
                ))}
              </SelectField>
            </div>
            <Button
              variant="outline"
              className="mt-5 w-full"
              disabled={untouched || saved.length >= MAX_SAVED}
              onClick={() => { setSaved([...saved, current]); setCurrent(START) }}
            >
              <Plus aria-hidden />
              Keep it and compare another
            </Button>
            {saved.length >= MAX_SAVED && <p className="mt-2 text-sm text-muted-foreground">You can compare three at a time.</p>}
          </section>

          <div className={cn('min-w-0 space-y-6 transition-opacity', query.isPlaceholderData && 'opacity-70')} aria-live="polite">
            {query.isError && <ErrorPanel title="This couldn't be worked out" error={query.error} onRetry={() => query.refetch()} />}
            <Panel title="What it would do" description="Hypothetical. Green is better than now, red is worse.">
              <Comparison
                base={data.baseline}
                results={data.results}
                currency={currency}
                onRemove={(i) => setSaved(saved.filter((_, at) => at !== i))}
              />
            </Panel>
            {result && (
              <Panel title={result.scenario.name} action={<RiskBadge risk={result.risk} />}>
                <div className="grid gap-6 border-t p-5 lg:grid-cols-2">
                  <div>
                    <h3 className="font-semibold">Why this level</h3>
                    <ul className="mt-2 list-disc space-y-1 pl-5">
                      {result.reasons.map((reason) => <li key={reason}>{reason}</li>)}
                    </ul>
                    {result.newly_at_risk.length > 0 && (
                      <>
                        <h3 className="mt-5 font-semibold">Items that would run out too soon</h3>
                        <ul className="mt-2 space-y-1">
                          {result.newly_at_risk.map((item) => (
                            <li key={item.item}>
                              <span className="font-medium">{item.item}</span>
                              <span className="block text-sm text-muted-foreground">
                                Lasts {plural(item.days_then ?? 0, 'day')} instead of {formatNumber(item.days_now ?? 0)}. A delivery takes {formatNumber(item.lead_days)}.
                              </span>
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                  </div>
                  <div>
                    <h3 className="font-semibold">What to do about it</h3>
                    <ul className="mt-2 space-y-3">
                      {result.advice.map((item) => (
                        <li key={item.text}>
                          {item.text}
                          {item.target && (
                            <Link
                              to={`/agents/${item.target.replace('.', '?do=')}`}
                              className="block font-medium text-primary-strong hover:underline"
                            >
                              Open the agent for this
                            </Link>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </Panel>
            )}
            <details className="rounded-xl border bg-card px-5 py-4">
              <summary className="font-semibold">How it is worked out</summary>
              <p className="mt-2 text-muted-foreground">
                Records from {formatDate(data.first_day)} to {formatDate(data.last_day)}. Fixed sums, no AI.
              </p>
              <ul className="mt-2 max-w-prose list-disc space-y-1 pl-5">
                {data.assumptions.map((text) => <li key={text}>{text}</li>)}
              </ul>
            </details>
          </div>
        </div>
      )}
    </div>
  )
}
