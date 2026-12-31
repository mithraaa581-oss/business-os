import { useState, type ReactNode } from 'react'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { cn } from '@/utils/cn'

export interface TableView {
  columns: string[]
  /** Already formatted. The first cell names the row. */
  rows: string[][]
}

/** A titled chart that can always be read as a table instead. */
export function ChartPanel({ title, description, table, empty, className, children }: {
  title: string
  description?: string
  table: TableView
  /** Said in place of the chart when there is nothing to plot. */
  empty?: string | false
  className?: string
  children: ReactNode
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <Panel
      title={title}
      description={description}
      className={className}
      action={
        !empty && (
          <Button
            variant="outline"
            size="sm"
            aria-label={`${title}: view as ${asTable ? 'chart' : 'table'}`}
            onClick={() => setAsTable(!asTable)}
          >
            {asTable ? 'Chart' : 'Table'}
          </Button>
        )
      }
    >
      <div className="flex flex-1 flex-col px-5 pb-5">
        {empty ? (
          <p className="text-muted-foreground">{empty}</p>
        ) : asTable ? (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={title}>
            <table className="w-full">
              <thead className="border-b text-sm text-muted-foreground">
                <tr>
                  {table.columns.map((column, i) => (
                    <th
                      key={column}
                      scope="col"
                      className={cn('py-2 font-medium', i ? 'pl-4 text-right' : 'text-left')}
                    >
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {table.rows.map((row) => (
                  <tr key={row[0]} className="border-b last:border-0">
                    {row.map((cell, i) =>
                      i ? (
                        <td key={i} className="py-2 pl-4 text-right">{cell}</td>
                      ) : (
                        <th key={i} scope="row" className="py-2 text-left font-medium">{cell}</th>
                      ),
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          children
        )}
      </div>
    </Panel>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-2">
          <span className="size-2.5 rounded-sm" style={{ background: item.color }} />
          {item.label}
        </li>
      ))}
    </ul>
  )
}
