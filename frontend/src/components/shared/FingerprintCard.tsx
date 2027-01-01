import { Fingerprint, X } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { isFingerprintSetUpHere, useAddFingerprint, useFingerprintAvailable } from '@/hooks/useFingerprint'
import { useSession } from '@/hooks/useSession'

/** Offers fingerprint sign-in once to each person on a device that can do it. */
export function FingerprintCard() {
  const { email, organisation } = useSession()
  const available = useFingerprintAvailable()
  const add = useAddFingerprint()
  const key = `business-os-fingerprint-offered:${email}`
  const [shown, setShown] = useState(() => !organisation.is_demo && !isFingerprintSetUpHere() && !localStorage.getItem(key))
  if (!shown || !available) return null
  const dismiss = () => {
    localStorage.setItem(key, 'yes')
    setShown(false)
  }
  return (
    <section aria-labelledby="fingerprint-offer" className="relative flex gap-4 rounded-xl border bg-card p-5 pr-12 sm:p-6 sm:pr-14">
      <Fingerprint className="size-10 shrink-0 text-primary" aria-hidden />
      <div>
        <h2 id="fingerprint-offer" className="text-lg font-semibold">
          {add.isSuccess ? 'Fingerprint is ready' : `Open ${organisation.name} with your fingerprint`}
        </h2>
        <p role="status" className="mt-0.5 max-w-prose text-muted-foreground">
          {add.isSuccess
            ? 'Next time, choose Use fingerprint to sign in on this device. Your password still works too.'
            : 'Set it up once, and next time one touch signs you in on this device. Your fingerprint stays on the device. Face or device PIN works too.'}
        </p>
        {add.error && <p role="alert" className="mt-2 text-critical">{add.error.message}</p>}
        <div className="mt-4 flex flex-wrap gap-3">
          {add.isSuccess ? <Button onClick={dismiss}>Done</Button> : (
            <>
              <Button disabled={add.isPending} onClick={() => add.mutate()}>
                {add.isPending ? 'Waiting for your finger…' : 'Set up fingerprint'}
              </Button>
              <Button variant="outline" disabled={add.isPending} onClick={dismiss}>Not now</Button>
            </>
          )}
        </div>
      </div>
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
