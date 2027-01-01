import {
  ChartColumn,
  ClipboardCheck,
  Compass,
  FileText,
  FolderOpen,
  GitFork,
  History,
  LayoutDashboard,
  Network,
  Radar,
  SlidersHorizontal,
  Workflow,
} from 'lucide-react'
import type { ComponentType } from 'react'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'

interface Page {
  label: string
  icon: ComponentType<{ className?: string }>
  to: string
  /** Left out for roles without this permission. */
  needs?: string
}

export const SECTIONS: { title: string; pages: Page[] }[] = [
  {
    title: 'Command centre',
    pages: [
      { label: 'Overview', icon: LayoutDashboard, to: '/' },
      { label: 'BIZIQ assistant', icon: BiziqIcon, to: '/assistant' },
      { label: 'Agent collaboration', icon: GitFork, to: '/collaboration', needs: 'agents.run' },
      { label: 'Autopilot', icon: Radar, to: '/autopilot', needs: 'approvals.decide' },
    ],
  },
  {
    title: 'Work',
    pages: [
      { label: 'Agent network', icon: Network, to: '/agents' },
      { label: 'Workflows', icon: Workflow, to: '/workflows' },
      { label: 'Approvals', icon: ClipboardCheck, to: '/approvals' },
      { label: 'Files', icon: FolderOpen, to: '/files', needs: 'records.import' },
    ],
  },
  {
    title: 'Insight',
    pages: [
      { label: 'Analytics', icon: ChartColumn, to: '/analytics' },
      { label: 'What-if simulator', icon: SlidersHorizontal, to: '/simulator', needs: 'finance.view' },
      { label: 'Weekly report', icon: FileText, to: '/report' },
      { label: 'Audit history', icon: History, to: '/audit', needs: 'activity.view' },
    ],
  },
  { title: 'Help', pages: [{ label: 'Guide', icon: Compass, to: '/guide' }] },
]
