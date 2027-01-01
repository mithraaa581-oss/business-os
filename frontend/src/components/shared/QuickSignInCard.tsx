import { CircleCheck, Fingerprint, KeyRound, X } from 'lucide-react'
import { useState, type ComponentType, type ReactNode } from 'react'
import { PinForm } from '@/components/shared/PinForm'
import { Button } from '@/components/ui/button'
import { isFingerprintSetUpHere, useAddFingerprint, useFingerprintAvailable } from '@/hooks/useFingerprint'
import { isPhone, usePinHere } from '@/hooks/usePin'
import { useSession } from '@/hooks/useSession'

function Option({ icon: Icon, title, text, ready, children }: {
  icon: ComponentType<{ className?: string }>
  title: string
  text: string
  ready: boolean
  children: ReactNode
}) {
  return (
    <div className="min-w-0 flex-1 basis-72 rounded-lg border bg-background p-4">
      <h3 className="flex items-center gap-2.5 font-semibold">
        <Icon className="size-6 shrink-0 text-primary" aria-hidden />
        {title}
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">{text}</p>
      {ready ? (
        <p role="status" className="mt-4 flex items-center gap-2 font-medium text-success">
          <CircleCheck className="size-5" aria-hidden />
          Ready. Use it next time.
        </p>
      ) : children}
    </div>
  )
}

/** Two quicker ways in, offered once to each person in a browser, right after they create their organisation. */
export function QuickSignInCard() {
  const { email, organisation } = useSession()
  const canUseFingerprint = useFingerprintAvailable()
  const add = useAddFingerprint()
  const pin = usePinHere()
  const key = `business-os-quick-sign-in-offered:${email}`
  const [shown, setShown] = useState(() => !organisation.is_demo && !isFingerprintSetUpHere() && !localStorage.getItem(key))
  const [pinSet, setPinSet] = useState(false)
  const [choosingPin, setChoosingPin] = useState(false)
  if (!shown || !pin.data || (pin.data.name && !pinSet)) return null
  const dismiss = () => {
    localStorage.setItem(key, 'yes')
    setShown(false)
  }
  const fingerprint = (
    <Option
      key="fingerprint" icon={Fingerprint} title="Fingerprint" ready={add.isSuccess}
      text={canUseFingerprint ? 'One touch signs you in. Your fingerprint stays on this device.' : "This device or browser can't use a fingerprint here. Choose a PIN."}
    >
      <Button className="mt-4" disabled={!canUseFingerprint || add.isPending} onClick={() => add.mutate()}>
        {add.isPending ? 'Waiting for your finger…' : 'Add fingerprint'}
      </Button>
      {add.error && <p role="alert" className="mt-2 text-sm text-critical">{add.error.message}</p>}
    </Option>
  )
  const digits = (
    <Option key="pin" icon={KeyRound} title="PIN" ready={pinSet} text="Type 6 digits to sign in. They work only on this device.">
      {choosingPin ? <PinForm onDone={() => setPinSet(true)} />
        : <Button className="mt-4" onClick={() => setChoosingPin(true)}>Add PIN</Button>}
    </Option>
  )
  const done = add.isSuccess || pinSet
  return (
    <section aria-labelledby="quick-offer" className="relative rounded-xl border bg-card p-5 sm:p-6">
      <h2 id="quick-offer" className="pr-10 text-lg font-semibold">How do you want to open {organisation.name} next time?</h2>
      <p className="mt-0.5 max-w-prose text-muted-foreground">Choose one, or both. Your password always works too.</p>
      <div className="mt-4 flex flex-wrap items-stretch gap-4">{isPhone() ? [fingerprint, digits] : [digits, fingerprint]}</div>
      <Button variant={done ? 'default' : 'ghost'} className="mt-4" onClick={dismiss}>{done ? 'Done' : 'Not now'}</Button>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={dismiss}
        className="absolute top-3 right-3 grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-muted"
      >
        <X className="size-4" aria-hidden />
      </button>
    </section>
  )
}
