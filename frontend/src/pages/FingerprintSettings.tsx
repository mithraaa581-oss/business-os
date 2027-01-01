import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fingerprint } from 'lucide-react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useAddFingerprint, useFingerprintAvailable } from '@/hooks/useFingerprint'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import { formatTimestamp } from '@/utils/format'

function Devices() {
  const client = useQueryClient()
  const { timezone } = useSession().organisation
  const available = useFingerprintAvailable()
  const keys = useQuery({ queryKey: ['passkeys'], queryFn: api.passkeys })
  const add = useAddFingerprint()
  const remove = useMutation({
    mutationFn: api.removePasskey,
    onSuccess: () => client.invalidateQueries({ queryKey: ['passkeys'] }),
  })
  const error = add.error ?? remove.error
  if (keys.isPending) return <Skeleton className="h-48" />
  if (!keys.data) return <ErrorPanel title="Your devices didn't load" error={keys.error!} onRetry={() => keys.refetch()} />
  return (
    <Panel
      title="Your devices"
      description={available ? 'Anyone who can unlock one of these devices can sign in as you.' : "This device or browser can't be used for fingerprint sign-in."}
      action={available && (
        <Button disabled={add.isPending} onClick={() => add.mutate()}>
          {add.isPending ? 'Waiting for your finger…' : 'Add this device'}
        </Button>
      )}
    >
      {error && <p role="alert" className="px-5 pb-4 text-critical">{error.message}</p>}
      {keys.data.length === 0 ? <p className="border-t px-5 py-8 text-muted-foreground">No devices yet.</p> : (
        <ul>
          {keys.data.map((key) => (
            <li key={key.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-5 py-3.5">
              <Fingerprint className="size-5 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1 basis-52">
                <p className="font-medium">{key.device}</p>
                <p className="text-sm text-muted-foreground">
                  Added {formatTimestamp(key.created_at, timezone)}
                  {key.last_used_at ? `, last used ${formatTimestamp(key.last_used_at, timezone)}` : ', not used yet'}
                </p>
              </div>
              <Button variant="outline" size="sm" disabled={remove.isPending} onClick={() => remove.mutate(key.id)}>
                Remove<span className="sr-only"> {key.device}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

export function FingerprintSettings() {
  const { organisation } = useSession()
  return (
    <div className="max-w-3xl space-y-6">
      <header>
        <h1 className="page-title">Fingerprint sign-in</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Sign in with your fingerprint, face or device PIN. Business OS never receives your fingerprint,
          and your password keeps working.
        </p>
      </header>
      {organisation.is_demo
        ? <p className="rounded-lg border bg-card p-5">The demo shop is temporary. Create your organisation to use a fingerprint.</p>
        : <Devices />}
    </div>
  )
}
