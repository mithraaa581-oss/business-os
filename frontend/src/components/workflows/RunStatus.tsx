import { CircleAlert, CircleCheck, LoaderCircle, TriangleAlert } from 'lucide-react'
import type { WorkflowRun } from '@/types/api'
import { cn } from '@/utils/cn'

const STATUS = {
  running: { label: 'Running now', icon: LoaderCircle, color: 'text-primary' },
  completed: { label: 'Finished', icon: CircleCheck, color: 'text-success' },
  partial: { label: 'Some steps were missed', icon: TriangleAlert, color: 'text-warning' },
  failed: { label: "Didn't work", icon: CircleAlert, color: 'text-critical' },
}

export function RunStatus({ status, className }: { status: WorkflowRun['status']; className?: string }) {
  const { label, icon: Icon, color } = STATUS[status]
  return (
    <span className={cn('inline-flex items-center gap-1.5 font-medium', className)}>
      <Icon aria-hidden className={cn('size-4 shrink-0', color, status === 'running' && 'animate-spin')} />
      {label}
    </span>
  )
}
