import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import type { MonthTotals } from '@/types/api'
import { formatDate, formatMoney, formatMoneyShort } from '@/utils/format'

const SERIES = [
  { key: 'sales', label: 'Invoiced sales', color: 'var(--color-primary)' },
  { key: 'expenses', label: 'Operating expenses', color: 'var(--color-secondary)' },
] as const

export function SalesTrend({ trend, currency }: { trend: MonthTotals[]; currency: string }) {
  const [asTable, setAsTable] = useState(false)
  const rows = trend.map((month) => ({
    name: formatDate(month.month, { month: 'short' }),
    sales: Number(month.sales),
    expenses: Number(month.expenses),
  }))
  const unfinished = trend.find((month) => month.partial)
  const partial = unfinished && formatDate(unfinished.month, { month: 'long' })
  return (
    <Panel
      title="Sales and expenses"
      description={`${partial ? `${partial} is to date. ` : ''}Stock purchases are not included in expenses.`}
      action={
        <Button variant="outline" size="sm" onClick={() => setAsTable(!asTable)}>
          {asTable ? 'View as chart' : 'View as table'}
        </Button>
      }
    >
      <div className="flex flex-1 flex-col px-5 pb-5">
        {asTable ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <th className="py-2 font-medium">Month</th>
                  {SERIES.map((series) => (
                    <th key={series.key} className="py-2 pl-4 text-right font-medium">
                      {series.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {rows.map((row) => (
                  <tr key={row.name} className="border-b last:border-0">
                    <th scope="row" className="py-2.5 text-left font-medium">
                      {row.name}
                    </th>
                    <td className="py-2.5 pl-4 text-right">{formatMoney(row.sales, currency)}</td>
                    <td className="py-2.5 pl-4 text-right">{formatMoney(row.expenses, currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <>
            <ul className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-sm">
              {SERIES.map((series) => (
                <li key={series.key} className="flex items-center gap-2">
                  <span className="size-2.5 rounded-sm" style={{ background: series.color }} />
                  {series.label}
                </li>
              ))}
            </ul>
            <div className="min-h-64 flex-1">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rows} barGap={2} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke="var(--color-border)" />
                  <XAxis
                    dataKey="name"
                    interval={0}
                    tickLine={false}
                    axisLine={{ stroke: 'var(--color-border)' }}
                    tick={{ fill: 'var(--color-muted-foreground)', fontSize: 12 }}
                  />
                  <YAxis
                    width={52}
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(value: number) => formatMoneyShort(value, currency)}
                    tick={{ fill: 'var(--color-muted-foreground)', fontSize: 12 }}
                  />
                  <Tooltip
                    cursor={{ fill: 'var(--color-muted)', opacity: 0.6 }}
                    formatter={(value) => formatMoney(Number(value), currency)}
                    contentStyle={{
                      borderRadius: 8,
                      borderColor: 'var(--color-border)',
                      fontSize: 13,
                    }}
                    itemStyle={{ color: 'var(--color-foreground)' }}
                    labelStyle={{ fontWeight: 600 }}
                  />
                  {SERIES.map((series) => (
                    <Bar
                      key={series.key}
                      dataKey={series.key}
                      name={series.label}
                      fill={series.color}
                      maxBarSize={24}
                      radius={[4, 4, 0, 0]}
                      isAnimationActive={false}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        )}
      </div>
    </Panel>
  )
}
