import { useState } from 'react'
import { CLOSING, TEAM } from '@/brand'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { Logo } from '@/components/shared/Logo'
import { Button, buttonVariants } from '@/components/ui/button'
import { LESSONS } from '@/lessons'
import { cn } from '@/utils/cn'

const STORY = [
  { agent: 'inventory', name: 'Inventory', text: 'Espresso beans will run out in 8 days.' },
  { agent: 'administration', name: 'Administration', text: 'This supplier needs 14 days to deliver.' },
  { agent: 'finance', name: 'Finance', text: 'We owe them nothing overdue, so it won’t hold up an order.' },
]

const AGENTS = [
  ['inventory', 'Inventory', 'warns you before the shelf is empty'],
  ['finance', 'Finance', 'finds who owes you, and what you owe'],
  ['customer_service', 'Customer service', 'drafts replies to complaints'],
  ['administration', 'Administration', 'keeps your records complete'],
  ['sales_marketing', 'Sales', 'shows what sells and who to call next'],
  ['hr', 'Employees', 'gathers attendance and leave for you to decide'],
  ['compliance', 'Compliance', 'tracks deadlines and missing documents'],
  ['business_intelligence', 'Business intelligence', 'explains why costs changed'],
  ['risk', 'Risk and fraud', 'catches bills charged twice and suspicious requests'],
] as const

const START = [
  { title: 'Add what you have', text: 'Type in one item or bring a spreadsheet. A few records are enough to begin.' },
  { title: 'See what needs you', text: 'Each morning starts with a short list, most serious first, with the reason behind each item.' },
  { title: 'Say yes or no', text: 'Agents prepare the order or the message. You approve it, change it or turn it down.' },
]

