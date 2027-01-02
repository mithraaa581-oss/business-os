import { useCallback, useEffect, useRef, useState } from 'react'
import type { Language } from '@/i18n/language'

interface Heard { isFinal: boolean; 0: { transcript: string } }
interface Recogniser {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: (event: { results: ArrayLike<Heard> }) => void
  onerror: (event: { error: string }) => void
  onend: () => void
  start: () => void
  stop: () => void
  abort: () => void
}

const found = window as unknown as Record<string, (new () => Recogniser) | undefined>
const Recognition = found.SpeechRecognition ?? found.webkitSpeechRecognition
/** Firefox and some others have no speech recognition, so they show no microphone. */
export const canListen = !!Recognition

const SPOKEN: Record<Language, string> = { en: 'en-IN', ta: 'ta-IN', hi: 'hi-IN' }

const PROBLEMS: Record<string, string> = {
  'not-allowed': 'The microphone is blocked. Allow it for this site in your browser, then try again.',
  'service-not-allowed': "This browser doesn't allow speech here. Type instead, or try Chrome.",
  'audio-capture': 'No microphone was found. Connect one, or type instead.',
  'no-speech': "I didn't hear anything. Press the microphone and speak again.",
  network: "Speech needs the internet, and it couldn't be reached. Type instead, or try again.",
  'language-not-supported': "This browser can't understand that language. Try Chrome.",
}

/** Turns speech into text. The browser does the listening; it stops by itself after a pause. */
export function useListen(onHeard: (text: string) => void) {
  const [listening, setListening] = useState(false)
  const [words, setWords] = useState('') // as they are being spoken
  const [error, setError] = useState<string | null>(null)
  const recogniser = useRef<Recogniser | null>(null)
  const tell = useRef(onHeard)
  useEffect(() => {
    tell.current = onHeard
  })
  useEffect(() => () => { recogniser.current?.abort() }, [])

  const start = useCallback((language: Language) => {
    if (!Recognition || recogniser.current) return
    const now = new Recognition()
    let text = ''
    now.lang = SPOKEN[language]
    now.interimResults = true
    now.continuous = false
    now.onresult = ({ results }) => {
      text = Array.from(results, (result) => result[0].transcript).join('').trim()
      setWords(text)
    }
    now.onerror = ({ error: kind }) => {
      if (kind !== 'aborted') setError(PROBLEMS[kind] ?? "That couldn't be heard. Try again, or type instead.")
    }
    now.onend = () => {
      recogniser.current = null
      setListening(false)
      setWords('')
      if (text) {
        setError(null)
        tell.current(text)
      }
    }
    recogniser.current = now
    setError(null)
    setWords('')
    try {
      now.start()
      setListening(true)
    } catch {
      recogniser.current = null
      setError("The microphone couldn't start. Try again.")
    }
  }, [])
  const stop = useCallback(() => { recogniser.current?.stop() }, []) // what was heard so far is kept
  return { listening, words, error, start, stop }
}
