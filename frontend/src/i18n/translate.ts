/** Shows the whole site in Tamil or Hindi.
 *
 *  Pages and the server write English. This looks each piece of text up in a dictionary as it appears on
 *  the page, and keeps the English, so switching back is exact. What isn't in the dictionary stays English.
 *  Nothing is sent anywhere. Anything inside translate="no" is left alone.
 *
 *  A dictionary key is English text. {1}, {2} stand for numbers and dates; {a}, {b} for any words.
 */
import { language, locale, remember, type Language } from './language'

type Dictionary = Record<string, string>
const LOAD: Record<Exclude<Language, 'en'>, () => Promise<{ default: Dictionary }>> = {
  ta: () => import('./ta.json'),
  hi: () => import('./hi.json'),
}

let words: Dictionary = {}
let patterns: { test: RegExp; slots: string[]; to: string }[] = []
let moments = /\d(?:[\d,.:]*\d)?/g // numbers, and dates once the month names are known
let months = new Map<string, string>() // English month and weekday names to local ones
const known = new Map<string, string>()
/** Filled in while the dictionaries are made, to find what is missing. */
const missing = (window as { __untranslated?: Set<string> }).__untranslated

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

function names(where: string | undefined, width: 'long' | 'short') {
  const month = new Intl.DateTimeFormat(where, { month: width, timeZone: 'UTC' })
  const together = new Intl.DateTimeFormat(where, { day: 'numeric', month: width, timeZone: 'UTC' })
  const weekday = new Intl.DateTimeFormat(where, { weekday: width, timeZone: 'UTC' })
  return [
    ...Array.from({ length: 12 }, (_, i) => month.format(new Date(Date.UTC(2026, i, 1)))),
    // Some languages write a month differently beside a day.
    ...Array.from({ length: 12 }, (_, i) =>
      together.formatToParts(new Date(Date.UTC(2026, i, 1))).find((part) => part.type === 'month')!.value),
    ...Array.from({ length: 7 }, (_, i) => weekday.format(new Date(Date.UTC(2026, 5, i + 1)))),
  ]
}

function prepare(dictionary: Dictionary) {
  words = dictionary
  known.clear()
  months = new Map()
  const local = locale()
  for (const width of ['long', 'short'] as const) {
    const here = names(local, width)
    names('en-US', width).forEach((name, i) => months.set(name, here[i]!))
  }
  const all = [...new Set([...months.keys(), ...months.values()])].sort((a, b) => b.length - a.length).map(escape)
  const name = `(?<![\\p{L}\\p{M}])(?:${all.join('|')})(?![\\p{L}\\p{M}])`
  const number = '\\d(?:[\\d,.:]*\\d)?(?: ?[AaPp][Mm](?![A-Za-z]))?'
  const join = '[.,]{0,2} '
  moments = new RegExp(`(?:(?:${number}|${name})${join})*${name}(?:${join}(?:${number}|${name}))*|${number}`, 'gu')
  patterns = Object.entries(dictionary)
    .filter(([from]) => /\{[a-z]\}/.test(from))
    // The most particular one first.
    .sort(([a], [b]) => b.replace(/\{\w\}/g, '').length - a.replace(/\{\w\}/g, '').length)
    .map(([from, to]) => {
      const slots: string[] = []
      const test = from.split(/(\{[a-z]\})/).map((part) => {
        if (!/^\{[a-z]\}$/.test(part)) return escape(part)
        slots.push(part)
        return '(.+?)'
      })
      return { test: new RegExp(`^${test.join('')}$`, 's'), slots, to }
    })
}

const localDate = (text: string) =>
  text.replace(/[A-Z][a-z]+/g, (word) => months.get(word) ?? word)

function look(text: string, depth: number): string | null {
  const exact = words[text]
  if (exact !== undefined) return exact
  const found: string[] = []
  const key = text.replace(moments, (piece) => `{${found.push(localDate(piece))}}`)
  if (found.length) {
    if (/^[\s\d{}.,:;%$₹€£+–−-]*$/.test(key)) return localDate(text)
    const numbered = words[key]
    if (numbered !== undefined) return numbered.replace(/\{(\d)\}/g, (_, i) => found[Number(i) - 1] ?? '')
  }
  for (const { test, slots, to } of patterns) {
    const match = test.exec(text)
    if (!match) continue
    const values = new Map(slots.map((slot, i) => {
      const value = match[i + 1]!
      return [slot, depth ? look(value, depth - 1) ?? value : value]
    }))
    return to.replace(/\{[a-z]\}/g, (slot) => values.get(slot) ?? '')
  }
  // A name, then when: "Finance & Payment, 2 Jan 2027, 2:14 PM".
  const when = /^(.{3,}?), (\d.*)$/s.exec(text)
  if (when && /^[\s{}\d.,]*$/.test(when[2]!.replace(moments, '{1}'))) {
    return `${look(when[1]!, 0) ?? when[1]}, ${localDate(when[2]!)}`
  }
  // Several sentences or lines, each known by itself.
  const parts = text.split(/(\n+|(?<=[.!?:;]) +)/)
  if (parts.length < 2) return null
  let any = false
  const joined = parts.map((part) => {
    if (!/[A-Za-z]/.test(part)) return part
    const one = look(part, depth)
    if (one === null) return part
    any = true
    return one
  })
  return any ? joined.join('') : null
}

