import { useSyncExternalStore } from 'react'
import { languageOf, type Language } from '@/i18n/language'
import { api } from '@/services/api'

/** Reads answers aloud: with the device's own voice if it has one for the language, or else the server's.
 *  One thing is read at a time, so this is shared by every button. */

export interface Speaking { id: string | null; phase: 'idle' | 'loading' | 'speaking'; error: string | null }

const IDLE: Speaking = { id: null, phase: 'idle', error: null }
const LONGEST = 480 // characters, about half a minute
// A moment of silence, played on the click itself. Phones only allow sound that starts with a tap.
const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA='

let state = IDLE
let turn = 0
const listeners = new Set<() => void>()
const player = new Audio()
const set = (next: Speaking) => {
  state = next
  listeners.forEach((tell) => tell())
}

const voices = () => window.speechSynthesis?.getVoices() ?? []
voices() // the first call only starts loading them

const voiceFor = (language: Language) => {
  const fits = voices().filter((voice) => voice.lang.toLowerCase().replace('_', '-').startsWith(language))
  return fits.find((voice) => voice.lang.endsWith('IN')) ?? fits[0]
}

/** What is worth hearing: the finding and the first step, without labels, lists or a cut-off sentence. */
export function spokenPart(answer: string) {
  const parts = [...answer.matchAll(/^\W*(Finding|Action)\W*:\s*([\s\S]*?)(?=^\W*(?:Finding|Evidence|Problem|Action|Impact|Approval)\W*:|(?![\s\S]))/gm)]
  const text = (parts.length ? parts.map((part) => part[2]).join(' ') : answer).replace(/^- /gm, '').replace(/\s+/g, ' ').trim()
  if (text.length <= LONGEST) return text
  const sentences = text.slice(0, LONGEST).match(/^.*[.!?।](?=\s)/s)
  return sentences ? sentences[0] : `${text.slice(0, LONGEST - 1).replace(/\s\S*$/, '')}…`
}

/** Call this on a click, when the words to read only come later. */
export function allowSound() {
  player.src = SILENCE
  player.play().catch(() => {})
}

export function stopSpeaking() {
  turn += 1
  window.speechSynthesis?.cancel()
  player.pause()
  set(IDLE)
}

/** When the page or answer it belongs to goes away. */
export const stopIfReading = (id: string) => {
  if (state.id === id) stopSpeaking()
}

export async function speak(id: string, text: string) {
  stopSpeaking()
  const mine = turn
  const done = (error: string | null = null) => mine === turn && set({ ...IDLE, id: error ? id : null, error })
  const language = languageOf(text)
  const voice = voiceFor(language)
  if (voice) {
    set({ id, phase: 'speaking', error: null })
    // In short pieces, because Chrome stops a long one half way.
    const pieces = text.match(/[^.!?।]+[.!?।]*\s*/g) ?? [text]
    pieces.forEach((piece, i) => {
      const words = new SpeechSynthesisUtterance(piece)
      words.voice = voice
      words.lang = voice.lang
      if (i === pieces.length - 1) words.onend = () => done()
      words.onerror = () => done()
      window.speechSynthesis.speak(words)
    })
    return
  }
  allowSound()
  set({ id, phase: 'loading', error: null })
  try {
    const sound = new Blob([await api.speech(text)], { type: 'audio/wav' })
    if (mine !== turn) return
    const address = URL.createObjectURL(sound)
    const finish = (error?: string) => {
      URL.revokeObjectURL(address)
      done(error)
    }
    player.onended = () => finish()
    player.src = address
    set({ id, phase: 'speaking', error: null })
    await player.play().catch((problem: Error) => {
      // Stopping it on purpose also lands here.
      if (mine === turn) finish(problem.name === 'NotAllowedError' ? 'Press Listen once more to hear it.' : "The sound couldn't be played.")
    })
  } catch (error) {
    done((error as Error).message)
  }
}

export function useSpeaking() {
  return useSyncExternalStore((tell) => {
    listeners.add(tell)
    return () => listeners.delete(tell)
  }, () => state)
}
