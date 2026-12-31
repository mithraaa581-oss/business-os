import { useMutation, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { Button } from '@/components/ui/button'
import { TextAreaField } from '@/components/ui/field'
import { api } from '@/services/api'
import type { WorkflowPlan } from '@/types/api'

const EXAMPLE = 'Check inventory every Monday and prepare restocking recommendations for low-stock products.'

/** Fills the editor from a described goal. Nothing is saved until the person saves it. */
export function PlanWithBiziq({ onPlan }: { onPlan: (plan: WorkflowPlan) => void }) {
  const [goal, setGoal] = useState('')
  const status = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })
  const plan = useMutation({ mutationFn: api.planWorkflow, onSuccess: onPlan })
  const connected = status.data?.state === 'connected'
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!plan.isPending) plan.mutate(goal)
  }
  return (
    <section aria-labelledby="plan-title" className="rounded-xl border bg-card p-5 sm:p-6">
      <h2 id="plan-title" className="flex items-center gap-3 text-lg font-semibold">
        <BiziqIcon mood={plan.isPending ? 'thinking' : 'idle'} className="size-8 text-primary" />
        Describe it, and BIZIQ plans it
      </h2>
      {plan.data ? (
        <div className="mt-3 max-w-prose" role="status">
          <p>{plan.data.plan.explanation}</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Planned by {plan.data.model}. Check the steps and times below, then save it yourself. It hasn't been saved or run.
          </p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => plan.reset()}>Describe something else</Button>
        </div>
      ) : status.data && !connected ? (
        <p className="mt-2 max-w-prose text-muted-foreground">
          {status.data.state === 'not_configured' ? 'This needs an AI key.' : status.data.message} You can still build it by hand below.
        </p>
      ) : (
        <form onSubmit={submit} className="mt-4 max-w-2xl">
          <TextAreaField
            label="What should happen, and when?"
            rows={2}
            required
            minLength={10}
            maxLength={1000}
            value={goal}
            onChange={(event) => setGoal(event.target.value)}
            error={plan.error?.message}
            hint={status.data ? `Your description and the list of agent tasks are sent to ${status.data.company}. Your records are not.` : undefined}
          />
          <div className="mt-3 flex flex-wrap gap-3">
            <Button type="submit" disabled={plan.isPending || !connected}>{plan.isPending ? 'Planning…' : 'Plan it'}</Button>
            {!goal && <Button variant="ghost" onClick={() => setGoal(EXAMPLE)}>Use an example</Button>}
          </div>
        </form>
      )}
    </section>
  )
}
