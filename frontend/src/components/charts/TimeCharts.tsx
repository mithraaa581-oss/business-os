import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from 'recharts'
import { Legend } from './ChartPanel'

export interface Series {
  key: string
  label: string
  color: string
}
type Row = { name: string } & Record<string, string | number>
type Format = (value: number) => string

const TICK = { fill: 'var(--color-muted-foreground)', fontSize: 12 }

/** Values first, because the reader already knows the series from the legend. */
function ChartTooltip({ active, payload, label, format }: Partial<TooltipContentProps> & { format: Format }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border bg-card px-3 py-2 shadow-[0_6px_20px_rgb(23_32_51/0.12)]">
      <p className="mb-1 text-sm text-muted-foreground">{label}</p>
      {payload.map((item) => (
        <p key={String(item.dataKey)} className="flex items-center gap-2">
          <span aria-hidden className="h-0.5 w-3.5 rounded-full" style={{ background: item.color }} />
          <span className="font-semibold tabular-nums">{format(Number(item.value))}</span>
          <span className="text-sm text-muted-foreground">{item.name}</span>
        </p>
      ))}
    </div>
  )
}

const axes = (short: Format, whole: boolean) => [
  <CartesianGrid key="grid" vertical={false} stroke="var(--color-border)" />,
  <XAxis
    key="x"
    dataKey="name"
    tickLine={false}
    axisLine={{ stroke: 'var(--color-border)' }}
    tick={TICK}
    minTickGap={12}
  />,
  <YAxis
    key="y"
    width={48}
    tickLine={false}
    axisLine={false}
    allowDecimals={!whole}
    tickFormatter={short}
    tick={TICK}
  />,
]

export function ColumnChart({ rows, series, format, short = format, whole = false }: {
  rows: Row[]
  series: Series[]
  format: Format
  short?: Format
  /** True for counts, so the axis never shows halves. */
  whole?: boolean
}) {
  return (
    <>
      {series.length > 1 && <Legend items={series} />}
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} barGap={2} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
            {axes(short, whole)}
            <Tooltip
              cursor={{ fill: 'var(--color-muted)', opacity: 0.6 }}
              content={(props) => <ChartTooltip {...props} format={format} />}
            />
            {series.map((item) => (
              <Bar
                key={item.key}
                dataKey={item.key}
                name={item.label}
                fill={item.color}
                maxBarSize={24}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  )
}

export function LineChart({ rows, series, format, short = format }: {
  rows: Row[]
  series: Series
  format: Format
  short?: Format
}) {
  return (
    <div className="h-64">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          {axes(short, false)}
          <Tooltip
            cursor={{ stroke: 'var(--color-comparison)' }}
            content={(props) => <ChartTooltip {...props} format={format} />}
          />
          <Area
            dataKey={series.key}
            name={series.label}
            stroke={series.color}
            strokeWidth={2}
            fill={series.color}
            fillOpacity={0.1}
            dot={{ r: 4, fill: series.color, fillOpacity: 1, stroke: 'var(--color-card)', strokeWidth: 2 }}
            activeDot={{ r: 5, stroke: 'var(--color-card)', strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}
