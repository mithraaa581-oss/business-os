import { useQuery } from '@tanstack/react-query'
import { api } from '@/services/api'

/** What is waiting for this person: critical alerts, and approvals they can decide or send. */
export function useAttention() {
  const dashboard = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard, refetchInterval: 60_000 })
  const approvals = useQuery({ queryKey: ['approvals'], queryFn: api.approvals, refetchInterval: 60_000 })
  const alerts = dashboard.data?.alerts.filter((alert) => alert.severity === 'critical' && !alert.review) ?? []
  const mine = approvals.data?.filter((item) => item.can_decide) ?? []
  const toDecide = mine.filter((item) => item.status === 'pending')
  const toSend = mine.filter((item) => item.status === 'approved')
  return {
    alerts,
    toDecide,
    toSend,
    waiting: toDecide.length + toSend.length,
    count: alerts.length + toDecide.length + toSend.length,
    /** False when something couldn't be checked, so "nothing" is never claimed wrongly. */
    known: Boolean(dashboard.data && approvals.data),
    failed: dashboard.isError || approvals.isError,
  }
}