/** The product in one minute: agents find a problem, and the visitor makes the decision. */
function Story() {
  const [answer, setAnswer] = useState<'approved' | 'rejected' | null>(null)
  const line = (order: number) => ({ className: 'welcome-line', style: { animationDelay: `${0.4 + order * 0.9}s` } })
  return (
    <section aria-label="An example" className="rounded-xl border bg-card p-6 shadow-[0_14px_40px_rgb(23_43_70/0.07)] sm:p-8">
      <p className="text-muted-foreground">An example from a café supplier</p>
      <ol className="mt-5 space-y-5">
        {STORY.map((step, i) => (
          <li key={step.agent} {...line(i)}>
            <div className="flex gap-4">
              <AgentIcon agent={step.agent} tile className="size-10" />
              <p className="text-lg">
                <span className="block text-sm text-muted-foreground">{step.name}</span>
                {step.text}
              </p>
            </div>
          </li>
        ))}
      </ol>
      <div {...line(STORY.length)}>
        <div className="mt-6 flex gap-4 rounded-2xl bg-primary-soft p-5" aria-live="polite">
          <BiziqIcon follow mood={answer ? 'idle' : 'attentive'} className="size-10 text-primary" />
          <div>
            {answer === null ? (
              <>
                <p className="text-lg font-medium">I’ve prepared an order for 200 bags. Shall it go ahead?</p>
                <div className="mt-4 flex gap-3">
                  <Button onClick={() => setAnswer('approved')}>Approve</Button>
                  <Button variant="outline" onClick={() => setAnswer('rejected')}>Reject</Button>
                </div>
              </>
            ) : (
              <>
                <p className="text-lg font-medium">
                  {answer === 'approved'
                    ? 'Approved. The order is written and ready for you to send.'
                    : 'Understood. Nothing is ordered. Tell me why, and I’ll take it into account next time.'}
                </p>
                <Button variant="link" size="inline" className="mt-2" onClick={() => setAnswer(null)}>
                  Decide again
                </Button>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}

function Lessons() {
  const [index, setIndex] = useState(0)
  const lesson = LESSONS[index]!
  return (
    <section aria-labelledby="lessons" className="mx-auto max-w-6xl px-6 py-20 sm:px-10 lg:py-28">
      <h2 id="lessons" className="text-lg font-semibold text-primary-strong">Something worth knowing, every day</h2>
      <div aria-live="polite" className="mt-4 min-h-52 sm:min-h-44">
        <p className="max-w-[22ch] font-display text-3xl font-semibold text-balance sm:text-[3rem] sm:leading-[1.05]">{lesson.title}</p>
        <p className="mt-4 max-w-[56ch] text-xl text-muted-foreground">{lesson.text}</p>
      </div>
      <Button variant="outline" className="mt-6" onClick={() => setIndex((index + 1) % LESSONS.length)}>
        Show me another
      </Button>
    </section>
  )
}

const cta = 'h-12 px-6 text-lg'

/** What the product does, for someone who hasn't signed in yet. */
export function HowItWorks() {
  return (
    <div className="bg-card">
      <div className="border-b bg-background">
        <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5 sm:px-10">
          <a href="#welcome" aria-label="Business OS, back to the welcome page">
            <Logo />
          </a>
          <a href="#sign-in" className="rounded-md px-3 py-2 font-medium hover:bg-muted">
            Sign in
          </a>
        </header>
        <div className="mx-auto grid max-w-6xl grid-cols-[minmax(0,1fr)] items-center gap-12 px-6 pt-10 pb-16 sm:px-10 lg:min-h-[min(calc(100dvh-5rem),52rem)] lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:gap-16 lg:pt-4 lg:pb-20">
          <div>
            <h1 className="max-w-[12ch] text-[3.25rem] leading-[0.98] font-semibold tracking-[-0.02em] sm:text-[4.75rem]">
              {TEAM}
            </h1>
            <p className="mt-6 max-w-[36ch] text-xl text-muted-foreground">They do the checking and the drafting. Nothing goes ahead until you say so.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <a
                href="#register"
                className={cn(buttonVariants(), cta)}
              >
                Create your organisation
              </a>
              <a
                href="#sign-in"
                className={cn(buttonVariants({ variant: 'outline' }), cta)}
              >
                Sign in
              </a>
            </div>
          </div>
          <Story />
        </div>
      </div>

      <main>
        <Lessons />

        <section aria-labelledby="team" className="border-y bg-muted">
          <div className="mx-auto max-w-6xl px-6 py-20 sm:px-10">
            <h2 id="team" className="max-w-[18ch] font-display text-[2.75rem] leading-tight font-semibold">Who looks after what</h2>
            <ul className="mt-10 grid gap-x-12 gap-y-6 md:grid-cols-2">
              {AGENTS.map(([key, name, job]) => (
                <li key={key} className="flex items-center gap-4 text-lg">
                  <AgentIcon agent={key} tile className="size-11 bg-white" />
                  <p>
                    <span className="font-semibold">{name}</span> {job}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section aria-labelledby="start" className="mx-auto max-w-6xl px-6 py-20 sm:px-10">
          <h2 id="start" className="font-display text-[2.75rem] leading-tight font-semibold">Start small. Today is enough.</h2>
          <ol className="mt-10 grid gap-10 md:grid-cols-3">
            {START.map((step, i) => (
              <li key={step.title}>
                <span aria-hidden className="font-display text-3xl font-semibold text-primary">{i + 1}</span>
                <h3 className="mt-2 font-display text-xl font-semibold">{step.title}</h3>
                <p className="mt-1 max-w-[38ch] text-lg text-muted-foreground">{step.text}</p>
              </li>
            ))}
          </ol>
        </section>
      </main>

      <footer className="bg-primary-soft">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-12 gap-y-8 px-6 py-16 sm:px-10">
          <h2 className="max-w-[16ch] font-display text-[2.5rem] leading-[1.05] font-semibold sm:text-[3.5rem]">{CLOSING}</h2>
          <a
            href="#register"
            className={cn(buttonVariants(), cta)}
          >
            Create your organisation
          </a>
        </div>
      </footer>
    </div>
  )
}
