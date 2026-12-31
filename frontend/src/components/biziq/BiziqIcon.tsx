import { useEffect, useRef } from 'react'
import { cn } from '@/utils/cn'

export type BiziqMood = 'idle' | 'attentive' | 'thinking'

/**
 * BIZIQ's face: a speech bubble with two eyes. It blinks when idle, widens its eyes when something
 * needs a person, and looks from side to side while working. `follow` makes it look at the pointer.
 */
export function BiziqIcon({
  mood = 'idle',
  follow = false,
  className,
}: {
  mood?: BiziqMood
  follow?: boolean
  className?: string
}) {
  const svg = useRef<SVGSVGElement>(null)
  const eyes = useRef<SVGGElement>(null)

  useEffect(() => {
    if (!follow || mood === 'thinking') return
    if (matchMedia('(prefers-reduced-motion: reduce), (hover: none)').matches) return
    const look = (event: PointerEvent) => {
      const box = svg.current?.getBoundingClientRect()
      if (!box || !eyes.current) return
      const x = event.clientX - (box.left + box.width / 2)
      const y = event.clientY - (box.top + box.height / 2)
      const reach = Math.min(1, Math.hypot(x, y) / 160) * 4
      const angle = Math.atan2(y, x)
      eyes.current.style.transform = `translate(${Math.cos(angle) * reach}px, ${Math.sin(angle) * reach * 0.75}px)`
    }
    window.addEventListener('pointermove', look, { passive: true })
    const group = eyes.current
    return () => {
      window.removeEventListener('pointermove', look)
      if (group) group.style.transform = ''
    }
  }, [follow, mood])

  return (
    <svg ref={svg} viewBox="0 0 48 48" aria-hidden className={cn('size-6 shrink-0', className)}>
      <path
        fill="currentColor"
        d="M19 4h10a16 16 0 0 1 16 16v4a16 16 0 0 1-16 16h-9l-9.4 5.2c-1.2.7-2.6-.4-2.2-1.8l1.7-6A16 16 0 0 1 3 24v-4A16 16 0 0 1 19 4Z"
      />
      <g ref={eyes} className="transition-transform duration-150 ease-out">
        <g className={mood === 'thinking' ? 'biziq-scan' : undefined}>
          {[17, 31].map((x) => (
            <rect
              key={x}
              x={x - (mood === 'attentive' ? 3 : 2.5)}
              y={mood === 'attentive' ? 14.5 : 16.5}
              width={mood === 'attentive' ? 6 : 5}
              height={mood === 'attentive' ? 15 : 11}
              rx={mood === 'attentive' ? 3 : 2.5}
              className="biziq-eye fill-(--biziq-eye,white)"
            />
          ))}
        </g>
      </g>
    </svg>
  )
}
