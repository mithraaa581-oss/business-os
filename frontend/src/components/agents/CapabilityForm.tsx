import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { SelectField, TextAreaField, TextField } from '@/components/ui/field'
import { ApiError, api } from '@/services/api'
import type { Capability, InputField, TaskDetail } from '@/types/api'

type Values = Record<string, string>

function CsvField({
  field,
  kind,
  value,
  error,
  onChange,
}: {
  field: InputField
  kind: string
  value: string
  error?: string
  onChange: (value: string) => void
}) {
  const [fileError, setFileError] = useState<string>()
  const columns = field.columns?.[kind]
  const template =
    columns && `data:text/csv;charset=utf-8,${encodeURIComponent([...columns.required, ...columns.optional].join(',') + '\n')}`
  return (
    <div className="space-y-4">
      {columns && (
        <p className="max-w-prose text-muted-foreground">
          Columns needed: {columns.required.join(', ')}.
          {columns.optional.length > 0 && ` Optional: ${columns.optional.join(', ')}.`}{' '}
          <a
            href={template}
            download={`${kind}-template.csv`}
            className="font-medium text-primary-strong hover:underline"
          >
            Download a template
          </a>
        </p>
      )}
      <input
        type="file"
        accept=".csv,text/csv"
        aria-label="Choose a CSV file"
        className="block w-full text-sm file:mr-3 file:h-9 file:cursor-pointer file:rounded-md file:border file:border-solid file:border-border file:bg-card file:px-3 file:font-medium hover:file:bg-muted"
        onChange={(event) => {
          const file = event.target.files?.[0]
          if (!file) return
          setFileError(undefined)
          file.text().then(onChange, () => setFileError("That file couldn't be read. Try again."))
        }}
      />
      <TextAreaField
        label="Or paste the rows"
        name={field.name}
        value={value}
        required={field.required}
        error={fileError ?? error}
        hint={field.hint ?? undefined}
        onChange={(event) => onChange(event.target.value)}
        className="font-mono text-sm"
      />
    </div>
  )
}

export function CapabilityForm({
  agent,
  capability,
  onDone,
}: {
  agent: string
  capability: Capability
  onDone: (task: TaskDetail) => void
}) {
  const client = useQueryClient()
  const [values, setValues] = useState<Values>(() =>
    Object.fromEntries(capability.fields.map((field) => [field.name, String(field.default ?? '')])),
  )
  const run = useMutation({
    mutationFn: () => api.runTask(agent, { capability: capability.key, inputs: values }),
    onSuccess: (task) => {
      client.setQueryData(['task', task.id], task)
      // A task can add records, so anything on screen may have changed.
      for (const key of ['agents', 'agent', 'tasks', 'activity', 'dashboard', 'analytics', 'guide']) {
        client.invalidateQueries({ queryKey: [key] })
      }
      onDone(task)
    },
  })
  const errors = run.error instanceof ApiError ? run.error.fields : {}
  const submit = (event: FormEvent) => {
    event.preventDefault()
    run.mutate()
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      {run.error && (
        <p role="alert" className="rounded-md border border-critical/40 bg-critical/5 px-3 py-2.5">
          {run.error.message}
        </p>
      )}
      {capability.fields.map((field) => {
        const set = (value: string) => setValues((current) => ({ ...current, [field.name]: value }))
        const common = {
          label: field.label,
          name: field.name,
          required: field.required,
          error: errors[field.name],
          hint: field.hint ?? undefined,
          value: values[field.name] ?? '',
          onChange: (event: { target: { value: string } }) => set(event.target.value),
        }
        if (field.widget === 'csv') {
          return (
            <CsvField
              key={field.name}
              field={field}
              kind={values.kind ?? ''}
              value={values[field.name] ?? ''}
              error={errors[field.name]}
              onChange={set}
            />
          )
        }
        if (field.widget === 'textarea') return <TextAreaField key={field.name} {...common} />
        if (field.widget === 'select') {
          return (
            <div key={field.name} className="max-w-sm">
              <SelectField
                {...common}
                hint={field.options.length ? common.hint : 'There is nothing to choose from yet.'}
              >
                <option value="" disabled={field.required}>
                  {field.required ? 'Choose one' : 'None'}
                </option>
                {field.options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </SelectField>
            </div>
          )
        }
        return (
          <div key={field.name} className={field.widget === 'number' ? 'max-w-60' : 'max-w-sm'}>
            <TextField
              {...common}
              type={field.widget}
              {...(field.widget === 'number' && { step: 'any', min: 0 })}
            />
          </div>
        )
      })}
      <Button type="submit" data-guide="run" disabled={run.isPending}>
        {run.isPending ? 'Working…' : capability.title}
      </Button>
    </form>
  )
}
