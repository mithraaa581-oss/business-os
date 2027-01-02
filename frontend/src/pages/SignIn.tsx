import { Fingerprint } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { RETURNING, SLOGAN, TAGLINE } from '@/brand'
import { LanguageButtons } from '@/components/shared/LanguagePicker'
import { LivingBackground } from '@/components/shared/LivingBackground'
import { Logo } from '@/components/shared/Logo'
import { Button, buttonVariants } from '@/components/ui/button'
import { SelectField, TextField } from '@/components/ui/field'
import { AgentConstellation } from '@/components/welcome/AgentConstellation'
import { isFingerprintSetUpHere, useFingerprintAvailable, useFingerprintSignIn } from '@/hooks/useFingerprint'
import { usePinHere, usePinSignIn } from '@/hooks/usePin'
import { useSignIn } from '@/hooks/useSession'
import { ApiError, api } from '@/services/api'
import type { RegisterInput } from '@/types/api'

const CURRENCIES = Intl.supportedValuesOf('currency')
const CURRENCY_NAMES = new Intl.DisplayNames(undefined, { type: 'currency' })
const LOCAL_TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone
const TIMEZONES = [...new Set([LOCAL_TIMEZONE, ...Intl.supportedValuesOf('timeZone')])].sort()

function FormError({ error }: { error: Error | null }) {
  if (!error) return null
  return (
    <p role="alert" className="rounded-md border border-critical/40 bg-critical/5 px-3 py-2.5 text-sm">
      {error.message}
    </p>
  )
}

function fieldErrors(error: Error | null) {
  return error instanceof ApiError ? error.fields : {}
}

function formValues<T>(event: FormEvent<HTMLFormElement>) {
  event.preventDefault()
  return Object.fromEntries(new FormData(event.currentTarget)) as T
}

function LoginForm() {
  const signIn = useSignIn(api.login)
  return (
    <form className="space-y-5" onSubmit={(event) => signIn.mutate(formValues(event))}>
      <FormError error={signIn.error} />
      <TextField label="Email" name="email" type="email" autoComplete="username" required />
      <TextField
        label="Password"
        name="password"
        type="password"
        autoComplete="current-password"
        required
      />
      <Button type="submit" className="w-full" disabled={signIn.isPending}>
        {signIn.isPending ? 'Signing in…' : 'Sign in'}
      </Button>
    </form>
  )
}

/** First on the page, for someone who has set it up in this browser. */
function FingerprintSignIn() {
  const signIn = useFingerprintSignIn()
  const available = useFingerprintAvailable()
  const [offered] = useState(isFingerprintSetUpHere) // stays, so a failed try can say why
  if (!available || !offered) return null
  return (
    <div className="mb-6 space-y-4">
      <FormError error={signIn.error} />
      <Button
        className="h-12 w-full"
        disabled={signIn.isPending}
        onClick={() => signIn.mutate(undefined)}
      >
        <Fingerprint aria-hidden />
        {signIn.isPending ? 'Waiting for your finger…' : 'Use fingerprint'}
      </Button>
    </div>
  )
}

/** Six digits, sent as soon as the last is typed. Only in a browser where a PIN was set. */
function PinSignIn() {
  const here = usePinHere()
  const signIn = usePinSignIn()
  const [pin, setPin] = useState('')
  const name = here.data?.name
  if (!name) return <div className="mb-6 empty:hidden"><FormError error={signIn.error} /></div>
  return (
    <div className="mb-6">
      <TextField
        label={`PIN for ${name}`}
        type="password"
        inputMode="numeric"
        autoComplete="off"
        maxLength={6}
        autoFocus
        className="h-12 w-full rounded-md border border-input bg-card px-3 text-center text-2xl tracking-[0.5em]"
        value={pin}
        disabled={signIn.isPending}
        error={signIn.error?.message}
        hint={signIn.isPending ? 'Opening…' : 'Type your 6 digits'}
        onChange={(event) => {
          const digits = event.target.value.replace(/\D/g, '')
          setPin(digits)
          if (digits.length === 6) signIn.mutate(digits, { onError: () => setPin('') })
        }}
      />
    </div>
  )
}