/** The text in the chosen language, or as it is when there is no translation. */
export function t(text: string): string {
  if (language() === 'en' || !/[A-Za-z]/.test(text)) return text
  const before = known.get(text)
  if (before !== undefined) return before
  const core = text.trim().replace(/[ \t\n]+(?=\S)/g, (gap) => (gap.includes('\n') ? '\n' : ' '))
  const found = look(core, 2)
  if (found === null) missing?.add(core)
  const result = found === null ? text : /^\s*/.exec(text)![0] + found + /\s*$/.exec(text)![0]
  if (known.size > 5000) known.clear()
  known.set(text, result)
  return result
}

// ---- The page ----

const SKIP = '[translate="no"], script, style, textarea, code'
const ATTRIBUTES = ['placeholder', 'aria-label', 'title', 'alt']
const original = new WeakMap<Node, string>() // the English of each piece of text
const shown = new WeakMap<Node, string>() // what was put there instead
const attributes = new WeakMap<Element, Map<string, { from: string; to: string }>>()

const english = (node: Text) => {
  // React only writes when its own text changes, so anything new here is new English.
  if (node.data !== shown.get(node)) original.set(node, node.data)
  return original.get(node) ?? node.data
}

/** Neighbouring pieces are one sentence, such as "3" + " waiting", so they are looked up together. */
function translateRun(run: Text[]) {
  const from = run.map(english)
  const whole = from.join('')
  const to = t(whole)
  run.forEach((node, i) => {
    const next = to === whole ? from[i]! : i ? '' : to
    shown.set(node, next)
    if (node.data !== next) node.data = next
  })
}

function translateChildren(parent: Node) {
  let run: Text[] = []
  for (const child of [...parent.childNodes, null]) {
    if (child instanceof Text) run.push(child)
    else if (run.length) {
      translateRun(run)
      run = []
    }
  }
}

function translateAttributes(element: Element) {
  for (const name of ATTRIBUTES) {
    const now = element.getAttribute(name)
    if (now === null) continue
    const kept = attributes.get(element) ?? new Map<string, { from: string; to: string }>()
    attributes.set(element, kept)
    const before = kept.get(name)
    const from = before && before.to === now ? before.from : now
    const to = t(from)
    kept.set(name, { from, to })
    if (to !== now) element.setAttribute(name, to)
  }
}

function translateAll(root: Node) {
  const at = root instanceof Element ? root : root.parentElement
  if (!at || at.closest(SKIP)) {
    // The words inside a text box are someone's own, but its placeholder isn't.
    if (at?.matches('textarea') && !at.closest('[translate="no"]')) translateAttributes(at)
    return
  }
  if (!(root instanceof Element)) return translateChildren(at)
  translateAttributes(root)
  translateChildren(root)
  for (const child of root.children) translateAll(child)
}

const observer = new MutationObserver((changes) => {
  const touched = new Set<Node>()
  for (const { type, target, addedNodes } of changes) {
    if (type === 'attributes') translateAttribute(target as Element)
    else if (type === 'characterData') {
      if ((target as Text).data !== shown.get(target) && target.parentNode) touched.add(target.parentNode)
    } else {
      touched.add(target)
      addedNodes.forEach((node) => node instanceof Element && node.isConnected && translateAll(node))
    }
  }
  touched.forEach((parent) => {
    if (parent instanceof Element && parent.isConnected && !parent.closest(SKIP)) translateChildren(parent)
  })
  observer.takeRecords() // only what was just written here
})

function translateAttribute(element: Element) {
  if (!element.closest('[translate="no"]')) translateAttributes(element)
}

function watch() {
  observer.observe(document.body, {
    subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTES,
  })
}

/** Changes the language everywhere, and remembers it on this browser. */
export async function chooseLanguage(next: Language) {
  const dictionary = next === 'en' ? {} : (await LOAD[next]()).default
  observer.disconnect()
  remember(next)
  if (next !== 'en') prepare(dictionary)
  known.clear()
  translateAll(document.body) // also puts the English back
  observer.takeRecords()
  if (next !== 'en') watch()
}

/** Before the first page is drawn, so it doesn't appear in English first. */
export async function startLanguage() {
  if (language() === 'en') return
  await chooseLanguage(language()).catch(() => remember('en'))
}
