import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ChevronRight, X } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Button, buttonVariants } from '@/components/ui/button'
import { TextField } from '@/components/ui/field'
import { Skeleton } from '@/components/ui/skeleton'
import { agentOf } from '@/components/workflows/AgentChain'
import { ScheduleEditor } from '@/components/workflows/ScheduleEditor'
import { PlanWithBiziq } from '@/components/workflows/PlanWithBiziq'
import { StepPicker } from '@/components/workflows/StepPicker'
import { useSession } from '@/hooks/useSession'
import { ApiError, api } from '@/services/api'
import type { Agent, StepInput, StepOption, Workflow, WorkflowInput, WorkflowPlan } from '@/types/api'

const MAX_STEPS = 10

interface EditableStep extends StepInput {
  id: number
}

function StepCard({ step, option, agentName, position, count, errors, onChange, onMove, onRemove }: {
  step: EditableStep
  option: StepOption | undefined
  agentName: string | undefined
  position: number
  count: number
  errors: Record<string, string>
  onChange: (step: EditableStep) => void
  onMove: (by: -1 | 1) => void
  onRemove: () => void
}) {
  const title = option?.title ?? "A task your role doesn't include"
  return (
    <li className="relative flex gap-4 pb-4">
      <span aria-hidden className="absolute top-13 -bottom-3 left-[1.1875rem] w-0.5 bg-border" />
      <AgentIcon agent={agentOf(step.target)} tile className="z-10 mt-3 size-10" />
      <div className="min-w-0 flex-1 rounded-xl border bg-card p-4">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h3 className="font-semibold">{title}</h3>
            <p className="text-sm text-muted-foreground">{agentName}</p>
          </div>
          <div className="-mt-1 -mr-1 flex">
            <Button
              variant="ghost" size="icon" className="size-9" disabled={position === 0}
              aria-label={`Move ${title} up`} onClick={() => onMove(-1)}
            >
              <ArrowUp aria-hidden />
            </Button>
            <Button
              variant="ghost" size="icon" className="size-9" disabled={position === count - 1}
              aria-label={`Move ${title} down`} onClick={() => onMove(1)}
            >
              <ArrowDown aria-hidden />
            </Button>
            <Button
              variant="ghost" size="icon" className="size-9" aria-label={`Remove ${title}`} onClick={onRemove}
            >
              <X aria-hidden />
            </Button>
          </div>
        </div>
        {option && <p className="mt-2 max-w-prose text-muted-foreground">{option.description}</p>}
        {option?.fields.map((field) => (
          <div key={field.name} className="mt-4 max-w-40">
            <TextField
              label={field.label}
              type={field.widget === 'number' ? 'number' : 'text'}
              required={field.required}
              error={errors[`steps.${position}.${field.name}`]}
              hint={field.hint ?? undefined}
              value={String(step.inputs[field.name] ?? field.default ?? '')}
              onChange={(event) =>
                onChange({ ...step, inputs: { ...step.inputs, [field.name]: event.target.value } })
              }
            />
          </div>
        ))}
        {option?.proposes && (
          <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-lg bg-primary-soft px-3 py-2.5">
            <input
              type="checkbox"
              checked={step.send_for_approval}
              onChange={(event) => onChange({ ...step, send_for_approval: event.target.checked })}
              className="mt-0.5 size-4 accent-primary"
            />
            <span>
              <span className="block font-medium">Send what it prepares to Approvals</span>
              <span className="block text-sm text-muted-foreground">
                A person still decides each one. Nothing is ordered or sent for you.
              </span>
            </span>
          </label>
        )}
      </div>
    </li>
  )
}

