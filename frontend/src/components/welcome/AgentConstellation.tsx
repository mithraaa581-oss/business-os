import { useState } from 'react'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { cn } from '@/utils/cn'

// Clockwise from the top. Two-line names sit where there is most room for them.
const AGENTS = [
  ['business_intelligence', 'Business Intelligence'],
  ['inventory', 'Inventory'],
  ['customer_service', 'Customer Service'],
  ['sales_marketing', 'Sales & Marketing'],
  ['hr', 'HR'],
  ['finance', 'Finance'],
  ['administration', 'Administration'],
  ['compliance', 'Compliance'],
  ['risk', 'Risk & Fraud'],
] as const

const BOX = { width: 680, height: 600 }
const HUB = { x: 340, y: 300 }
const RING = 211
const DIAL = 98

const point = (turn: number, radius: number) => {
  const angle = (turn - 0.25) * 2 * Math.PI
  return { x: HUB.x + radius * Math.cos(angle), y: HUB.y + radius * Math.sin(angle) }
}
const PLACES = AGENTS.map(([key, name], i) => ({ key, name, start: point(i / 9, DIAL), ...point(i / 9, RING) }))
// Eight marks per agent, so every ninth part of the dial starts on a connecting line.
const TICKS = Array.from({ length: 72 }, (_, i) => ({ from: point(i / 72, DIAL - 8), to: point(i / 72, DIAL - 4) }))

const card = 'absolute hidden rounded-lg border bg-card p-3.5 text-left shadow-[0_10px_30px_rgb(23_43_70/0.07)] @min-[38rem]:block'

/** Nine agents joined to Business OS, with samples of what they bring back. Decorative. */
export function AgentConstellation({ cards = true, className }: { cards?: boolean; className?: string }) {
  const [active, setActive] = useState<string | null>(null)
  return (
    <div aria-hidden className={cn('@container w-full', className)}>
      <div className="relative aspect-[17/15]">
        <svg
          viewBox={`0 0 ${BOX.width} ${BOX.height}`}
          fill="none"
          className="pointer-events-none absolute inset-0 size-full overflow-visible [stroke-width:1.75] @min-[30rem]:[stroke-width:1.2]"
        >
          <defs>
            <radialGradient id="hub-glow">
              <stop offset="0.3" stopColor="var(--color-card)" />
              <stop offset="1" stopColor="var(--color-card)" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx={HUB.x} cy={HUB.y} r="300" fill="url(#hub-glow)" />
          {/* Wide orbits that run off behind the page. */}
          {cards && [300, 400, 520].map((r, i) => (
            <circle key={r} cx={HUB.x} cy={HUB.y} r={r} stroke="var(--color-border)" strokeOpacity={0.9 - i * 0.25} className={cn(i > 0 && 'max-lg:hidden')} />
          ))}
          <circle cx={HUB.x} cy={HUB.y} r={RING} stroke="var(--color-sage)" />
          <circle cx={HUB.x} cy={HUB.y} r={DIAL} fill="var(--color-card)" stroke="var(--color-border)" />
          {TICKS.map(({ from, to }, i) => (
            <path key={i} d={`M${from.x} ${from.y}L${to.x} ${to.y}`} stroke={i % 8 ? 'var(--color-sage)' : 'var(--color-gold)'} />
          ))}
          {PLACES.map(({ key, x, y, start }, i) => {
            const line = { d: `M${start.x} ${start.y}L${x} ${y}`, pathLength: 100, strokeLinecap: 'round' as const }
            const on = active === key
            return (
              <g key={key}>
                <path
                  {...line}
                  stroke={on ? 'var(--color-gold)' : 'var(--color-foreground)'}
                  strokeOpacity={on ? 1 : 0.28}
                  className="welcome-draw transition-[stroke,stroke-opacity] duration-300"
                  style={{ animationDelay: `${0.35 + i * 0.07}s` }}
                />
                <path
                  {...line}
                  stroke="var(--color-gold)"
                  className="welcome-signal [stroke-width:3.5] @min-[30rem]:[stroke-width:2.5]"
                  style={{ animationDelay: `${1.6 + ((i * 4) % 9) * 1.1}s` }}
                />
                <circle cx={start.x} cy={start.y} r="3.5" fill="var(--color-gold)" stroke="var(--color-card)" />
              </g>
            )
          })}
        </svg>
        <span className="absolute top-1/2 left-1/2 flex size-[5.25rem] -translate-1/2 flex-col items-center justify-center gap-1 rounded-full border border-gold bg-card shadow-[0_8px_28px_rgb(23_43_70/0.12)] @min-[30rem]:size-[7.25rem] @min-[30rem]:gap-1.5">
          <img src="/favicon.svg" alt="" className="size-8 @min-[30rem]:size-11" />
          <span className="font-display text-[0.8125rem] leading-none font-semibold @min-[30rem]:text-[1.0625rem]">Business OS</span>
        </span>
        {PLACES.map(({ key, name, x, y }, i) => (
          <span
            key={key}
            className="absolute -translate-1/2"
            style={{ left: `${(x / BOX.width) * 100}%`, top: `${(y / BOX.height) * 100}%` }}
            onPointerEnter={() => setActive(key)}
            onPointerLeave={() => setActive(null)}
          >
            <span className="welcome-node block" style={{ animationDelay: `${0.55 + i * 0.07}s` }}>
              <span className="welcome-float group block" style={{ animationDelay: `${i * -1.3}s` }}>
                <AgentIcon
                  agent={key}
                  tile
                  className="size-10 rounded-full border border-sage bg-card! text-foreground! shadow-[0_4px_14px_rgb(23_43_70/0.08)] transition-[background-color,color,border-color,box-shadow] duration-300 group-hover:border-primary group-hover:bg-primary! group-hover:text-white! group-hover:shadow-[0_8px_22px_rgb(23_43_70/0.2)] @min-[30rem]:size-[3.25rem]"
                />
                <span
                  className={cn(
                    'welcome-halo absolute left-1/2 w-max max-w-[5.75rem] -translate-x-1/2 text-center text-xs leading-[1.15] font-medium @min-[30rem]:max-w-none',
                    y < HUB.y - 100 ? 'bottom-full mb-1.5' : 'top-full mt-1.5',
                  )}
                >
                  {name}
                </span>
              </span>
            </span>
          </span>
        ))}
        {cards && (
          <>
            <div className={cn(card, 'top-0 right-0 w-36')}>
              <p className="text-xs text-muted-foreground">Sales, six months</p>
              <svg viewBox="0 0 146 44" className="mt-2 w-full">
                {[17, 21, 26, 24, 33, 40].map((height, i) => (
                  <rect key={i} x={i * 26} y={44 - height} width="16" height={height} rx="2" fill={i === 5 ? 'var(--color-primary)' : 'var(--color-sage)'} />
                ))}
              </svg>
            </div>
            <div className={cn(card, 'bottom-0 left-0 w-44')}>
              <p className="text-xs text-muted-foreground">Risk and Finance</p>
              <p className="mt-1 text-sm leading-snug font-medium">One supplier bill was charged twice</p>
            </div>
            <div className={cn(card, 'right-0 bottom-0 w-48')}>
              <p className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="size-1.5 rounded-full bg-gold" />
                Waiting for you
              </p>
              <p className="mt-1 text-sm leading-snug font-medium">Approve the lamp order</p>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
