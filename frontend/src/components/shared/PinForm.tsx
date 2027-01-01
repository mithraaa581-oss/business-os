import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { TextField } from '@/components/ui/field'
import { useSetPin } from '@/hooks/usePin'

const DIGITS = {
  type: 'password', inputMode: 'numeric', pattern: '[0-9]{6}', minLength: 6, maxLength: 6, required: true,
  autoComplete: 'off', title: '6 digits',
} as const

/** Choosing a PIN for this browser, typed twice because it can't be seen. */
export function PinForm({ label = 'Set PIN', onDone }: { label?: string; onDone?: () => void }) {
  const set = useSetPin()
  const [pin, setPin] = useState('')
  const [again, setAgain] = useState('')
  const differs = again.length === 6 && again !== pin
  const clean = (text: string) => text.replace(/\D/g, '')
  return (
    <form
      className="mt-4 flex flex-wrap items-start gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (pin !== again) return
        set.mutate(pin, { onSuccess: () => { setPin(''); setAgain(''); onDone?.() } })
      }}
    >
      <div className="w-40"><TextField label="6-digit PIN" {...DIGITS} value={pin} error={set.error?.message} onChange={(e) => { set.reset(); setPin(clean(e.target.value)) }} /></div>
      <div className="w-40"><TextField label="Type it again" {...DIGITS} value={again} error={differs ? "The PINs don't match." : undefined} onChange={(e) => setAgain(clean(e.target.value))} /></div>
      <Button type="submit" className="mt-[1.625rem] h-11" disabled={set.isPending || differs}>{set.isPending ? 'Saving…' : label}</Button>
    </form>
  )
}
