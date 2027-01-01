/** Shapes returned by the backend. Money arrives as a decimal string. */

export interface Session {
  full_name: string
  email: string
  role: string
  permissions: string[]
  organisation: {
    id: number
    name: string
    currency: string
    timezone: string
    is_demo: boolean
  }
  /** While visiting the demo: the visitor's own business, which they can go back to. */
  home: string | null
}

export interface RegisterInput {
  organisation_name: string
  currency: string
  timezone: string
  full_name: string
  email: string
  password: string
}

export type Severity = 'critical' | 'warning' | 'info'

export interface Evidence {
  label: string
  value: string | number
  format: 'text' | 'money' | 'number' | 'date'
}

export interface Alert {
  id: string
  kind: string
  severity: Severity
  department: string
  agent_key: string
  title: string
  evidence: Evidence[]
  next_step: string
  origin: 'verified' | 'user_provided' | 'sample'
  /** The day the rule was first met, when the records show it. */
  since: string | null
  /** The "agent.capability" that helps with it. */
  action: string | null
  review: { by: string; at: string } | null
}

export interface Health {
  score: number | null
  parts: {
    key: string
    label: string
    score: number | null
    basis: string
    finding: string | null
    advice: string | null
    action: string | null
  }[]
}

export interface HealthPoint {
  on: string
  score: number
  parts: Record<string, number>
}

export interface Fact {
  label: string
  value: string | number
  format: 'money' | 'number'
  detail: string
}

export interface MonthTotals {
  month: string
  sales: string
  expenses: string
  partial: boolean
}

export interface ExpenseComparison {
  current_from: string
  current_to: string
  previous_from: string
  previous_to: string
  categories: { category: string; current: string; previous: string }[]
}

export interface Dashboard {
  today: string
  generated_at: string
  has_records: boolean
  health: Health
  briefing: Fact[]
  alerts: Alert[]
  finance: { trend: MonthTotals[]; expenses: ExpenseComparison } | null
}

export interface Agent {
  key: string
  name: string
  department: string
  purpose: string
  capability_count: number
  completed: number
  failed: number
  last_run_at: string | null
  /** Keys of the agents it exchanges tasks with. */
  works_with: string[]
}

export interface InputField {
  name: string
  label: string
  widget: 'text' | 'number' | 'date' | 'select' | 'textarea' | 'csv'
  required: boolean
  default: string | number | null
  hint: string | null
  options: { value: string; label: string }[]
  /** For CSV files: the columns each kind of file needs. */
  columns: Record<string, { required: string[]; optional: string[] }> | null
}

export interface Capability {
  key: string
  title: string
  description: string
  allowed: boolean
  asks: string[]
  fields: InputField[]
}

export interface AgentDetail extends Agent {
  capabilities: Capability[]
}

export type ValueFormat = 'text' | 'money' | 'number' | 'percent' | 'date'
export type Basis = 'record' | 'estimate' | 'forecast' | 'recommendation'
export type Value = string | number | null

export interface ResultTable {
  title: string
  columns: { key: string; label: string; format: ValueFormat }[]
  rows: Record<string, Value>[]
  totals: Record<string, Value>
  basis: Basis
  empty: string
}

export interface TaskResult {
  summary: string
  figures: { label: string; value: Value; format: ValueFormat; basis: Basis }[]
  tables: ResultTable[]
  drafts: { title: string; body: string }[]
  recommendations: { text: string; needs_approval: boolean }[]
  /** Missing from results stored before approvals existed. */
  proposals?: Proposal[]
  notes: string[]
  sources: Record<string, number>
}

export interface TaskSummary {
  id: number
  agent_key: string
  capability: string
  title: string
  status: 'pending' | 'running' | 'waiting_approval' | 'completed' | 'failed' | 'cancelled'
  requested_by: string
  summary: string | null
  created_at: string
}

export interface TaskDetail extends TaskSummary {
  agent_name: string
  inputs: Record<string, Value>
  priority: string
  attempts: number
  duration_ms: number | null
  error: string | null
  result: TaskResult | null
  contributions: TaskDetail[]
}

export interface TaskPage {
  items: TaskSummary[]
  next_before: number | null
}

export interface ActivityPage {
  items: {
    id: number
    actor_type: string
    actor_name: string
    action: string
    summary: string
    created_at: string
  }[]
  next_before: number | null
}

export interface AiStatus {
  state: 'connected' | 'not_configured' | 'error'
  provider: 'Claude' | 'Gemini'
  company: string
  model: string
  message: string
  can_solve: boolean // a described problem can start, by rules if the model fails
}

