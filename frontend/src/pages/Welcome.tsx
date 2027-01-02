import { Mic } from 'lucide-react'
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { AgentIcon } from '@/components/shared/AgentIcon'
import { LanguageButtons, LanguagePicker } from '@/components/shared/LanguagePicker'
import { LivingBackground } from '@/components/shared/LivingBackground'
import { Logo } from '@/components/shared/Logo'
import { buttonVariants } from '@/components/ui/button'
import { AgentConstellation } from '@/components/welcome/AgentConstellation'
import { ConnectedVisual, ControlVisual, InsightVisual, VoiceVisual } from '@/components/welcome/FeatureVisuals'
import { useCreateOrganisation, useSessionQuery, useSignIn } from '@/hooks/useSession'
import { api } from '@/services/api'
import { cn } from '@/utils/cn'

const SECTIONS = [
  ['steps', 'How it works'],
  ['agents', 'Our agents'],
  ['features', 'Features'],
] as const

const STEPS = [
  { title: 'Connect', text: 'Bring business information and operations together.' },
  { title: 'Coordinate', text: 'Specialised agents analyse information and coordinate workflows.' },
  { title: 'Take control', text: 'Review insights, monitor performance and make informed decisions.' },
]

const AGENTS = [
  ['administration', 'Administration Agent', 'Keeps customer, supplier and document records complete.'],
  ['finance', 'Finance Agent', 'Tracks invoices, payments and cash flow.'],
  ['inventory', 'Inventory Agent', 'Watches stock, forecasts demand and compares suppliers.'],
  ['sales_marketing', 'Sales & Marketing Agent', 'Prioritises leads and measures what sells.'],
  ['customer_service', 'Customer Service Agent', 'Drafts replies and follows complaints to the end.'],
  ['hr', 'HR Agent', 'Organises leave, attendance and applications for you to decide.'],
  ['compliance', 'Compliance Agent', 'Follows your deadlines and finds missing documents.'],
  ['business_intelligence', 'Business Intelligence Agent', 'Compares costs and finds where money is wasted.'],
  ['risk', 'Risk & Fraud Agent', 'Finds bills charged twice and suspicious payment requests.'],
] as const

const FEATURES = [
  {
    visual: <ConnectedVisual />,
    points: [
      ['Centralised business operations', 'Stock, money, customers and staff records live in one place, with one list of what needs you.'],
      ['Connected departmental information', 'Agents ask each other for figures, so a late delivery and an unhappy customer show up as one problem.'],
    ],
  },
  {
    visual: <InsightVisual />,
    points: [
      ['Real-time business insights', 'Scores and warnings are worked out from your current records, and each one shows its evidence.'],
      ['Intelligent workflow coordination', 'Ask a question in your own words. The assistant picks the right agents and brings back one answer.'],
    ],
  },
  {
    visual: <VoiceVisual />,
    points: [
      ['Speak in English, Tamil or Hindi', 'Press the microphone and say what is wrong. The agents understand it, and answer in the same language.'],
      ['Hear the answer', 'BIZIQ reads out what it found and what to do first, so you can keep working with your hands.'],
    ],
  },
  {
    visual: <ControlVisual />,
    points: [
      ['Automated repetitive processes', 'Put routine checks on a schedule and find the results waiting for you.'],
      ['Human-controlled decision-making', 'Agents prepare orders, reminders and replies. Only a person can approve or send them.'],
    ],
  },
]

const wrap = 'mx-auto max-w-[82rem] px-5 sm:px-8 lg:px-12'
const heading = 'welcome-heading font-display text-[2.5rem] leading-[1.04] font-semibold tracking-[-0.015em] sm:text-[3.5rem]'
const section = 'scroll-mt-18 outline-none'
// The page's buttons: the shared ones with a little more presence.
const lift = 'rounded-lg transition-[background-color,border-color,box-shadow,translate] duration-200 hover:-translate-y-px active:translate-y-0'
const solid = cn(buttonVariants(), lift, 'px-5 shadow-[0_1px_2px_rgb(23_43_70/0.2),0_6px_16px_rgb(23_43_70/0.14)] hover:bg-[#223b5e] hover:shadow-[0_2px_4px_rgb(23_43_70/0.2),0_10px_24px_rgb(23_43_70/0.18)]')
const open = cn(buttonVariants({ variant: 'outline' }), lift, 'border-[#d5cfc2] bg-transparent hover:border-gold hover:bg-card')
const big = 'h-13 px-7 text-base lg:max-xl:px-4'
const raised = 'transition-[border-color,box-shadow] duration-300 hover:border-gold hover:shadow-[0_12px_32px_rgb(23_43_70/0.07)]'
const quiet = 'underline decoration-transparent underline-offset-6 transition-colors duration-200 hover:decoration-gold'

