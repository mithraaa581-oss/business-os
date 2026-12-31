import { X } from 'lucide-react'
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { Button } from '@/components/ui/button'
import { GUIDES } from './guides'

const STORE = 'business-os-guide'

interface Position {
  id: string
  step: number
}

const GuideContext = createContext<{ active: boolean; start: (id: string) => void }>({
  active: false,
  start: () => {},
})

export const useGuide = () => useContext(GuideContext)

function restore(): Position | null {
  try {
    const found = JSON.parse(sessionStorage.getItem(STORE) ?? 'null') as Position | null
    return GUIDES.find((guide) => guide.id === found?.id)?.steps[found!.step] ? found : null
  } catch {
    return null
  }
}

/** Dims everything but the target. Clicks pass through, so the person does the real thing. */
function Spotlight({ selector }: { selector: string }) {
  const [box, setBox] = useState<{ top: number; left: number; width: number; height: number } | null>(null)
  useEffect(() => {
    let frame = 0
    let last = ''
    let shown: Element | null = null
    const follow = () => {
      // The page may still be loading, or the form may change, so keep looking.
      const target = [...document.querySelectorAll(selector)].find((item) => item.getClientRects().length > 0)
      if (target && target !== shown) target.scrollIntoView({ block: 'center' })
      shown = target ?? null
      const rect = target?.getBoundingClientRect()
      const key = rect ? [rect.top, rect.left, rect.width, rect.height].map(Math.round).join() : ''
      if (key !== last) {
        last = key
        setBox(rect ? { top: rect.top - 6, left: rect.left - 6, width: rect.width + 12, height: rect.height + 12 } : null)
      }
      frame = requestAnimationFrame(follow)
    }
    follow()
    return () => cancelAnimationFrame(frame)
  }, [selector])
  if (!box) return null
  return (
    <div
      aria-hidden
      style={box}
      className="pointer-events-none fixed z-40 rounded-lg shadow-[0_0_0_200vmax_rgb(23_32_51/0.38)] ring-3 ring-primary"
    />
  )
}

/** Lets any page start a walkthrough, which carries on as the person moves between pages. */
export function GuideProvider({ children }: { children: ReactNode }) {
  const [position, setPosition] = useState(restore)
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const heading = useRef<HTMLHeadingElement>(null)
  const guide = GUIDES.find((item) => item.id === position?.id)
  const index = position?.step ?? 0
  const step = guide?.steps[index]

  const go = (next: Position | null) => {
    setPosition(next)
    if (!next) return sessionStorage.removeItem(STORE)
    sessionStorage.setItem(STORE, JSON.stringify(next))
    // The page a step belongs to is the last one named before it.
    const steps = GUIDES.find((item) => item.id === next.id)!.steps.slice(0, next.step + 1)
    const path = steps.findLast((item) => item.path)?.path
    if (!path) return
    const [page, query] = path.split('?')
    // Keep what was typed or run if the right page is already open.
    if (pathname !== page || (query && !`${search}&`.startsWith(`?${query}&`))) navigate(path)
  }

  useEffect(() => heading.current?.focus({ preventScroll: true }), [position])

  const value = useMemo(
    () => ({ active: position !== null, start: (id: string) => go({ id, step: 0 }) }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [position, pathname, search],
  )
  const last = guide && index === guide.steps.length - 1

  return (
    <GuideContext value={value}>
      {children}
      {guide && step && (
        <>
          {step.target && <Spotlight key={`${guide.id}-${index}`} selector={step.target} />}
          <section
            aria-label={`Guide: ${guide.title}`}
            onKeyDown={(event) => event.key === 'Escape' && go(null)}
            className="fixed inset-x-3 bottom-3 z-50 rounded-xl border bg-card p-4 shadow-[0_12px_40px_rgb(23_32_51/0.3)] sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96 sm:p-5"
          >
            <div className="flex items-start gap-3">
              <BiziqIcon follow mood="attentive" className="size-10 text-primary" />
              <div className="min-w-0 flex-1">
                <p className="text-sm text-muted-foreground">
                  {guide.title}, step {index + 1} of {guide.steps.length}
                </p>
                <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">
                  {step.title}
                </h2>
              </div>
              <button
                type="button"
                aria-label="Close the guide"
                onClick={() => go(null)}
                className="grid size-8 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
            <p className="mt-2">{step.text}</p>
            <div className="mt-4 flex items-center justify-between gap-3">
              <div aria-hidden className="h-1 w-24 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-primary transition-[width]"
                  style={{ width: `${((index + 1) / guide.steps.length) * 100}%` }}
                />
              </div>
              <div className="flex gap-2">
                {index > 0 && (
                  <Button variant="outline" size="sm" onClick={() => go({ id: guide.id, step: index - 1 })}>
                    Back
                  </Button>
                )}
                <Button size="sm" onClick={() => go(last ? null : { id: guide.id, step: index + 1 })}>
                  {last ? 'Finish' : 'Next'}
                </Button>
              </div>
            </div>
          </section>
        </>
      )}
    </GuideContext>
  )
}