export interface AssistantRequestSummary {
  id: number
  question: string
  /** A problem to act on, not only a question. */
  solve: boolean
  status: 'running' | 'completed' | 'failed'
  created_at: string
}

/** Something BIZIQ put on the Approvals page for a problem. */
export interface SolveAction {
  approval_id: number
  title: string
  reason: string
  already_there: boolean
  status: 'pending' | 'approved' | 'done' | 'rejected'
  /** The message itself, for people who may decide. */
  body: string | null
  can_decide: boolean
}

/** Where the reply to an emailed problem is. Waiting means it waits for a decision. */
export type ReplyState = 'working' | 'waiting' | 'sent' | 'failed'

export interface AssistantRequest extends AssistantRequestSummary {
  answer: string | null
  error: string | null
  model: string | null
  plan: { agent: string; name: string; why: string }[]
  actions: SolveAction[]
  /** What those items are about, from today's records. */
  worth: { label: string; value: string; format: 'money' | 'number' }[]
  tasks: TaskDetail[]
  /** Null when the problem wasn't emailed. */
  reply: ReplyState | null
  /** The questions it follows up, oldest first. */
  earlier: AssistantRequestSummary[]
}

/** Something an agent prepared that a person can send for approval. */
export interface Proposal {
  kind: string
  subject: string
  title: string
}

export interface Approval {
  id: number
  kind: 'purchase_order' | 'payment_reminder' | 'complaint_reply' | 'supplier_query' | 'delivery_chase' | 'leave_request'
  kind_label: string
  task_id: number
  capability: string
  impact: string
  subject: string
  title: string
  status: 'pending' | 'approved' | 'rejected' | 'done'
  /** off: people send it themselves. test: everything goes to email_test_to. */
  email_mode: 'off' | 'test' | 'live'
  email_test_to: string | null
  agent_key: string
  requested_by: string
  created_at: string
  decided_by: string | null
  decided_at: string | null
  note: string | null
  /** Set when Autopilot asked for it. */
  reason: string | null
  suggested_by: 'Autopilot' | 'BIZIQ' | null
  can_decide: boolean
  facts: [label: string, value: string][]
  to: string | null
  body: string | null
  lines: { item: string; quantity: string; cost: string | null }[]
  total: string | null
}

/** Chosen weekdays (0 is Monday) or one day of the month, at a local time (HH:MM). */
export interface Schedule {
  weekdays: number[]
  monthday: number | null
  at: string
}

export interface StepInput {
  target: string
  inputs: Record<string, Value>
  send_for_approval: boolean
}

export interface WorkflowStep extends StepInput {
  agent_key: string
  title: string
}

export interface RunStep extends WorkflowStep {
  status: 'waiting' | 'running' | 'completed' | 'failed' | 'skipped'
  task_id: number | null
  summary: string | null
  note: string | null
  sent: number
}

export interface WorkflowRun {
  id: number
  trigger: 'person' | 'schedule'
  status: 'running' | 'completed' | 'partial' | 'failed'
  started_at: string
  finished_at: string | null
  steps: RunStep[]
}

export interface Workflow {
  id: number
  name: string
  owner: string
  steps: WorkflowStep[]
  schedule: Schedule | null
  is_active: boolean
  next_run_at: string | null
  can_edit: boolean
  can_stop: boolean
  last_run: WorkflowRun | null
}

export interface WorkflowDetail extends Workflow {
  runs: WorkflowRun[]
}

export interface WorkflowInput {
  name: string
  steps: StepInput[]
  schedule: Schedule | null
}

export interface StepOption {
  target: string
  agent_key: string
  title: string
  description: string
  proposes: boolean
  fields: InputField[]
}

export interface WorkflowTemplate extends WorkflowInput {
  key: string
  description: string
}

export interface WorkflowOptions {
  steps: StepOption[]
  templates: WorkflowTemplate[]
}

export interface Analytics {
  months: number
  first_day: string
  today: string
  previous_first_day: string
  previous_last_day: string
  has_records: boolean
  metrics: {
    key: string
    label: string
    value: string | number
    /** Null when the records don't go back far enough to compare. */
    previous: string | number | null
    format: 'money' | 'number'
    better: 'up' | 'down'
  }[]
  /** Null when the user may not see monetary records. */
  money: {
    sales: { month: string; sales: string; previous: string | null }[]
    products: { name: string; quantity: string; sales: string; margin: string }[]
    customers: { name: string; invoices: number; sales: string }[]
    cash: { month: string; money_in: string; money_out: string }[]
    expenses: { category: string; current: string; previous: string | null }[]
    stock_value: { on: string; value: string }[]
    profit: { month: string; margin: string; expenses: string; profit: string }[]
    owed: { label: string; invoices: number; owed: string }[]
    turnover: string | null
  } | null
  stock_cover: { item: string; on_hand: string; days: number | null; low: boolean }[]
  usage_days: number
  suppliers: { name: string; orders: number; on_time: number; percent: number }[]
  complaints: { month: string; opened: number; resolved: number }[]
  days_to_resolve: string | null
  agents: { agent_key: string; name: string; completed: number; failed: number }[]
  workflows: { runs: number; completed: number; partial: number; failed: number; collaborations: number }
}

