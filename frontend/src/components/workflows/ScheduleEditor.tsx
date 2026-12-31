import { SelectField, TextField } from '@/components/ui/field'
import type { Schedule } from '@/types/api'
import { cn } from '@/utils/cn'
import { describeSchedule, ordinal, WEEKDAYS } from '@/utils/schedule'

const DEFAULT_TIME = '08:00'
const CHOICES = [
  { key: 'manual', label: 'Only when I start it' },
  { key: 'days', label: 'On certain days of the week' },
  { key: 'month', label: 'Once a month' },
] as const

export function ScheduleEditor({ value, timezone, onChange }: {
  value: Schedule | null
  timezone: string
  onChange: (value: Schedule | null) => void
}) {
  const kind = !value ? 'manual' : value.monthday !== null ? 'month' : 'days'
  const at = value?.at ?? DEFAULT_TIME
  const choose = (next: (typeof CHOICES)[number]['key']) =>
    onChange(
      next === 'manual'
        ? null
        : next === 'days'
          ? { weekdays: [0, 1, 2, 3, 4], monthday: null, at }
          : { weekdays: [], monthday: 1, at },
    )
  const toggle = (day: number) =>
    value &&
    onChange({
      ...value,
      weekdays: value.weekdays.includes(day)
        ? value.weekdays.filter((other) => other !== day)
        : [...value.weekdays, day].sort(),
    })
  const missing = kind === 'days' && value?.weekdays.length === 0

  return (
    <div className="space-y-5">
      <fieldset>
        <legend className="sr-only">When it runs</legend>
        <div className="space-y-1">
          {CHOICES.map((choice) => (
            <label
              key={choice.key}
              className={cn(
                'flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 font-medium',
                kind === choice.key ? 'bg-primary-soft text-primary-strong' : 'hover:bg-background',
              )}
            >
              <input
                type="radio"
                name="schedule"
                checked={kind === choice.key}
                onChange={() => choose(choice.key)}
                className="size-4 accent-primary"
              />
              {choice.label}
            </label>
          ))}
        </div>
      </fieldset>
      {value && kind === 'days' && (
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">Days</legend>
          <div className="grid grid-cols-7 gap-1.5">
            {WEEKDAYS.map(({ day, long, short }) => {
              const on = value.weekdays.includes(day)
              return (
                <button
                  key={day}
                  type="button"
                  aria-pressed={on}
                  aria-label={long}
                  onClick={() => toggle(day)}
                  className={cn(
                    'h-10 rounded-md border text-sm font-medium transition-colors',
                    on ? 'border-primary bg-primary text-white' : 'border-input hover:bg-muted',
                  )}
                >
                  {short}
                </button>
              )
            })}
          </div>
        </fieldset>
      )}
      {value && kind === 'month' && (
        <SelectField
          label="Day of the month"
          value={value.monthday! > 28 ? 31 : value.monthday!}
          onChange={(event) => onChange({ ...value, monthday: Number(event.target.value) })}
        >
          {Array.from({ length: 28 }, (_, i) => (
            <option key={i} value={i + 1}>
              {ordinal(i + 1)}
            </option>
          ))}
          <option value={31}>Last day</option>
        </SelectField>
      )}
      {value && (
        <>
          <TextField
            label="Time"
            type="time"
            required
            value={value.at}
            hint={`${timezone.replaceAll('_', ' ')} time`}
            onChange={(event) => onChange({ ...value, at: event.target.value })}
          />
          <p aria-live="polite" className={cn('font-medium', missing && 'text-critical')}>
            {missing ? 'Choose at least one day.' : value.at && describeSchedule(value)}
          </p>
        </>
      )}
    </div>
  )
}
