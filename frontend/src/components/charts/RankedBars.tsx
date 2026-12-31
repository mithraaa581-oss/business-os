import type { ReactNode } from 'react'

export interface RankedRow {
  name: string
  value: number
  /** What is printed at the end of the row. */
  label: string
  previous?: number
  mark?: ReactNode
}

/** Horizontal bars, one per row, with the value always printed. */
export function RankedBars({ rows, color, max }: { rows: RankedRow[]; color: string; max?: number }) {
  const largest = max ?? Math.max(1, ...rows.flatMap((row) => [row.value, row.previous ?? 0]))
  const width = (value: number) => `${(Math.max(0, value) / largest) * 100}%`
  return (
    <ul className="space-y-3">
      {rows.map((row) => (
        <li key={row.name}>
          <div className="flex items-center justify-between gap-4">
            <span className="flex min-w-0 items-center gap-1.5">
              {row.mark}
              <span className="truncate" title={row.name}>{row.name}</span>
            </span>
            <span className="font-semibold whitespace-nowrap tabular-nums">{row.label}</span>
          </div>
          <div aria-hidden className="mt-1.5 space-y-0.5">
            <div className="h-2 rounded-r" style={{ width: width(row.value), background: color }} />
            {row.previous !== undefined && (
              <div className="h-1.5 rounded-r bg-comparison" style={{ width: width(row.previous) }} />
            )}
          </div>
        </li>
      ))}
    </ul>
  )
}