/** Scrolls without changing the address, where a # chooses the sign-in screens. */
function goTo(event: MouseEvent, id: string) {
  event.preventDefault()
  const target = document.getElementById(id)
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  target?.scrollIntoView({ behavior: calm ? 'auto' : 'smooth' })
  target?.focus({ preventScroll: true })
}

function SectionLinks({ className, onGo }: { className?: string; onGo?: () => void }) {
  return SECTIONS.map(([id, label]) => (
    <a
      key={id}
      href={`#${id}`}
      className={className}
      onClick={(event) => {
        goTo(event, id)
        onGo?.()
      }}
    >
      {label}
    </a>
  ))
}

/** The front door. Signed-out visitors enter through their own copy of the demo business. */
export function Welcome({ signedIn = false }: { signedIn?: boolean }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const header = useRef<HTMLElement>(null)
  const menuButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!menuOpen) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setMenuOpen(false)
      menuButton.current?.focus()
    }
    const onPress = (event: PointerEvent) => {
      if (!header.current?.contains(event.target as Node)) setMenuOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onPress)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onPress)
    }
  }, [menuOpen])
  const session = useSessionQuery().data
  const own = !!session && !session.organisation.is_demo
  const toSignIn = useCreateOrganisation('sign-in')
  // Whoever is signed in, also to the demo shop, is signed out first.
  const signIn = (className?: string) =>
    signedIn ? (
      <button type="button" disabled={toSignIn.isPending} onClick={toSignIn.start} className={cn(open, className)}>Sign in</button>
    ) : (
      <a href="#sign-in" className={cn(open, className)}>Sign in</a>
    )
  const demo = useSignIn(async () => {
    const session = await api.exploreDemo()
    window.history.replaceState(null, '', '/') // open on the overview, not back on this page
    window.scrollTo(0, 0)
    return session
  })
  const createOrganisation = useCreateOrganisation()
  const create = (className?: string) =>
    signedIn ? (
      <button type="button" disabled={createOrganisation.isPending} onClick={createOrganisation.start} className={cn(open, className)}>
        Create your organisation
      </button>
    ) : (
      <a href="#register" className={cn(open, className)}>Create your organisation</a>
    )
  const enter = (label: ReactNode, className?: string) =>
    signedIn ? (
      <Link to="/" onClick={() => window.scrollTo(0, 0)} className={cn(solid, className)}>{label}</Link>
    ) : (
      <button type="button" disabled={demo.isPending} onClick={() => demo.mutate(undefined)} className={cn(solid, className)}>
        {demo.isPending ? 'Opening…' : label}
      </button>
    )
  const failed = demo.error && <p role="alert" className="mt-4 text-critical">{demo.error.message}</p>

  return (
    <div className="overflow-x-clip bg-background">
      <a href="#main" onClick={(event) => goTo(event, 'main')} className="sr-only z-50 rounded-md bg-card px-4 py-2 font-semibold focus:not-sr-only focus:fixed focus:top-3 focus:left-3">
        Skip to content
      </a>
      <header ref={header} className="welcome-header sticky top-0 z-30 border-b bg-background/95 backdrop-blur-sm">
        <div className={cn(wrap, 'flex h-18 items-center justify-between gap-6')}>
          <a href="#main" aria-label="Business OS, top of the page" onClick={(event) => goTo(event, 'main')}>
            <Logo />
          </a>
          <nav aria-label="Main" className="hidden items-center gap-5 font-medium whitespace-nowrap md:flex lg:gap-8 xl:gap-10">
            <SectionLinks className="relative py-2 after:absolute after:inset-x-0 after:bottom-0.5 after:h-px after:origin-left after:scale-x-0 after:bg-gold after:transition-transform after:duration-300 hover:after:scale-x-100 focus-visible:after:scale-x-100" />
            <span className="flex items-center gap-3">
              {create('header-create hidden xl:inline-flex')}
              <LanguagePicker />
              {!own && signIn()}
              {enter('Get started')}
            </span>
          </nav>
          <LanguagePicker className="ml-auto md:hidden" />
          <button
            ref={menuButton}
            type="button"
            aria-expanded={menuOpen}
            aria-controls="menu"
            aria-label={menuOpen ? 'Close menu' : 'Open menu'}
            onClick={() => setMenuOpen(!menuOpen)}
            className="grid size-11 place-items-center rounded-lg border border-[#d5cfc2] transition-colors duration-200 hover:border-gold hover:bg-card md:hidden"
          >
            <span aria-hidden className="relative h-2.5 w-5">
              {[menuOpen && 'translate-y-[4.25px] rotate-45', menuOpen && '-translate-y-[4.25px] -rotate-45'].map((turn, i) => (
                <span key={i} className={cn('absolute left-0 h-[1.5px] w-full rounded-full bg-foreground transition-transform duration-300', i ? 'bottom-0' : 'top-0', turn)} />
              ))}
            </span>
          </button>
        </div>
        {menuOpen && (
          <nav id="menu" aria-label="Main" className={cn(wrap, 'welcome-menu absolute inset-x-0 top-full flex flex-col border-y bg-background pt-2 pb-6 shadow-[0_16px_32px_rgb(23_43_70/0.1)] md:hidden')}>
            <SectionLinks className="border-b py-3.5 text-lg font-medium" onGo={() => setMenuOpen(false)} />
            {enter('Get started', 'mt-5 h-13 text-base')}
            {!own && signIn('mt-3 h-13 text-base')}
            {create('mt-3 h-13 text-base')}
          </nav>
        )}
      </header>

      <main id="main" tabIndex={-1} className={section}>
        <div className="welcome-hero">
        <LivingBackground />
        <div className={cn(wrap, 'grid items-center gap-14 pt-12 pb-16 sm:pt-16 sm:pb-20 lg:min-h-[min(calc(100dvh-4.5rem),52rem)] lg:grid-cols-[minmax(0,10fr)_minmax(0,12fr)] lg:gap-10 lg:py-12')}>
          <div className="welcome-enter relative z-10">
            <p className="flex items-center gap-3 text-xs font-medium tracking-[0.1em] text-muted-foreground">
              <span aria-hidden className="h-px w-8 bg-gold" />
              INTELLIGENCE FOR BETTER BUSINESS
            </p>
            <h1 className="welcome-title mt-6 text-[clamp(2.75rem,13.6vw,5rem)] leading-[0.96] font-semibold tracking-[-0.028em] whitespace-nowrap lg:text-[clamp(3.75rem,6vw,5.75rem)]">
              Your business,
              <br />
              one step ahead.
            </h1>
            <p className="mt-7 max-w-[50ch] text-lg leading-[1.7] text-pretty text-muted-foreground lg:mt-8">
              Nine intelligent agents work together to simplify your operations, connect your business data and
              help you make smarter decisions. You stay in control of every move.
            </p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:gap-4 lg:mt-10 lg:max-xl:gap-3">
              {enter('Explore Business OS', big)}
              {create(big)}
              {!own && signIn(big)}
              <a href="#steps" onClick={(event) => goTo(event, 'steps')} className={cn(open, big)}>
                Discover how it works
              </a>
            </div>
            <div className="mt-7 flex flex-wrap items-center gap-x-4 gap-y-3">
              <p className="flex items-center gap-2 font-medium">
                <Mic aria-hidden className="size-4.5 text-primary-strong" />
                Speak or type in your language
              </p>
              <LanguageButtons label="Language" />
            </div>
            {failed}
            {createOrganisation.error && <p role="alert" className="mt-4 text-critical">{createOrganisation.error.message}</p>}
            {own && (
              <p className="mt-6 flex flex-wrap items-center gap-x-3 gap-y-2 text-muted-foreground">
                Already have an account? {signIn('h-11 text-foreground')}
              </p>
            )}
            {toSignIn.error && <p role="alert" className="mt-4 text-critical">{toSignIn.error.message}</p>}
          </div>
          <AgentConstellation className="welcome-enter [animation-delay:0.15s] mx-auto max-w-2xl max-sm:-mx-8 max-sm:w-auto lg:max-w-none" />
        </div>
        </div>

        <section id="steps" tabIndex={-1} aria-labelledby="steps-title" className={cn(section, 'border-b bg-muted')}>
          <div className={cn(wrap, 'py-20 lg:py-28')}>
            <div className="welcome-reveal grid gap-x-16 gap-y-5 lg:grid-cols-[3fr_2fr] lg:items-end">
              <h2 id="steps-title" className={cn(heading, 'text-[min(2.5rem,8.9vw)] leading-[1.08] sm:leading-[1.04]')}><span className="block">Everything connected.</span> <span className="block">Everything under control.</span></h2>
              <p className="max-w-[46ch] text-lg text-muted-foreground">Business operations work better when every department works together.</p>
            </div>
            <ol className="welcome-reveal mt-12 grid gap-5 md:grid-cols-3">
              {STEPS.map(({ title, text }, i) => (
                <li key={title} className={cn(raised, 'rounded-lg border bg-card p-7 lg:pb-10')}>
                  <span className="flex items-center gap-4 font-display text-2xl font-semibold after:h-px after:flex-1 after:bg-gold">0{i + 1}</span>
                  <h3 className="mt-8 font-display text-3xl font-semibold">{title}</h3>
                  <p className="mt-2 max-w-[34ch] text-muted-foreground">{text}</p>
                </li>
              ))}
            </ol>
            {!signedIn && (
              <p className="mt-8">
                <a href="#how-it-works" className="font-semibold underline decoration-gold decoration-2 underline-offset-6 hover:decoration-foreground">Try a worked example</a>
              </p>
            )}
          </div>
        </section>

        <section id="agents" tabIndex={-1} aria-labelledby="agents-title" className={section}>
          <div className={cn(wrap, 'grid gap-12 py-20 lg:grid-cols-[minmax(0,4fr)_minmax(0,9fr)] lg:gap-14 lg:py-28')}>
            <div className="welcome-reveal lg:sticky lg:top-28 lg:self-start">
              <h2 id="agents-title" className={cn(heading, 'lg:text-[3rem]')}>Meet your business intelligence team.</h2>
              <p className="mt-5 max-w-[36ch] text-lg text-muted-foreground">Nine specialised agents. One connected business ecosystem.</p>
            </div>
            <ul className="grid gap-4 sm:grid-cols-2 md:grid-cols-3">
              {AGENTS.map(([key, name, text]) => (
                <li key={key} className={cn(raised, 'group welcome-reveal rounded-lg border bg-card p-5')}>
                  <AgentIcon agent={key} tile className="size-11 rounded-full bg-primary-soft! text-foreground! transition-colors duration-300 group-hover:bg-primary! group-hover:text-white!" />
                  <h3 className="mt-5 text-lg leading-snug font-semibold">{name}</h3>
                  <p className="mt-1.5 text-muted-foreground">{text}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="features" tabIndex={-1} aria-labelledby="features-title" className={cn(section, 'border-t bg-card')}>
          <div className={cn(wrap, 'py-20 lg:py-28')}>
            <h2 id="features-title" className={cn(heading, 'welcome-reveal max-w-[24ch]')}>Designed to simplify the way business works.</h2>
            <div className="mt-14 space-y-20 lg:mt-20 lg:space-y-28">
              {FEATURES.map(({ visual, points }, i) => (
                <div key={points[0]![0]} className="welcome-reveal grid items-center gap-10 lg:grid-cols-2 lg:gap-20">
                  <div className={cn('min-w-0', i % 2 === 0 && 'lg:order-last')}>{visual}</div>
                  <div className="divide-y">
                    {points.map(([title, text]) => (
                      <div key={title} className="py-7 first:pt-0 last:pb-0">
                        <h3 className="font-display text-[1.875rem] leading-tight font-semibold">{title}</h3>
                        <p className="mt-2.5 max-w-[48ch] text-lg text-muted-foreground">{text}</p>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section aria-labelledby="start-title" className="border-t bg-primary-soft">
          <div className={cn(wrap, 'welcome-reveal flex flex-wrap items-end justify-between gap-x-16 gap-y-9 py-20 lg:py-28')}>
            <div>
              <h2 id="start-title" className={cn(heading, 'max-w-[22ch]')}>Make every business decision count.</h2>
              <p className="mt-5 max-w-[48ch] text-lg">Bring your operations together and move forward with greater clarity.</p>
            </div>
            <div>
              {enter('Get started with Business OS', big)}
              {failed}
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t">
        <div className={cn(wrap, 'flex flex-wrap items-start justify-between gap-x-16 gap-y-8 py-12')}>
          <div>
            <Logo />
            <p className="mt-3 max-w-[38ch] text-muted-foreground">Nine agents watch your stock, money and customers. You make every decision.</p>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-8 gap-y-3 font-medium">
            <SectionLinks className={quiet} />
            {own ? <Link to="/" className={quiet}>Overview</Link> : signedIn ? <button type="button" disabled={toSignIn.isPending} onClick={toSignIn.start} className={quiet}>Sign in</button> : <a href="#sign-in" className={quiet}>Sign in</a>}
            <a href="#terms" className={quiet}>Terms and privacy</a>
          </nav>
          <p className="w-full border-t pt-6 text-sm text-muted-foreground">© {new Date().getFullYear()} Business OS</p>
        </div>
      </footer>
    </div>
  )
}
