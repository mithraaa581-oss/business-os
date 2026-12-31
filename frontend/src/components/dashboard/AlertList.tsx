import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, CircleCheck, Info, OctagonAlert, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Panel } from '@/components/shared/Panel'
import { Button, buttonVariants } from '@/components/ui/button'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { Alert, Evidence, Severity } from '@/types/api'
import { formatDate, formatMoney, formatNumber, formatTimestamp, plural } from '@/utils/format'

const SEVERITY: Record<Severity, { label: string; icon: typeof Info; className: string }> = {
  critical: { label: 'Critical', icon: OctagonAlert, className: 'text-critical' },
  warning: { label: 'Warning', icon: TriangleAlert, className: 'text-warning' },
  info: { label: 'Notice', icon: Info, className: 'text-muted-foreground' },
}

const ORIGIN: Record<Alert['origin'], string> = {
  verified: 'Verified record',
  user_provided: 'Entered by your team',
  sample: 'Sample record',
}

const PREVIEW_COUNT = 6

function evidenceText({ value, format }: Evidence, currency: string) {
  if (format === 'money') return formatMoney(value, currency)
  if (format === 'number') return formatNumber(value)
  if (format === 'date') return formatDate(String(value))
  return String(value)
}

/** The task that finishes the problem, once a person has dealt with it. */
const FINISH: Record<string, { task: string; label: string; needs: string[] }> = {
  finance: { task: 'record_payment', label: 'Record a payment', needs: ['records.import', 'finance.view'] },
  inventory: { task: 'update_stock', label: 'Record a delivery', needs: ['records.import'] },
  customer_service: { task: 'resolve_complaint', label: 'Mark as solved', needs: [] },
  compliance: { task: 'complete_requirement', label: 'Mark as done', needs: ['records.import'] },
}

/** What a person can do about it: open the agent that helps, or say they have looked at it. */
function AlertActions({ alert }: { alert: Alert }) {
  const { organisation, permissions } = useSession()
  const client = useQueryClient()
  const review = useMutation({
    mutationFn: () => api.reviewAlert(alert.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ['dashboard'] }),
  })
  if (!permissions.includes('agents.run')) return null
  const agent = alert.action === 'customer_service.satisfaction_report' ? undefined : alert.action?.split('.')[0]
  const finish = agent ? FINISH[agent] : undefined
  return (
    <div className="flex flex-wrap items-center gap-3 pr-5 pb-5 pl-13">
      {alert.action && (
        <Link to={`/agents/${alert.action.replace('.', '?do=')}`} className={buttonVariants({ size: 'sm' })}>
          Work on this
        </Link>
      )}
      {finish && finish.needs.every((need) => permissions.includes(need)) && (
        <Link to={`/agents/${agent}?do=${finish.task}`} className={buttonVariants({ variant: 'outline', size: 'sm' })}>
          {finish.label}
        </Link>
      )}
      {alert.review ? (
        <p className="text-sm text-muted-foreground">
          Reviewed by {alert.review.by}, {formatTimestamp(alert.review.at, organisation.timezone)}
        </p>
      ) : (
        <Button variant="outline" size="sm" disabled={review.isPending} onClick={() => review.mutate()}>
          {review.isPending ? 'Saving…' : 'Mark as reviewed'}
        </Button>
      )}
      {review.error && <p role="alert" className="text-sm text-critical">{review.error.message}</p>}
    </div>
  )
}

function AlertRow({ alert, currency }: { alert: Alert; currency: string }) {
  const { label, icon: Icon, className } = SEVERITY[alert.severity]
  return (
    <li className="border-t">
      <details className="group">
        <summary className="flex list-none items-start gap-3 px-5 py-3.5 hover:bg-background [&::-webkit-details-marker]:hidden">
          <Icon className={`mt-0.5 size-5 shrink-0 ${className}`} aria-hidden />
          <span className="min-w-0 flex-1">
            <span className="block font-medium">
              <span className="sr-only">{label}: </span>
              {alert.title}
            </span>
            <span className="block text-sm text-muted-foreground">{alert.next_step}</span>
          </span>
          <span className="mt-0.5 hidden shrink-0 text-right text-sm text-muted-foreground sm:block">
            {alert.department}
            <span className="block">{alert.review ? 'Reviewed' : 'Open'}</span>
          </span>
          <ChevronDown
            className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
            aria-hidden
          />
        </summary>
        <dl className="flex flex-wrap gap-x-8 gap-y-3 pr-5 pb-4 pl-13 text-sm">
          {[
            ...alert.evidence,
            { label: 'Since', value: alert.since ?? 'Compares recent weeks', format: alert.since ? ('date' as const) : ('text' as const) },
            { label: 'Record type', value: ORIGIN[alert.origin], format: 'text' as const },
          ].map((item) => (
            <div key={item.label}>
              <dt className="text-sm text-muted-foreground">{item.label}</dt>
              <dd className="font-medium">{evidenceText(item, currency)}</dd>
            </div>
          ))}
        </dl>
        <AlertActions alert={alert} />
      </details>
    </li>
  )
}

export function AlertList({ alerts, currency }: { alerts: Alert[]; currency: string }) {
  const [department, setDepartment] = useState('')
  const [expanded, setExpanded] = useState(false)
  const departments = [...new Set(alerts.map((alert) => alert.department))].sort()
  // If a refresh clears the chosen department, fall back to showing everything.
  const active = departments.includes(department) ? department : ''
  const chosen = active ? alerts.filter((alert) => alert.department === active) : alerts
  const matching = [...chosen.filter((alert) => !alert.review), ...chosen.filter((alert) => alert.review)]
  const reviewed = chosen.filter((alert) => alert.review).length
  const shown = expanded ? matching : matching.slice(0, PREVIEW_COUNT)

  return (
    <Panel
      title="Needs attention"
      description={alerts.length ? 'Open an item to see the evidence behind it' : undefined}
      action={
        departments.length > 1 && (
          <select
            aria-label="Filter by department"
            value={active}
            onChange={(event) => setDepartment(event.target.value)}
            className="h-9 rounded-md border border-input bg-card px-2 text-sm"
          >
            <option value="">All departments</option>
            {departments.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        )
      }
    >
      {alerts.length === 0 ? (
        <p className="flex items-center gap-3 border-t px-5 py-8 text-muted-foreground">
          <CircleCheck className="size-5 shrink-0 text-success" aria-hidden />
          No overdue, low-stock, late or unresolved records right now.
        </p>
      ) : (
        <ul>
          {shown.map((alert) => (
            <AlertRow key={alert.id} alert={alert} currency={currency} />
          ))}
        </ul>
      )}
      {matching.length > PREVIEW_COUNT && (
        <div className="border-t px-5 py-3">
          <Button variant="link" size="inline" onClick={() => setExpanded(!expanded)}>
            {expanded ? 'Show fewer' : `Show all ${plural(matching.length, 'item')}`}
          </Button>
          {!expanded && reviewed > 0 && (
            <span className="ml-3 text-sm text-muted-foreground">{reviewed} reviewed, at the end of the list</span>
          )}
        </div>
      )}
    </Panel>
  )
}
