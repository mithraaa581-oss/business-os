import { ALargeSmall, ArrowLeft, Building2, ChevronDown, Fingerprint, FlaskConical, LogOut, Menu } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router'
import { BiziqLauncher } from '@/components/biziq/BiziqLauncher'
import { LanguagePicker } from '@/components/shared/LanguagePicker'
import { Logo } from '@/components/shared/Logo'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Sheet, SheetContent, SheetTrigger } from '@/components/ui/sheet'
import { GuideProvider } from '@/components/guide/GuideProvider'
import { useAttention } from '@/hooks/useAttention'
import { useCreateOrganisation, useLeaveDemo, useOpenDemo, useSession, useSignOut } from '@/hooks/useSession'
import { cn } from '@/utils/cn'
import { setTextSize, textSize } from '@/utils/textSize'
import { formatNumber } from '@/utils/format'
import { Backdrop } from './Backdrop'
import { SECTIONS } from './navigation'

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const { waiting } = useAttention()
  const { permissions } = useSession()
  const row = 'flex h-8.5 items-center gap-3 rounded-md px-3 whitespace-nowrap'
  return (
    <div className="flex h-full flex-col overflow-y-auto px-3 py-5">
      <Link to="/welcome" aria-label="Business OS welcome page" className="mb-7 self-start rounded-md px-3">
        <Logo />
      </Link>
      <nav aria-label="Main">
        {SECTIONS.map((section) => (
          <div key={section.title} className="mb-5">
            <p className="mb-1.5 px-3 text-xs font-medium text-sidebar-muted">{section.title}</p>
            <ul className="space-y-0.5">
              {section.pages.filter(({ needs }) => !needs || permissions.includes(needs)).map(({ label, icon: Icon, to }) => (
                <li key={label}>
                  <NavLink
                    to={to}
                    end={to === '/'}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        row,
                        'font-medium text-sidebar-foreground hover:bg-sidebar-accent',
                        isActive && 'bg-primary font-semibold text-white hover:bg-primary',
                      )
                    }
                  >
                    <Icon className="size-[1.125rem] shrink-0 [--biziq-eye:var(--color-muted)] in-aria-[current=page]:[--biziq-eye:var(--color-primary)]" aria-hidden />
                    {label}
                    {to === '/approvals' && waiting > 0 && (
                      <span className="ml-auto rounded-full bg-gold px-2 text-xs font-semibold text-nav">
                        {formatNumber(waiting)}
                        <span className="sr-only"> waiting for you</span>
                      </span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <Link
          to="/welcome#terms"
          onClick={onNavigate}
          className="block px-3 text-sm text-muted-foreground hover:text-foreground hover:underline"
        >
          Terms and privacy
        </Link>
      </nav>
    </div>
  )
}

function initials(name: string) {
  const words = name.trim().split(/\s+/)
  return [words[0], ...words.slice(1).slice(-1)].map((word) => Array.from(word ?? '')[0]).join('').toUpperCase()
}

function UserMenu() {
  const session = useSession()
  const signOut = useSignOut()
  const create = useCreateOrganisation()
  const openDemo = useOpenDemo()
  const leaveDemo = useLeaveDemo()
  const [size, setSize] = useState(textSize)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex h-10 items-center gap-2 rounded-md px-2 hover:bg-muted">
        <span
          aria-hidden
          className="grid size-8 place-items-center rounded-full bg-primary-soft text-sm font-semibold text-primary-strong"
        >
          {initials(session.full_name)}
        </span>
        <span className="sr-only font-medium sm:not-sr-only">{session.full_name}</span>
        <span className="hidden text-muted-foreground sm:inline">{session.role}</span>
        <ChevronDown className="size-4 text-muted-foreground" aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <p className="border-b px-3 pt-2 pb-3 text-sm text-muted-foreground">{session.email}</p>
        <DropdownMenuItem
          onSelect={(event) => {
            event.preventDefault()
            const next = size === 'large' ? 'standard' : 'large'
            setTextSize(next)
            setSize(next)
          }}
        >
          <ALargeSmall aria-hidden />
          {size === 'large' ? 'Use standard text' : 'Use larger text'}
        </DropdownMenuItem>
        {!session.organisation.is_demo && (
          <DropdownMenuItem asChild>
            <Link to="/quick-sign-in">
              <Fingerprint aria-hidden />
              Fingerprint and PIN
            </Link>
          </DropdownMenuItem>
        )}
        {!session.organisation.is_demo && (
          <DropdownMenuItem
            disabled={openDemo.isPending}
            onSelect={(event) => {
              event.preventDefault()
              openDemo.mutate('/')
            }}
          >
            <FlaskConical aria-hidden />
            {openDemo.isError ? openDemo.error.message : openDemo.isPending ? 'Opening the demo shop…' : 'Open the demo shop'}
          </DropdownMenuItem>
        )}
        {session.organisation.is_demo && !session.home && (
          <DropdownMenuItem
            disabled={create.isPending}
            onSelect={(event) => {
              event.preventDefault()
              create.start()
            }}
          >
            <Building2 aria-hidden />
            {create.error ? 'That failed. Try again' : 'Create your organisation'}
          </DropdownMenuItem>
        )}
        {session.home && (
          <DropdownMenuItem
            disabled={leaveDemo.isPending}
            onSelect={(event) => {
              event.preventDefault()
              leaveDemo.mutate()
            }}
          >
            <ArrowLeft aria-hidden />
            {leaveDemo.isError ? leaveDemo.error.message : `Back to ${session.home}`}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem
          disabled={signOut.isPending}
          onSelect={(event) => {
            event.preventDefault()
            signOut.mutate()
          }}
        >
          <LogOut aria-hidden />
          {signOut.isError ? 'Sign-out failed. Try again' : 'Sign out'}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function AppShell() {
  const { organisation, home } = useSession()
  const leaveDemo = useLeaveDemo()
  const [menuOpen, setMenuOpen] = useState(false)
  return (
    <GuideProvider>
    <div className="relative isolate min-h-dvh lg:pl-60 print:pl-0">
      <Backdrop className="lg:left-60" />
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-4 py-2 font-semibold focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 hidden w-60 border-r bg-muted lg:block print:hidden">
        <Navigation />
      </aside>
      <header className="sticky top-0 z-30 flex print:hidden h-14 items-center gap-3 border-b bg-card px-4 sm:px-6 lg:px-8">
        <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Open navigation" className="-ml-2 lg:hidden">
              <Menu aria-hidden />
            </Button>
          </SheetTrigger>
          <SheetContent title="Navigation">
            <Navigation onNavigate={() => setMenuOpen(false)} />
          </SheetContent>
        </Sheet>
        <p translate="no" className="min-w-0 truncate font-medium">{organisation.name}</p>
        {organisation.is_demo && (
          <span className="flex shrink-0 items-center gap-1.5 rounded-md bg-warning/12 px-2 py-1 text-xs font-semibold text-warning-strong">
            <FlaskConical className="size-3.5" aria-hidden />
            <span>DEMO<span className="hidden font-medium sm:inline">: made-up records</span></span>
          </span>
        )}
        {home && (
          <Button variant="outline" size="sm" className="hidden min-w-0 shrink md:inline-flex" disabled={leaveDemo.isPending} onClick={() => leaveDemo.mutate()}>
            <ArrowLeft aria-hidden />
            <span className="truncate">{leaveDemo.isError ? leaveDemo.error.message : `Back to ${home}`}</span>
          </Button>
        )}
        <div className="ml-auto flex shrink-0 items-center gap-1">
          <LanguagePicker />
          <UserMenu />
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto max-w-[90rem] px-4 pt-6 pb-28 outline-none sm:px-6 lg:px-8 lg:pt-8">
        <Outlet />
      </main>
      <BiziqLauncher />
    </div>
    </GuideProvider>
  )
}
