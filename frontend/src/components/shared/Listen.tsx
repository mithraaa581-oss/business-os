import { LoaderCircle, Square, Volume2 } from 'lucide-react'
import { useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { speak, stopIfReading, stopSpeaking, useSpeaking } from '@/utils/speak'

/** Reads something aloud, and stops when pressed again or when the page is left. */
export function Listen({ id, text, label = 'Listen', variant = 'outline', size = 'sm' }: {
  id: string
  text: string
  label?: string
  variant?: 'outline' | 'ghost'
  size?: 'sm' | 'default'
}) {
  const now = useSpeaking()
  const mine = now.id === id
  useEffect(() => () => stopIfReading(id), [id])
  return (
    <>
      <Button
        type="button"
        size={size}
        variant={variant}
        onClick={() => (mine && now.phase !== 'idle' ? stopSpeaking() : void speak(id, text))}
      >
        {mine && now.phase === 'loading' ? <LoaderCircle aria-hidden className="animate-spin" />
          : mine && now.phase === 'speaking' ? <Square aria-hidden /> : <Volume2 aria-hidden />}
        {mine && now.phase === 'loading' ? 'Getting the voice ready…' : mine && now.phase === 'speaking' ? 'Stop' : label}
      </Button>
      {mine && now.error && <span role="alert" className="text-sm text-critical">{now.error}</span>}
    </>
  )
}
