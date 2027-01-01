import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fingerprint, KeyRound } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { PinForm } from '@/components/shared/PinForm'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useAddFingerprint, useFingerprintAvailable } from '@/hooks/useFingerprint'
import { isPhone, usePinHere } from '@/hooks/usePin'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { SignInDevice } from '@/types/api'
import { formatTimestamp } from '@/utils/format'

interface ListProps {
  title: string
  description: string
  icon: ComponentType<{ className?: string }>
  name: 'passkeys' | 'pins'
  load: () => Promise<SignInDevice[]>
  remove: (id: number) => Promise<void>
  action?: ReactNode
  children?: ReactNode
}

function Devices({ title, description, icon: Icon, name, load, remove, action, children }: ListProps) {
  const client = useQueryClient()
  const { timezone } = useSession().organisation
  const devices = useQuery({ queryKey: [name], queryFn: load })
  const removal = useMutation({
    mutationFn: remove,
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: [name] }), client.invalidateQueries({ queryKey: ['pin-here'] })]),
  })
  if (devices.isPending) return <Skeleton className="h-48" />
  if (!devices.data) return <ErrorPanel title="Your devices didn't load" error={devices.error!} onRetry={() => devices.refetch()} />
  return (
    <Panel title={title} description={description} action={action}>
      {children}
      {removal.error && <p role="alert" className="px-5 pb-4 text-critical">{removal.error.message}</p>}
      {devices.data.length === 0 ? <p className="border-t px-5 py-5 text-muted-foreground">Not set up on any device yet.</p> : (
        <ul>
          {devices.data.map((device) => (
            <li key={device.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-5 py-3.5">
              <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1 basis-52">
                <p className="font-medium">{device.device}</p>
                <p className="text-sm text-muted-foreground">
                  Added {formatTimestamp(device.created_at, timezone)}
                  {device.last_used_at ? `, last used ${formatTimestamp(device.last_used_at, timezone)}` : ', not used yet'}
                </p>
              </div>
              <Button variant="outline" size="sm" disabled={removal.isPending} onClick={() => removal.mutate(device.id)}>
                Remove<span className="sr-only"> {device.device}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

function Fingerprints() {
  const available = useFingerprintAvailable()
  const add = useAddFingerprint()
  return (
    <Devices
      title="Fingerprint" icon={Fingerprint} name="passkeys" load={api.passkeys} remove={api.removePasskey}
      description={available ? 'One touch signs you in. Your fingerprint never leaves the device.' : "This device or browser can't use a fingerprint here. Use a PIN."}
      action={available && (
        <Button disabled={add.isPending} onClick={() => add.mutate()}>
          {add.isPending ? 'Waiting for your finger…' : 'Add this device'}
        </Button>
      )}
    >
      {add.error && <p role="alert" className="px-5 pb-4 text-critical">{add.error.message}</p>}
    </Devices>
  )
}

function Pins() {
  const here = usePinHere()
  return (
    <Devices
      title="PIN" icon={KeyRound} name="pins" load={api.pins} remove={api.removePin}
      description="6 digits that work only on the device where you set them. Five wrong tries remove the PIN."
    >
      <div className="px-5 pb-5"><PinForm label={here.data?.name ? 'Change PIN' : 'Set PIN'} /></div>
    </Devices>
  )
}

export function QuickSignIn() {
  const { organisation } = useSession()
  return (
    <div className="max-w-3xl space-y-6">
      <header>
        <h1 className="page-title">Fingerprint and PIN</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Quicker ways to sign in on your own devices. Your password keeps working.
        </p>
      </header>
      {organisation.is_demo
        ? <p className="rounded-lg border bg-card p-5">The demo shop is temporary. Create your organisation to use these.</p>
        : isPhone() ? <><Fingerprints /><Pins /></> : <><Pins /><Fingerprints /></>}
    </div>
  )
}
