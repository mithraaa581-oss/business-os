import { X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { BiziqIcon } from '@/components/biziq/BiziqIcon'
import { Button, buttonVariants } from '@/components/ui/button'
import { useSession } from '@/hooks/useSession'
import { useGuide } from './GuideProvider'

/** BIZIQ introduces itself once to each person on this browser. */
export function WelcomeCard() {
  const { full_name, email } = useSession()
  const guide = useGuide()
  const key = `business-os-welcomed:${email}`
  const [shown, setShown] = useState(() => !localStorage.getItem(key))
  if (!shown) return null
  const dismiss = () => {
    localStorage.setItem(key, 'yes')
    setShown(false)
  }
  return (
    <section aria-labelledby="welcome" className="relative flex gap-4 rounded-xl bg-primary-soft p-5 pr-12 sm:p-6 sm:pr-14">
      <BiziqIcon follow className="size-12 text-primary" />
      <div>
        <h2 id="welcome" className="text-lg font-semibold">Hello {full_name.split(' ')[0]}, I'm BIZIQ</h2>
        <p className="mt-0.5 max-w-prose">
          I can show you around, or walk you through a job such as adding stock, on the real screens.
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Button onClick={() => { dismiss(); guide.start('tour') }}>Show me around</Button>
          <Link to="/guide" onClick={dismiss} className={buttonVariants({ variant: 'outline' })}>
            Choose a job
          </Link>
        </div>
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={dismiss}
        className="absolute top-3 right-3 grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-card"
      >
        <X className="size-4" aria-hidden />
      </button>
    </section>
  )
}
