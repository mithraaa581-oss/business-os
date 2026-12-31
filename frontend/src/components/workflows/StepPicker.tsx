import { ClipboardCheck, Plus, Search, X } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { AgentIcon } from '@/components/shared/AgentIcon'
import type { Agent, StepOption } from '@/types/api'

export function StepPicker({ options, agents, onPick }: {
  options: StepOption[]
  agents: Agent[]
  onPick: (option: StepOption) => void
}) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const words = search.trim().toLowerCase()
  const groups = agents
    .map((agent) => ({
      agent,
      found: options.filter(
        (option) =>
          option.agent_key === agent.key &&
          `${agent.name} ${option.title} ${option.description}`.toLowerCase().includes(words),
      ),
    }))
    .filter((group) => group.found.length)

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        setSearch('')
      }}
    >
      <Dialog.Trigger className="flex w-full items-center gap-4 rounded-lg text-left font-medium text-primary-strong">
        <span className="grid size-10 shrink-0 place-items-center rounded-lg border-2 border-dashed border-primary/40 bg-primary-soft">
          <Plus className="size-5" aria-hidden />
        </span>
        Add a step
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-nav/40" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-x-3 top-[8vh] z-50 mx-auto flex max-h-[84vh] max-w-2xl flex-col overflow-hidden rounded-xl bg-card shadow-[0_24px_64px_rgb(23_32_51/0.3)]"
        >
          <header className="border-b p-4 sm:px-5">
            <div className="flex items-center justify-between">
              <Dialog.Title className="text-lg font-semibold">Add a step</Dialog.Title>
              <Dialog.Close
                aria-label="Close"
                className="grid size-9 place-items-center rounded-md text-muted-foreground hover:bg-muted"
              >
                <X className="size-5" aria-hidden />
              </Dialog.Close>
            </div>
            <div className="relative mt-3">
              <Search className="absolute top-3 left-3 size-5 text-muted-foreground" aria-hidden />
              <input
                type="search"
                aria-label="Search tasks"
                placeholder="Search tasks, such as stock or invoices"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className="h-11 w-full rounded-md border border-input bg-card pr-3 pl-10 text-[1rem] sm:text-base"
              />
            </div>
          </header>
          <div className="overflow-y-auto p-2 sm:px-3">
            {groups.length === 0 && (
              <p className="px-3 py-8 text-center text-muted-foreground">
                No task matches “{search}”. Try another word.
              </p>
            )}
            {groups.map(({ agent, found }) => (
              <section key={agent.key} aria-labelledby={`pick-${agent.key}`} className="py-2">
                <h3 id={`pick-${agent.key}`} className="flex items-center gap-3 px-2 py-1.5 font-semibold">
                  <AgentIcon agent={agent.key} />
                  {agent.name}
                </h3>
                <ul>
                  {found.map((option) => (
                    <li key={option.target}>
                      <button
                        type="button"
                        onClick={() => {
                          onPick(option)
                          setOpen(false)
                          setSearch('')
                        }}
                        className="w-full rounded-lg py-2 pr-3 pl-10 text-left hover:bg-primary-soft"
                      >
                        <span className="flex flex-wrap items-center gap-x-3 font-medium">
                          {option.title}
                          {option.proposes && (
                            <span className="inline-flex items-center gap-1 text-sm text-primary-strong">
                              <ClipboardCheck className="size-3.5" aria-hidden />
                              Can send for approval
                            </span>
                          )}
                        </span>
                        <span className="block text-sm text-muted-foreground">{option.description}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
