import { useEffect, useRef } from 'react'
import { cn } from '@/utils/cn'

interface Dot { x: number; y: number; dx: number; dy: number; agent: boolean }
interface Message { from: Dot; to: Dot; at: number }

const NAVY = '23 43 70'
const GOLD = '186 146 84'
const REACH = 140 // how close two dots are before a thread joins them
const TOUCH = 190 // how far the pointer reaches
const AGENTS = 9

/** A business as a living network: small dots are records, the nine larger ones are agents, and gold
 *  messages travel between them. Threads gather around the pointer. Decorative, and still for people who
 *  ask for less motion. It stops when it is off the screen. */
export function LivingBackground({ className }: { className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const element = canvas.current!
    const context = element.getContext('2d')
    if (!context) return
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
    let width = 0
    let height = 0
    let dots: Dot[] = []
    let messages: Message[] = []
    let pointer: { x: number; y: number } | null = null
    let frame = 0
    let last = 0
    let visible = true

    const fit = () => {
      const box = element.getBoundingClientRect()
      if (!box.width || !box.height) return
      const sharp = Math.min(devicePixelRatio || 1, 2)
      const count = Math.round(Math.min(90, Math.max(24, (box.width * box.height) / 13_000)))
      // Keeps the dots where they are when only the height changes, as on a phone whose address bar hides.
      if (dots.length !== count || box.width !== width) {
        dots = Array.from({ length: count }, (_, i) => ({
          x: Math.random() * box.width, y: Math.random() * box.height,
          dx: (Math.random() - 0.5) * 14, dy: (Math.random() - 0.5) * 14, agent: i < AGENTS,
        }))
        messages = []
      }
      width = box.width
      height = box.height
      element.width = Math.round(width * sharp)
      element.height = Math.round(height * sharp)
      context.setTransform(sharp, 0, 0, sharp, 0, 0)
      draw()
    }

    const line = (a: { x: number; y: number }, b: { x: number; y: number }, colour: string, alpha: number) => {
      context.strokeStyle = `rgb(${colour} / ${alpha})`
      context.beginPath()
      context.moveTo(a.x, a.y)
      context.lineTo(b.x, b.y)
      context.stroke()
    }

    const draw = () => {
      context.clearRect(0, 0, width, height)
      context.lineWidth = 1
      dots.forEach((a, i) => {
        for (const b of dots.slice(i + 1)) {
          const apart = Math.hypot(a.x - b.x, a.y - b.y)
          if (apart < REACH) line(a, b, NAVY, (1 - apart / REACH) * 0.17)
        }
        if (pointer) {
          const apart = Math.hypot(a.x - pointer.x, a.y - pointer.y)
          if (apart < TOUCH) line(a, pointer, GOLD, (1 - apart / TOUCH) * 0.55)
        }
      })
      for (const { x, y, agent } of dots) {
        context.beginPath()
        context.arc(x, y, agent ? 4 : 1.8, 0, 2 * Math.PI)
        context.fillStyle = agent ? `rgb(${GOLD} / 0.75)` : `rgb(${NAVY} / 0.28)`
        context.fill()
        if (agent) {
          context.beginPath()
          context.arc(x, y, 8.5, 0, 2 * Math.PI)
          context.strokeStyle = `rgb(${GOLD} / 0.35)`
          context.stroke()
        }
      }
      for (const { from, to, at } of messages) {
        context.beginPath()
        context.arc(from.x + (to.x - from.x) * at, from.y + (to.y - from.y) * at, 2.6, 0, 2 * Math.PI)
        context.fillStyle = `rgb(${GOLD} / ${Math.sin(at * Math.PI)})`
        context.fill()
      }
    }

    const move = (time: number) => {
      const passed = Math.min(0.05, (time - last) / 1000)
      last = time
      for (const dot of dots) {
        dot.x += dot.dx * passed
        dot.y += dot.dy * passed
        if (dot.x < -20 || dot.x > width + 20) dot.dx *= -1
        if (dot.y < -20 || dot.y > height + 20) dot.dy *= -1
        dot.x = Math.min(width + 20, Math.max(-20, dot.x))
        dot.y = Math.min(height + 20, Math.max(-20, dot.y))
      }
      messages = messages.map((message) => ({ ...message, at: message.at + passed * 0.7 })).filter(({ at }) => at < 1)
      if (messages.length < 6 && Math.random() < passed * 2.5) {
        const from = dots[Math.floor(Math.random() * Math.min(AGENTS, dots.length))]!
        const to = dots.find((dot) => dot !== from && Math.hypot(dot.x - from.x, dot.y - from.y) < REACH && Math.random() < 0.5)
        if (to) messages.push({ from, to, at: 0 })
      }
      draw()
      frame = requestAnimationFrame(move)
    }
    const run = () => {
      cancelAnimationFrame(frame)
      if (calm || !visible || document.hidden) return
      last = performance.now()
      frame = requestAnimationFrame(move)
    }
    const follow = (event: PointerEvent) => {
      if (calm || event.pointerType === 'touch' || !visible) return
      const box = element.getBoundingClientRect()
      pointer = { x: event.clientX - box.left, y: event.clientY - box.top }
    }
    const leave = () => { pointer = null }

    const size = new ResizeObserver(fit)
    size.observe(element)
    const view = new IntersectionObserver(([entry]) => {
      visible = !!entry?.isIntersecting
      run()
    })
    view.observe(element)
    window.addEventListener('pointermove', follow, { passive: true })
    document.addEventListener('pointerleave', leave)
    document.addEventListener('visibilitychange', run)
    return () => {
      cancelAnimationFrame(frame)
      size.disconnect()
      view.disconnect()
      window.removeEventListener('pointermove', follow)
      document.removeEventListener('pointerleave', leave)
      document.removeEventListener('visibilitychange', run)
    }
  }, [])
  return (
    <div aria-hidden className={cn('pointer-events-none absolute inset-0 -z-10 overflow-hidden print:hidden', className)}>
      <span className="aurora aurora-gold" />
      <span className="aurora aurora-blue" />
      <span className="aurora aurora-sage" />
      <canvas ref={canvas} className="living-threads absolute inset-0 size-full" />
    </div>
  )
}
