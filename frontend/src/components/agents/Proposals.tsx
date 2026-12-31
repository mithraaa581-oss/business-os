import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { api } from '@/services/api'
import type { Proposal } from '@/types/api'

function ProposalRow({ taskId, position, proposal, waiting }: {
  taskId: number
  position: number
  proposal: Proposal
  waiting: boolean
}) {
  const client = useQueryClient()
  const send = useMutation({
    mutationFn: () => api.requestApproval(taskId, position),
    onSettled: () => client.invalidateQueries({ queryKey: ['approvals'] }),
  })
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t px-4 py-3 first:border-t-0">
      <span className="min-w-0 font-medium">{proposal.title}</span>
      {waiting || send.isSuccess ? (
        <Link to="/approvals" className="font-medium text-primary-strong hover:underline">
          On the Approvals page
        </Link>
      ) : (
        <Button size="sm" variant="outline" disabled={send.isPending} onClick={() => send.mutate()}>
          {send.isPending ? 'Sending…' : 'Send for approval'}
        </Button>
      )}
      {send.error && (
        <p role="alert" className="w-full text-sm text-critical">
          {send.error.message}
        </p>
      )}
    </li>
  )
}

/** What the agent has prepared. Nothing happens until a person approves it. */
export function Proposals({ taskId, proposals }: { taskId: number; proposals: Proposal[] }) {
  const approvals = useQuery({ queryKey: ['approvals'], queryFn: api.approvals })
  const open = new Set(
    approvals.data
      ?.filter((item) => item.status === 'pending' || item.status === 'approved')
      .map((item) => item.subject),
  )
  return (
    <section>
      <h3 className="mb-2 font-semibold">Ready for approval</h3>
      <ul className="rounded-lg border bg-card">
        {proposals.map((proposal, i) => (
          <ProposalRow
            key={proposal.subject}
            taskId={taskId}
            position={i}
            proposal={proposal}
            waiting={open.has(proposal.subject)}
          />
        ))}
      </ul>
    </section>
  )
}
