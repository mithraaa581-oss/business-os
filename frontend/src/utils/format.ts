import { locale } from '@/i18n/language'
import type { Value, ValueFormat } from '@/types/api'

export function formatMoney(value: number | string, currency: string, whole = false) {
  return new Intl.NumberFormat(locale(), {
    style: 'currency',
    currency,
    ...(whole && { maximumFractionDigits: 0 }),
  }).format(Number(value))
}

export function formatMoneyShort(value: number, currency: string) {
  return new Intl.NumberFormat(locale(), {
    style: 'currency',
    currency,
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value)
}

export function formatNumber(value: number | string) {
  return new Intl.NumberFormat(locale()).format(Number(value))
}

/** Formats a calendar date (YYYY-MM-DD) without shifting it between time zones. */
export function formatDate(
  value: string,
  options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' },
) {
  return new Intl.DateTimeFormat(locale(), { ...options, timeZone: 'UTC' }).format(
    new Date(`${value}T00:00:00Z`),
  )
}

export function formatTimestamp(value: string, timeZone: string) {
  return new Intl.DateTimeFormat(locale(), {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  }).format(new Date(value))
}

export function plural(count: number, one: string, many = `${one}s`) {
  return `${formatNumber(count)} ${count === 1 ? one : many}`
}

/** Formats a value an agent returned. Missing values show as a dash. */
export function formatValue(value: Value | undefined, format: ValueFormat, currency: string) {
  if (value === null || value === undefined || value === '') return '–'
  if (format === 'money') return formatMoney(value, currency)
  if (format === 'number') return formatNumber(value)
  if (format === 'percent') return `${formatNumber(value)}%`
  if (format === 'date') return formatDate(String(value))
  return String(value)
}

/** A nearby moment in plain words: "Today, 8:00 AM", "Tomorrow, 8:00 AM" or "Mon, Jan 4, 8:00 AM". */
export function formatWhen(value: string, timeZone: string) {
  const day = (date: Date) => new Intl.DateTimeFormat('en-CA', { timeZone }).format(date)
  const when = new Date(value)
  const time = new Intl.DateTimeFormat(locale(), { timeStyle: 'short', timeZone }).format(when)
  const away = Math.round((Date.parse(day(when)) - Date.parse(day(new Date()))) / 86_400_000)
  const name =
    { [-1]: 'Yesterday', 0: 'Today', 1: 'Tomorrow' }[away] ??
    new Intl.DateTimeFormat(locale(), { weekday: 'short', day: 'numeric', month: 'short', timeZone }).format(when)
  return `${name}, ${time}`
}
