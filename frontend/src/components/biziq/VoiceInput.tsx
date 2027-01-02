import { Mic, Square } from 'lucide-react'
import { useState } from 'react'
import { LanguageButtons } from '@/components/shared/LanguagePicker'
import { canListen, useListen } from '@/hooks/useListen'
import { useLanguage, type Language } from '@/i18n/language'
import { cn } from '@/utils/cn'

/** Say the problem instead of typing it. What was heard goes in the box, to check before it is sent. */
export function VoiceInput({ disabled, onHeard }: { disabled?: boolean; onHeard: (text: string) => void }) {
  const page = useLanguage()
  const [picked, setPicked] = useState<Language | null>(null)
  const speaking = picked ?? page
  const voice = useListen(onHeard)
  if (!canListen) return null
  return (
    <div className="mt-4 rounded-lg bg-primary-soft/60 p-4">
      <div className="flex flex-wrap items-center gap-4">
        <button
          type="button"
          disabled={disabled}
          aria-pressed={voice.listening}
          aria-label={voice.listening ? 'Stop listening' : 'Speak your problem'}
          onClick={() => (voice.listening ? voice.stop() : voice.start(speaking))}
          className={cn(
            'relative grid size-14 shrink-0 place-items-center rounded-full text-white transition-colors disabled:opacity-60',
            voice.listening ? 'voice-ring bg-critical' : 'bg-primary hover:bg-primary-strong',
          )}
        >
          {voice.listening ? <Square aria-hidden className="size-5 fill-current" /> : <Mic aria-hidden className="size-6" />}
        </button>
        <div className="min-w-0 flex-1 basis-48">
          <p className="font-semibold">{voice.listening ? 'Listening. Speak now.' : 'Speak your problem'}</p>
          <p role="status" className="text-sm break-words text-muted-foreground">
            {voice.words ? <span translate="no" className="text-foreground">{voice.words}</span>
              : voice.listening ? 'It stops by itself when you pause.'
                : 'Press the microphone and say it as you would to a friend.'}
          </p>
        </div>
        {!voice.listening && <LanguageButtons label="Language you will speak" chosen={speaking} onChoose={setPicked} />}
      </div>
      {voice.error && <p role="alert" className="mt-3 text-critical">{voice.error}</p>}
      <p className="mt-3 text-sm text-muted-foreground">Your browser turns speech into text. In Chrome, Google does that.</p>
    </div>
  )
}
