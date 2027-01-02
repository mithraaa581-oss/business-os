// Lists the English text in the pages, for backend/scripts/translate_site.py. Prints JSON.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { parseSync } from 'vite'

const found = new Set()
const SKIP_ATTRIBUTES = /^(className|class|d|viewBox|id|key|to|href|src|type|name|mode|stroke|fill|style|variant|size|side|align|htmlFor|role|rel|target|accept|autoComplete|inputMode|translate|lang|transform|mask|agent)$|^data-|^on/
const SHOWN_ATTRIBUTES = /^(label|hint|title|placeholder|aria-label|alt|description|error)$/

const tidy = (text) => text.replace(/\s*\n\s*/g, ' ').replace(/\s+/g, ' ')
const looksShown = (text) =>
  /[A-Za-z]{2}/.test(text) && (/^[“"'(]?[A-Z]/.test(text) || /^\S+( \S+)+/.test(text)) &&
  /[A-Za-z]{2}/.test(text.replace(/\{\w\}/g, '')) && !/^(rgb|calc|nav |main |M\{)|\[href|\[data/.test(text) &&
  !/^(https?:|\/|@|\.|#|M\d)/.test(text) &&
  !/(^| )[a-z-]*(px|py|mt|mb|gap|text|bg|flex|grid|border|rounded|size|max|min|w|h|sm|lg|md|xl|hover|stroke|inset|top|left)-[\w[(]/.test(text) &&
  !/^[A-Z][a-z]+([A-Z][a-z]+)+$/.test(text)

function add(text) {
  const value = tidy(text).trim()
  if (looksShown(value)) found.add(value)
}

const SLOTS = 'abcdefghij'
const plain = (node) => node.type === 'Literal' && typeof node.value === 'string'
const hasJsx = (node) => node && typeof node === 'object' &&
  (/^JSX(Element|Fragment)$/.test(node.type) || Object.values(node).some((value) => Array.isArray(value) ? value.some(hasJsx) : hasJsx(value)))

/** What an expression can show: its fixed texts, or null for a value, which becomes a slot. */
function texts(node) {
  if (plain(node)) return [node.value]
  if (node.type === 'TemplateLiteral') return sentences(node)
  if (node.type === 'ConditionalExpression') return [...texts(node.consequent), ...texts(node.alternate)]
  if (node.type === 'LogicalExpression' && node.operator === '&&') return ['', ...texts(node.right)]
  return [null]
}

/** Every version of a sentence made of these parts, with {a}, {b} for its values. */
function versions(parts) {
  let found = ['']
  for (const options of parts) found = found.flatMap((start) => options.map((option) => start + (option ?? '\0'))).slice(0, 24)
  return found.map((text) => { let slot = 0; return text.replace(/\0/g, () => `{${SLOTS[slot++] ?? 'j'}}`) })
}

const raw = (text) => text.replace(/\{[a-j]\}/g, '\0')
const sentences = (node) => versions(node.quasis.flatMap((part, i) =>
  i < node.expressions.length ? [[part.value.cooked], texts(node.expressions[i]).map((text) => text === null ? null : raw(text))] : [[part.value.cooked]]))

function children(node) {
  let run = []
  const end = () => {
    if (run.some((options) => options.some((text) => /[A-Za-z]/.test(text ?? '')))) versions(run).forEach(add)
    run = []
  }
  for (const child of node.children) {
    if (child.type === 'JSXText') run.push([child.value.replace(/^\s*\n\s*|\s*\n\s*$/g, '').replace(/\s*\n\s*/g, ' ')])
    else if (child.type === 'JSXExpressionContainer' && child.expression.type === 'JSXEmptyExpression') continue
    else if (child.type === 'JSXExpressionContainer' && !hasJsx(child.expression)) run.push(texts(child.expression).map((text) => text === null ? null : raw(text)))
    else end()
  }
  end()
}

function walk(node, attribute) {
  if (!node || typeof node !== 'object') return
  if (Array.isArray(node)) return node.forEach((item) => walk(item, attribute))
  if (/^(Import|ExportAll)|^TS(Type|Interface|Literal|Union)/.test(node.type ?? '')) return
  if (node.type === 'JSXAttribute') {
    const name = node.name.name ?? ''
    if (typeof name !== 'string' || (SKIP_ATTRIBUTES.test(name) && !SHOWN_ATTRIBUTES.test(name))) return
    return walk(node.value, name)
  }
  if (node.type === 'JSXElement' || node.type === 'JSXFragment') children(node)
  if (node.type === 'CallExpression' && node.callee.name === 'plural' && plain(node.arguments[1])) {
    const one = node.arguments[1].value
    found.add(`{1} ${one}`).add(`{1} ${node.arguments[2]?.value ?? `${one}s`}`)
  }
  if (node.type === 'Property' && node.key.value && plain(node.key) && /^[a-z]/.test(node.key.value)) return walk(node.value, attribute)
  if (plain(node)) add(node.value)
  if (node.type === 'TemplateLiteral') sentences(node).forEach(add)
  for (const [key, value] of Object.entries(node)) if (key !== 'type' && typeof value === 'object') walk(value, attribute)
}

for (const entry of readdirSync('src', { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !/\.tsx?$/.test(entry.name) || /i18n/.test(entry.parentPath)) continue
  const file = join(entry.parentPath, entry.name)
  walk(parseSync(file, readFileSync(file, 'utf8')).program)
}
// Made on the page from a list, or by the browser.
console.log(JSON.stringify([...found].sort(), null, 1))