export interface AutopilotRun {
  id: number
  trigger: 'person' | 'watch'
  status: 'running' | 'completed' | 'failed'
  alerts: Alert[]
  decisions: {
    alert_ids: string[]
    outcome: 'sent' | 'needs_person' | 'watch'
    reason: string
    next_step: string | null
    title: string | null
    approval_status: Approval['status'] | null
  }[]
  summary: string | null
  error: string | null
  model: string | null
  started_by: string
  started_at: string
  finished_at: string | null
  tasks: TaskSummary[]
}

export interface Impact {
  warnings: number
  prepared: number
  by_autopilot: number
  accepted: number
  rejected: number
  orders_sent: number
  reminders_sent: number
  replies_sent: number
  deliveries_chased: number
  problems: number
  seconds_to_solution: number | null
  minutes_to_ready: number | null
  /** Null when the user may not see monetary records. */
  money: { chased: string; collected: string; ordered: string; questioned: string } | null
}

export interface Autopilot {
  is_active: boolean
  owner: string | null
  next_check_at: string | null
  check_minutes: number
  daily_limit: number
  runs: AutopilotRun[]
  impact: Impact
}

/** What this organisation has already set up. */
export type GuideProgress = Record<
  'suppliers' | 'stock' | 'customers' | 'invoices' | 'task' | 'approval' | 'autopilot',
  boolean
>

export interface WorkflowPlan {
  plan: WorkflowInput & { explanation: string }
  model: string
}

export interface Scenario {
  name: string
  demand: number
  supplier_prices: number
  operating_costs: number
  complaints: number
  unavailable_item_id: number | null
}

export interface Outcome {
  sales: string
  goods: string
  operating: string
  /** Null when the user may not see salaries. */
  wages: string | null
  profit: string
  margin: string | null
  items_at_risk: number
  orders: string
  complaints: string
  complaint_days: string | null
}

export interface ScenarioResult {
  scenario: Scenario
  outcome: Outcome
  risk: 'low' | 'medium' | 'high'
  reasons: string[]
  advice: { text: string; target: string | null }[]
  newly_at_risk: { item: string; days_now: number | null; days_then: number | null; lead_days: number }[]
}

export interface Simulation {
  ready: boolean
  first_day: string
  last_day: string
  baseline: Outcome | null
  items: { id: number; name: string; share: string }[]
  assumptions: string[]
  results: ScenarioResult[]
}

export interface PlannedStep {
  target: string
  agent_key: string
  agent_name: string
  title: string
  why: string
  /** Positions of the steps that have to finish first. */
  needs: number[]
}

export interface Playbook {
  key: string
  name: string
  problem: string
  steps: PlannedStep[]
}

export interface CollaborationStep extends PlannedStep {
  status: 'waiting' | 'running' | 'completed' | 'failed' | 'skipped'
  note: string | null
  started_at: string | null
  finished_at: string | null
  task: TaskDetail | null
}

export interface CollaborationSummary {
  id: number
  name: string
  status: 'running' | 'completed' | 'partial' | 'failed'
  started_at: string
  finished_at: string | null
}

export interface Collaboration extends CollaborationSummary {
  playbook: string
  problem: string
  steps: CollaborationStep[]
  report: {
    findings: { agent_key: string; text: string; needs_approval: boolean }[]
    actions: { agent_key: string; text: string; needs_approval: boolean }[]
    prepared: { agent_key: string; task_id: number; count: number }[]
    missing: string[]
  } | null
}

export interface ProblemEmail {
  to: string
  /** The address it has to come from. Null until a demo visitor says which is theirs. */
  sender: string | null
  subject: string
  latest: { id: number; question: string; status: 'running' | 'completed' | 'failed'; created_at: string; reply: ReplyState | null } | null
}

export interface StoredFile {
  id: number
  name: string
  size: number
  uploaded_by: string
  created_at: string
}

export interface FileList {
  files: StoredFile[]
  used_bytes: number
  limit_bytes: number
  max_file_bytes: number
  part_bytes: number
}

/** A device that can sign someone in by fingerprint or by PIN. */
export interface SignInDevice {
  id: number
  device: string
  created_at: string
  last_used_at: string | null
}
