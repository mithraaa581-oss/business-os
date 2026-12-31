import { Check, ChevronDown, Copy } from 'lucide-react'
import { useState } from 'react'
import { Proposals } from '@/components/agents/Proposals'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { Button } from '@/components/ui/button'
import { useSession } from '@/hooks/useSession'
import type { Basis, ResultTable, TaskDetail, TaskResult as Result } from '@/types/api'
import { formatNumber, formatTimestamp, formatValue, plural } from '@/utils/format'

const PREVIEW_ROWS = 10
const BASIS: Record<Exclude<Basis, 'record'>, string> = {
  estimate: 'Estimate',
  forecast: 'Forecast',
  recommendation: 'Recommendation',
}

/** Marks anything that is not a plain record. */
function BasisTag({ basis }: { basis: Basis }) {
  if (basis === 'record') return null
  return (
    <span className="rounded bg-primary-soft px-1.5 py-0.5 text-xs font-medium text-primary-strong">
      {BASIS[basis]}
    </span>
  )
}

function DataTable({ table, currency }: { table: ResultTable; currency: string }) {
  const [expanded, setExpanded] = useState(false)
  const rows = expanded ? table.rows : table.rows.slice(0, PREVIEW_ROWS)
  // The first column names the row, so it stays left even when it holds a number.
  const align = (format: string, index: number) =>
    index === 0 || format === 'text' || format === 'date' ? 'text-left' : 'text-right tabular-nums'
  const hasTotals = Object.keys(table.totals).length > 0 && table.rows.length > 1
  return (
    <section>
      <h3 className="mb-2 flex items-center gap-2 font-semibold">
        {table.title}
        <BasisTag basis={table.basis} />
      </h3>
      {table.rows.length === 0 ? (
        <p className="text-muted-foreground">{table.empty}</p>
      ) : (
        <div
          className="overflow-x-auto rounded-lg border"
          tabIndex={0}
          role="region"
          aria-label={table.title}
        >
          <table className="w-full">
            <thead className="bg-background text-sm text-muted-foreground">
              <tr>
                {table.columns.map((column, j) => (
                  <th
                    key={column.key}
                    scope="col"
                    className={`px-4 py-2.5 font-medium whitespace-nowrap ${align(column.format, j)}`}
                  >
                    {column.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="border-t">
                  {table.columns.map((column, j) => (
                    <td
                      key={column.key}
                      className={`px-4 py-2.5 align-top ${align(column.format, j)} ${j === 0 ? 'min-w-40 font-medium' : ''} ${column.format === 'text' ? '' : 'whitespace-nowrap'}`}
                    >
                      {formatValue(row[column.key], column.format, currency)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            {hasTotals && (
              <tfoot>
                <tr className="border-t bg-background font-semibold">
                  {table.columns.map((column, j) => (
                    <td key={column.key} className={`px-4 py-2.5 ${align(column.format, j)}`}>
                      {column.key in table.totals
                        ? formatValue(table.totals[column.key], column.format, currency)
                        : j === 0 && 'Total'}
                    </td>
                  ))}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
      {table.rows.length > PREVIEW_ROWS && (
        <Button variant="link" size="inline" className="mt-2" onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Show fewer' : `Show all ${plural(table.rows.length, 'row')}`}
        </Button>
      )}
    </section>
  )
}

function DraftText({ title, body }: { title: string; body: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')
  const copy = () =>
    navigator.clipboard.writeText(body).then(
      () => setState('copied'),
      () => setState('failed'),
    )
  return (
    <section className="rounded-lg border">
      <header className="flex items-center justify-between gap-3 border-b px-4 py-2">
        <h3 className="font-semibold">{title}</h3>
        <Button variant="ghost" size="sm" onClick={copy}>
          {state === 'copied' ? <Check aria-hidden /> : <Copy aria-hidden />}
          <span aria-live="polite">
            {state === 'copied' ? 'Copied' : state === 'failed' ? 'Select and copy' : 'Copy'}
          </span>
        </Button>
      </header>
      <p className="max-w-prose px-4 py-3 whitespace-pre-wrap">{body}</p>
    </section>
  )
}

function ResultBody({ result, currency }: { result: Result; currency: string }) {
  const sources = Object.entries(result.sources).filter(([, count]) => count > 0)
  return (
    <div className="space-y-6">
      {result.figures.length > 0 && (
        <dl className="flex flex-wrap gap-x-10 gap-y-4">
          {result.figures.map((figure) => (
            <div key={figure.label}>
              <dt className="flex items-center gap-2 text-sm text-muted-foreground">
                {figure.label}
                <BasisTag basis={figure.basis} />
              </dt>
              <dd
                className={`mt-0.5 font-semibold ${figure.format === 'text' ? 'text-lg' : 'text-xl tabular-nums'}`}
              >
                {formatValue(figure.value, figure.format, currency)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {result.recommendations.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold">What to do next</h3>
          <ul className="space-y-2">
            {result.recommendations.map((item) => (
              <li key={item.text} className="max-w-prose">
                {item.text}
              </li>
            ))}
          </ul>
          {result.recommendations.some((item) => item.needs_approval) && (
            <p className="mt-2 text-sm text-muted-foreground">
              These need your decision. Nothing is ordered or sent for you.
            </p>
          )}
        </section>
      )}
      {result.tables.map((table) => (
        <DataTable key={table.title} table={table} currency={currency} />
      ))}
      {result.drafts.map((draft) => (
        <DraftText key={draft.title} {...draft} />
      ))}
      {(result.notes.length > 0 || sources.length > 0) && (
        <footer className="max-w-prose space-y-1.5 border-t pt-4 text-sm text-muted-foreground">
          {result.notes.map((note) => (
            <p key={note}>{note}</p>
          ))}
          {sources.length > 0 && (
            <p>
              Read:{' '}
              {sources
                .map(([name, count]) => `${name.toLowerCase()} (${formatNumber(count)})`)
                .join(', ')}
              .
            </p>
          )}
        </footer>
      )}
    </div>
  )
}

/** The order in which agents supplied what the result is built from. */
function ContributionTrail({ task, currency }: { task: TaskDetail; currency: string }) {
  return (
    <section>
      <h3 className="mb-3 font-semibold">How the agents worked on this</h3>
      <ol>
        {task.contributions.map((part) => (
          <li key={part.id} className="relative flex gap-4 pb-5">
            <span aria-hidden className="absolute top-9 bottom-0 left-[1.125rem] w-px bg-border" />
            <AgentIcon agent={part.agent_key} tile />
            {part.result ? (
              <details className="group min-w-0 flex-1">
                <summary className="flex list-none items-start gap-3 [&::-webkit-details-marker]:hidden">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">
                      {part.agent_name} supplied {lowerFirst(part.title)}
                    </span>
                    <span className="block text-muted-foreground">{part.result.summary}</span>
                  </span>
                  <ChevronDown
                    aria-hidden
                    className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
                  />
                </summary>
                <div className="mt-4 rounded-lg bg-background p-4">
                  <ResultBody result={part.result} currency={currency} />
                </div>
              </details>
            ) : (
              <div>
                <p className="font-medium">
                  {part.agent_name} couldn't supply {lowerFirst(part.title)}
                </p>
                <p className="text-critical">{part.error}</p>
              </div>
            )}
          </li>
        ))}
        <li className="flex gap-4">
          <AgentIcon agent={task.agent_key} tile />
          <div>
            <p className="font-medium">{task.agent_name} combined it into this result</p>
            <p className="text-muted-foreground">Totals were checked before it was saved.</p>
          </div>
        </li>
      </ol>
    </section>
  )
}

function lowerFirst(text: string) {
  return text.charAt(0).toLowerCase() + text.slice(1)
}

export function TaskResult({ task }: { task: TaskDetail }) {
  const { currency, timezone } = useSession().organisation
  return (
    <article aria-labelledby={`task-${task.id}`} className="space-y-6">
      <header>
        <h2 id={`task-${task.id}`} className="max-w-prose text-xl font-semibold">
          {task.result?.summary ?? "This task didn't finish"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {task.title}, for {task.requested_by} on {formatTimestamp(task.created_at, timezone)}
        </p>
      </header>
      {task.error && <p className="text-critical">{task.error}</p>}
      {task.result && <ResultBody result={task.result} currency={currency} />}
      {task.result?.proposals?.length ? (
        <Proposals taskId={task.id} proposals={task.result.proposals} />
      ) : null}
      {task.contributions.length > 0 && <ContributionTrail task={task} currency={currency} />}
    </article>
  )
}