function EditorForm({ start, workflow, options, agents }: {
  start: WorkflowInput
  workflow: Workflow | null
  options: StepOption[]
  agents: Agent[]
}) {
  const { timezone } = useSession().organisation
  const navigate = useNavigate()
  const client = useQueryClient()
  const nextId = useRef(start.steps.length)
  const [name, setName] = useState(start.name)
  const [steps, setSteps] = useState<EditableStep[]>(() => start.steps.map((step, id) => ({ ...step, id })))
  const [schedule, setSchedule] = useState(start.schedule)
  const byTarget = new Map(options.map((option) => [option.target, option]))
  const save = useMutation({
    mutationFn: () => {
      const body: WorkflowInput = {
        name,
        schedule,
        steps: steps.map(({ target, inputs, send_for_approval }) => ({ target, inputs, send_for_approval })),
      }
      return workflow ? api.changeWorkflow(workflow.id, body) : api.createWorkflow(body)
    },
    onSuccess: (saved) => {
      client.setQueryData(['workflow', saved.id], saved)
      client.invalidateQueries({ queryKey: ['workflows'] })
      navigate(`/workflows/${saved.id}`)
    },
  })
  const errors = save.error instanceof ApiError ? save.error.fields : {}
  const ready = steps.length > 0 && !(schedule && schedule.monthday === null && !schedule.weekdays.length)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    save.mutate()
  }
  const move = (from: number, by: number) =>
    setSteps((current) => {
      const next = [...current]
      next.splice(from + by, 0, ...next.splice(from, 1))
      return next
    })

  return (
    <form onSubmit={submit} className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="min-w-0 space-y-6">
        <div className="max-w-md">
          <TextField
            label="Name"
            required
            maxLength={80}
            autoFocus={!start.name}
            error={errors.name}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <section aria-labelledby="steps">
          <h2 id="steps" className="mb-4 text-lg font-semibold">Steps</h2>
          <ol>
            {steps.map((step, i) => (
              <StepCard
                key={step.id}
                step={step}
                option={byTarget.get(step.target)}
                agentName={agents.find((agent) => agent.key === agentOf(step.target))?.name}
                position={i}
                count={steps.length}
                errors={errors}
                onChange={(changed) =>
                  setSteps((current) => current.map((other) => (other.id === step.id ? changed : other)))
                }
                onMove={(by) => move(i, by)}
                onRemove={() => setSteps((current) => current.filter((other) => other.id !== step.id))}
              />
            ))}
          </ol>
          {steps.length < MAX_STEPS ? (
            <StepPicker
              options={options}
              agents={agents}
              onPick={(option) =>
                setSteps((current) => [
                  ...current,
                  { id: nextId.current++, target: option.target, inputs: {}, send_for_approval: option.proposes },
                ])
              }
            />
          ) : (
            <p className="text-muted-foreground">A workflow can have up to {MAX_STEPS} steps.</p>
          )}
        </section>
      </div>
      <aside className="rounded-xl border bg-card p-5 lg:sticky lg:top-20">
        <h2 className="mb-3 text-lg font-semibold">When it runs</h2>
        <ScheduleEditor value={schedule} timezone={timezone} onChange={setSchedule} />
        <div className="mt-5 space-y-3 border-t pt-5">
          {save.error && <p role="alert" className="text-critical">{save.error.message}</p>}
          <div className="flex gap-3">
            <Button type="submit" className="flex-1" disabled={!ready || save.isPending}>
              {save.isPending ? 'Saving…' : 'Save workflow'}
            </Button>
            <Link
              to={workflow ? `/workflows/${workflow.id}` : '/workflows'}
              className={buttonVariants({ variant: 'outline' })}
            >
              Cancel
            </Link>
          </div>
          {steps.length === 0 && <p className="text-sm text-muted-foreground">Add a step before saving.</p>}
        </div>
      </aside>
    </form>
  )
}

/** Makes a new workflow, blank or from a ready-made one, or changes an existing one. */
export function WorkflowEditor() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const [planned, setPlanned] = useState<{ count: number; plan: WorkflowPlan['plan'] } | null>(null)
  const options = useQuery({ queryKey: ['workflow-options'], queryFn: api.workflowOptions })
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const workflow = useQuery({
    queryKey: ['workflow', Number(id)],
    queryFn: () => api.workflow(Number(id)),
    enabled: id !== undefined,
  })
  const failed = [options, agents, workflow].find((query) => query.isError && !query.data)
  const template = options.data?.templates.find((item) => item.key === params.get('template'))
  const start = id ? workflow.data : (planned?.plan ?? template ?? { name: '', steps: [], schedule: null })
  const title = id ? 'Edit workflow' : 'New workflow'

  return (
    <div className="space-y-6">
      <header>
        <nav aria-label="Breadcrumb" className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground">
          <Link to="/workflows" className="hover:text-foreground hover:underline">Workflows</Link>
          <ChevronRight className="size-3.5" aria-hidden />
          <span aria-current="page">{title}</span>
        </nav>
        <h1 className="page-title">{title}</h1>
      </header>
      {failed ? (
        <ErrorPanel title="The editor didn't load" error={failed.error!} onRetry={() => failed.refetch()} />
      ) : !options.data || !agents.data || !start ? (
        <div role="status">
          <span className="sr-only">Loading the editor</span>
          <Skeleton className="h-96" />
        </div>
      ) : id && !workflow.data?.can_edit ? (
        <p className="rounded-xl border bg-card p-6">Only the person who made this workflow can edit it.</p>
      ) : (
        <>
        {!id && <PlanWithBiziq onPlan={({ plan }) => setPlanned((last) => ({ count: (last?.count ?? 0) + 1, plan }))} />}
        <EditorForm
          key={id ?? (planned ? `plan-${planned.count}` : (template?.key ?? 'blank'))}
          start={start}
          workflow={workflow.data ?? null}
          options={options.data.steps}
          agents={agents.data}
        />
        </>
      )}
    </div>
  )
}
