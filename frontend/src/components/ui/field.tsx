import { useId, type ComponentProps, type ReactNode } from 'react'
import { cn } from '@/utils/cn'

const control =
  'h-11 w-full rounded-md border border-input bg-card px-3 text-[1rem] sm:text-base aria-invalid:border-critical'

interface FieldProps {
  label: string
  error?: string
  hint?: string
}

function Field({
  label,
  error,
  hint,
  children,
}: FieldProps & {
  children: (props: {
    id: string
    className: string
    'aria-invalid'?: boolean
    'aria-describedby'?: string
  }) => ReactNode
}) {
  const id = useId()
  const note = error ?? hint
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-medium">
        {label}
      </label>
      {children({
        id,
        className: control,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': note ? `${id}-note` : undefined,
      })}
      {note && (
        <p
          id={`${id}-note`}
          className={`mt-1.5 text-sm ${error ? 'text-critical' : 'text-muted-foreground'}`}
        >
          {note}
        </p>
      )}
    </div>
  )
}

export function TextField({ label, error, hint, ...props }: FieldProps & ComponentProps<'input'>) {
  return (
    <Field label={label} error={error} hint={hint}>
      {(attributes) => <input {...attributes} {...props} />}
    </Field>
  )
}

export function SelectField({ label, error, hint, ...props }: FieldProps & ComponentProps<'select'>) {
  return (
    <Field label={label} error={error} hint={hint}>
      {(attributes) => <select {...attributes} {...props} />}
    </Field>
  )
}

export function TextAreaField({ label, error, hint, ...props }: FieldProps & ComponentProps<'textarea'>) {
  return (
    <Field label={label} error={error} hint={hint}>
      {({ className, ...attributes }) => (
        <textarea
          rows={6}
          {...attributes}
          {...props}
          className={cn(className, 'block h-auto resize-y py-2.5', props.className)}
        />
      )}
    </Field>
  )
}