function QuickWays() {
  const pin = usePinHere().data?.name
  const fingerprint = useFingerprintAvailable() && isFingerprintSetUpHere()
  return (
    <>
      <FingerprintSignIn />
      <PinSignIn />
      {(pin || fingerprint) && (
        <p className="mb-6 flex items-center gap-3 text-sm text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">
          or use your password
        </p>
      )}
    </>
  )
}

function RegisterForm() {
  const register = useSignIn(api.register)
  const errors = fieldErrors(register.error)
  return (
    <form
      className="space-y-5"
      onSubmit={(event) => register.mutate(formValues<RegisterInput>(event))}
    >
      <FormError error={register.error} />
      <TextField
        label="Organisation name"
        name="organisation_name"
        autoComplete="organization"
        maxLength={120}
        error={errors.organisation_name}
        required
      />
      <div className="grid gap-5 sm:grid-cols-2">
        <SelectField label="Currency" name="currency" translate="no" defaultValue="" error={errors.currency} required>
          <option value="" disabled>
            Choose a currency
          </option>
          {CURRENCIES.map((code) => (
            <option key={code} value={code}>
              {code} – {CURRENCY_NAMES.of(code)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Time zone"
          name="timezone"
          translate="no"
          defaultValue={LOCAL_TIMEZONE}
          error={errors.timezone}
        >
          {TIMEZONES.map((zone) => (
            <option key={zone}>{zone}</option>
          ))}
        </SelectField>
      </div>
      <TextField
        label="Your name"
        name="full_name"
        autoComplete="name"
        maxLength={120}
        error={errors.full_name}
        required
      />
      <TextField
        label="Email"
        name="email"
        type="email"
        autoComplete="username"
        error={errors.email}
        required
      />
      <TextField
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        minLength={10}
        hint="At least 10 characters"
        error={errors.password}
        required
      />
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" required className="mt-0.5 size-4 shrink-0 accent-primary" />
        <span>
          I agree to the{' '}
          <a href="/#terms" target="_blank" className="font-semibold underline underline-offset-4">
            terms and privacy<span className="sr-only"> (opens in a new tab)</span>
          </a>
        </span>
      </label>
      <Button type="submit" className="w-full" disabled={register.isPending}>
        {register.isPending ? 'Creating organisation…' : 'Create organisation'}
      </Button>
    </form>
  )
}

export function SignIn({ registering }: { registering: boolean }) {
  return (
    <div className="grid min-h-dvh content-start lg:grid-cols-[minmax(24rem,5fr)_7fr] lg:content-stretch">
      <div className="relative isolate flex flex-col gap-8 border-b bg-muted p-6 sm:p-10 lg:justify-between lg:border-r lg:border-b-0 xl:p-14">
        <LivingBackground />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <a href="#welcome" aria-label="Business OS, back to the welcome page">
            <Logo />
          </a>
          <LanguageButtons label="Language" />
        </div>
        <div>
          <p className="max-w-[12ch] font-display text-[2.75rem] leading-none font-semibold tracking-[-0.02em] text-balance lg:text-[4rem]">
            {registering ? SLOGAN : RETURNING}
          </p>
          <p className="mt-4 max-w-[38ch] text-lg text-muted-foreground">{TAGLINE}</p>
        </div>
        <AgentConstellation cards={false} className="mx-auto hidden max-w-lg lg:block" />
      </div>
      <main className="grid place-items-center px-6 py-10">
        <div className="w-full max-w-sm">
          <h1 className="mb-6 page-title">
            {registering ? 'Create an organisation' : 'Welcome back'}
          </h1>
          {!registering && <QuickWays />}
          {registering ? <RegisterForm /> : <LoginForm />}
          <p className="mt-6 text-muted-foreground">
            {registering ? 'Already have an account?' : 'New to Business OS?'}{' '}
            <a
              href={registering ? '#sign-in' : '#register'}
              className={buttonVariants({ variant: 'link', size: 'inline' })}
            >
              {registering ? 'Sign in' : 'Create an organisation'}
            </a>
          </p>
        </div>
      </main>
    </div>
  )
}
