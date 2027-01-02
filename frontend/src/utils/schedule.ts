import { locale } from '@/i18n/language'
import type { Schedule } from '@/types/api'

/** Monday first, matching the backend. 1 January 2024 was a Monday. */
const weekday = (day: number, style: 'long' | 'short' | 'narrow') =>
  new Intl.DateTimeFormat(locale(), { weekday: style, timeZone: 'UTC' }).format(
    new Date(Date.UTC(2024, 0, 1 + day)),
  )

export const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6].map((day) => ({
  day,
  long: weekday(day, 'long'),
  short: weekday(day, 'short'),
}))

export function ordinal(day: number) {
  const suffix = { one: 'st', two: 'nd', few: 'rd', other: 'th' } as Record<string, string>
  return `${day}${suffix[new Intl.PluralRules('en', { type: 'ordinal' }).select(day)]}`
}

function formatClock(at: string) {
  return new Intl.DateTimeFormat(locale(), { timeStyle: 'short', timeZone: 'UTC' }).format(
    new Date(`2024-01-01T${at}:00Z`),
  )
}

/** For example "Every Monday and Thursday at 9:00 AM". */
export function describeSchedule(schedule: Schedule | null) {
  if (!schedule) return 'Runs when you start it'
  const { weekdays, monthday, at } = schedule
  const days =
    monthday !== null
      ? monthday > 28
        ? 'On the last day of every month'
        : `On the ${ordinal(monthday)} of every month`
      : weekdays.length === 7
        ? 'Every day'
        : weekdays.join() === '0,1,2,3,4'
          ? 'Every weekday'
          : `Every ${new Intl.ListFormat('en', { type: 'conjunction' }).format(weekdays.map((day) => WEEKDAYS[day]?.long ?? ''))}`
  return `${days} at ${formatClock(at)}`
}
