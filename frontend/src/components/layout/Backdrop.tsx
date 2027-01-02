import { cn } from '@/utils/cn'

const WIDTH = 1200
const HEIGHT = 420
const DECISION = { x: 950, y: 118 }

// One thread for each of the nine agents, from the right edge to the point where a person decides.
const THREADS = Array.from({ length: 9 }, (_, i) => {
  const y = 20 + i * 48
  const bend = i % 2 ? 24 : -18
  const from = { x: WIDTH, y }
  const c1 = { x: 1130 + bend, y: y + bend }
  const c2 = { x: 1045 - bend, y: DECISION.y + (i - 4) * 7 }
  // A bead a little way along each thread, staggered so they don't line up.
  const t = 0.3 + (i % 3) * 0.12
  const at = (axis: 'x' | 'y') =>
    (1 - t) ** 3 * from[axis] + 3 * (1 - t) ** 2 * t * c1[axis] + 3 * (1 - t) * t ** 2 * c2[axis] + t ** 3 * DECISION[axis]
  return {
    d: `M${from.x} ${from.y}C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${DECISION.x} ${DECISION.y}`,
    bead: { x: at('x'), y: at('y') },
    colour: i % 3 === 1 ? 'var(--color-secondary)' : 'var(--color-primary-strong)',
  }
})

/** Behind the top of every page: nine agents' threads meet at one gold point, the person's decision.
 *  Now and then one reports in. Kept to the right, clear of titles. Decorative. */
export function Backdrop({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn(
        'pointer-events-none absolute inset-x-0 top-0 -z-10 h-[30rem] overflow-hidden bg-linear-to-b from-primary-soft to-transparent print:hidden',
        className,
      )}
    >
      <span className="aurora aurora-gold opacity-45!" />
      <span className="aurora aurora-sage opacity-45!" />
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="xMaxYMin slice"
        fill="none"
        className="size-full mask-b-from-45% mask-b-to-100% max-xl:hidden"
      >
        <defs>
          <radialGradient id="decision-glow">
            <stop offset="0" stopColor="var(--color-card)" stopOpacity="0.95" />
            <stop offset="1" stopColor="var(--color-card)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <circle cx={DECISION.x} cy={DECISION.y} r="130" fill="url(#decision-glow)" />
        {THREADS.map(({ d, colour }, i) => (
          <g key={d}>
            <path d={d} stroke={colour} strokeOpacity="0.38" strokeWidth="1.2" />
            <path
              d={d}
              pathLength={100}
              stroke="var(--color-gold)"
              strokeWidth="2.5"
              strokeLinecap="round"
              className="welcome-signal"
              style={{ animationDelay: `${1 + ((i * 4) % 9) * 1.1}s` }}
            />
          </g>
        ))}
        {THREADS.map(({ d, bead, colour }) => (
          <circle key={d} cx={bead.x} cy={bead.y} r="3.5" fill="var(--color-card)" stroke={colour} strokeWidth="1.5" />
        ))}
        <circle cx={DECISION.x} cy={DECISION.y} r="17" stroke="var(--color-gold)" strokeOpacity="0.45" />
        <circle cx={DECISION.x} cy={DECISION.y} r="10" fill="var(--color-card)" stroke="var(--color-gold)" strokeWidth="1.5" />
        <circle cx={DECISION.x} cy={DECISION.y} r="4" fill="var(--color-gold)" />
      </svg>
    </div>
  )
}
