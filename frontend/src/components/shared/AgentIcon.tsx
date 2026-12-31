import {
  Archive,
  Boxes,
  ChartNoAxesCombined,
  FileCheck2,
  Headset,
  Landmark,
  Megaphone,
  ShieldAlert,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'
import { cn } from '@/utils/cn'

const ICONS: Record<string, LucideIcon> = {
  administration: Archive,
  finance: Landmark,
  customer_service: Headset,
  inventory: Boxes,
  hr: UsersRound,
  compliance: FileCheck2,
  sales_marketing: Megaphone,
  business_intelligence: ChartNoAxesCombined,
  risk: ShieldAlert,
}

/** `tile` sets the icon on a tint of the agent's own colour. */
export function AgentIcon({ agent, tile, className }: { agent: string; tile?: boolean; className?: string }) {
  const Icon = ICONS[agent] ?? Boxes
  const color = `var(--color-agent-${agent})`
  if (!tile) return <Icon aria-hidden className={cn('size-5 shrink-0', className)} style={{ color }} />
  return (
    <span
      aria-hidden
      className={cn('grid size-9 shrink-0 place-items-center rounded-lg', className)}
      style={{ color, background: `color-mix(in srgb, ${color} 11%, white)` }}
    >
      <Icon className="size-[55%]" />
    </span>
  )
}
