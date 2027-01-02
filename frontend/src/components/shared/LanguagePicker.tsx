import { Languages } from 'lucide-react'
import { useState } from 'react'
import { LANGUAGES, useLanguage, type Language } from '@/i18n/language'
import { chooseLanguage } from '@/i18n/translate'
import { cn } from '@/utils/cn'

/** Small, for the bar at the top of every page. */
export function LanguagePicker({ className }: { className?: string }) {
  const language = useLanguage()
  const [failed, setFailed] = useState(false)
  return (
    <label className={cn('relative flex h-10 items-center gap-1.5 rounded-md px-2 hover:bg-muted', className)}>
      <Languages aria-hidden className="size-4.5 shrink-0 text-muted-foreground" />
      <span className="sr-only">Language</span>
      <select
        value={language}
        translate="no"
        title={failed ? 'That language did not load. Try again.' : undefined}
        aria-invalid={failed || undefined}
        onChange={(event) => {
          setFailed(false)
          chooseLanguage(event.target.value as Language).catch(() => setFailed(true))
        }}
        className="max-w-24 appearance-none bg-transparent text-sm font-medium outline-none"
      >
        {Object.entries(LANGUAGES).map(([key, name]) => <option key={key} value={key} lang={key}>{name}</option>)}
      </select>
    </label>
  )
}

/** Larger, where there is room to show that all three are offered. */
export function LanguageButtons({ className, chosen, onChoose, label }: {
  className?: string
  chosen?: Language
  onChoose?: (language: Language) => void
  label: string
}) {
  const language = useLanguage()
  const now = chosen ?? language
  return (
    <div role="group" aria-label={label} className={cn('inline-flex rounded-full border bg-card p-1', className)}>
      {(Object.keys(LANGUAGES) as Language[]).map((key) => (
        <button
          key={key}
          type="button"
          lang={key}
          translate="no"
          aria-pressed={now === key}
          onClick={() => (onChoose ? onChoose(key) : void chooseLanguage(key).catch(() => {}))}
          className="rounded-full px-3.5 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground aria-pressed:bg-primary aria-pressed:text-white"
        >
          {LANGUAGES[key]}
        </button>
      ))}
    </div>
  )
}
