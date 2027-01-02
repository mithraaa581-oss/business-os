import { Mic, Volume2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { AgentIcon } from '@/components/shared/AgentIcon'

const plain = 'bg-muted! text-foreground!'

function Frame({ children }: { children: ReactNode }) {
  return (
    <figure className="rounded-2xl bg-muted p-5 sm:p-9">
      <div className="rounded-lg border bg-card p-5 shadow-[0_14px_40px_rgb(23_43_70/0.07)] sm:p-7">{children}</div>
      <figcaption className="mt-4 text-sm text-muted-foreground">Illustration with sample figures</figcaption>
    </figure>
  )
}

const JOINED = [
  ['inventory', 'Inventory', 'The best-selling lamp is out of stock'],
  ['administration', 'Administration', 'The supplier is two weeks late'],
  ['customer_service', 'Customer service', 'Three customers have asked where theirs is'],
] as const

/** One problem, as three departments see it. */
export function ConnectedVisual() {
  return (
    <Frame>
      <p className="font-display text-2xl font-semibold">One late delivery, seen from every side</p>
      <ul className="mt-5">
        {JOINED.map(([key, name, text]) => (
          <li key={key} className="relative flex gap-4 pb-5 last:pb-0 not-last:before:absolute not-last:before:top-9 not-last:before:bottom-0 not-last:before:left-4.5 not-last:before:w-px not-last:before:bg-gold">
            <AgentIcon agent={key} tile className={`${plain} rounded-full`} />
            <p>
              <span className="block text-sm text-muted-foreground">{name}</span>
              {text}
            </p>
          </li>
        ))}
      </ul>
    </Frame>
  )
}

const WEEKS = [62, 66, 64, 71, 74, 73, 79, 84]
const POINTS = WEEKS.map((score, i) => `${8 + i * 43.4},${150 - (score - 50) * 3.6}`)

/** A health score with the areas behind it. */
export function InsightVisual() {
  return (
    <Frame>
      <div className="flex items-end justify-between gap-4">
        <p>
          <span className="block text-sm text-muted-foreground">Business health</span>
          <span className="text-[2.75rem] leading-none font-semibold tracking-tight tabular-nums">84</span>
          <span className="text-muted-foreground"> out of 100</span>
        </p>
        <p className="text-sm">Up 11 in 4 weeks</p>
      </div>
      <svg aria-hidden viewBox="0 0 320 160" className="mt-4 w-full">
        {[24, 66, 108, 150].map((y) => <path key={y} d={`M0 ${y}H320`} stroke="var(--color-border)" />)}
        <path d={`M8,150L${POINTS.join('L')}L311.8,150Z`} fill="var(--color-primary-soft)" opacity="0.6" />
        <polyline points={POINTS.join(' ')} fill="none" stroke="var(--color-primary)" strokeWidth="2" strokeLinejoin="round" />
        <circle cx="311.8" cy={150 - 34 * 3.6} r="4.5" fill="var(--color-gold)" stroke="var(--color-card)" strokeWidth="2" />
      </svg>
      <dl className="mt-4 grid grid-cols-3 gap-4 border-t pt-4">
        {[['Cash', 88], ['Stock', 76], ['Service', 87]].map(([name, score]) => (
          <div key={name}>
            <dt className="text-sm text-muted-foreground">{name}</dt>
            <dd className="font-semibold tabular-nums">{score}</dd>
          </div>
        ))}
      </dl>
    </Frame>
  )
}

const SAID = [
  ['ta', 'சப்ளையர் தாமதம், கஸ்டமர்கள் புகார் செய்கிறார்கள்'],
  ['hi', 'सप्लायर देर कर रहा है, ग्राहक शिकायत कर रहे हैं'],
  ['en', 'My supplier is late and customers are complaining'],
] as const

/** One problem, said in three languages, reaching the same agents. */
export function VoiceVisual() {
  return (
    <Frame>
      <div className="flex items-center gap-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-full bg-primary text-white"><Mic aria-hidden className="size-5" /></span>
        <p className="font-display text-2xl font-semibold">Say it your way</p>
      </div>
      <ul className="mt-5 space-y-3">
        {SAID.map(([language, words]) => (
          <li key={language} lang={language} translate="no" className="w-fit max-w-full rounded-xl rounded-bl-sm bg-primary-soft px-4 py-2.5">{words}</li>
        ))}
      </ul>
      <p className="mt-5 flex items-center gap-3 border-t pt-4 font-medium">
        <Volume2 aria-hidden className="size-5 shrink-0 text-primary-strong" />
        The same agents, and an answer in your language
      </p>
    </Frame>
  )
}

const MORNING = [
  ['inventory', 'Check stock levels', 'Done'],
  ['finance', 'Draft payment reminders', 'Done'],
  ['compliance', 'Check this week’s deadlines', 'Done'],
] as const

/** A scheduled workflow that stops where a person decides. */
export function ControlVisual() {
  return (
    <Frame>
      <div className="flex items-baseline justify-between gap-4">
        <p className="font-display text-2xl font-semibold">Morning check</p>
        <p className="text-sm text-muted-foreground">Weekdays, 08:00</p>
      </div>
      <ul className="mt-4 divide-y">
        {MORNING.map(([key, task, state]) => (
          <li key={key} className="flex items-center gap-4 py-3">
            <AgentIcon agent={key} tile className={`${plain} rounded-full`} />
            <span className="flex-1">{task}</span>
            <span className="text-sm text-success-strong">{state}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 rounded-md border-l-2 border-gold bg-background px-4 py-3">
        <span className="block font-medium">Two payment reminders are ready</span>
        <span className="text-sm text-muted-foreground">Nothing goes out until you approve it and send it.</span>
      </p>
    </Frame>
  )
}
