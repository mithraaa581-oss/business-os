import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, Trash2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { Panel } from '@/components/shared/Panel'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useSession } from '@/hooks/useSession'
import { api } from '@/services/api'
import type { StoredFile } from '@/types/api'
import { formatTimestamp } from '@/utils/format'

const MB = 1024 * 1024

function formatSize(bytes: number) {
  return bytes < MB ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / MB).toFixed(1)} MB`
}

function FileRow({ file, partBytes }: { file: StoredFile; partBytes: number }) {
  const client = useQueryClient()
  const { timezone } = useSession().organisation
  const [confirming, setConfirming] = useState(false)
  const download = useMutation({
    mutationFn: async () => {
      const parts: Blob[] = []
      for (let n = 0; n * partBytes < file.size; n++) parts.push(await api.filePart(file.id, n))
      const url = URL.createObjectURL(new Blob(parts))
      const link = document.createElement('a')
      link.href = url
      link.download = file.name
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteFile(file.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ['files'] }),
  })
  const error = download.error ?? remove.error
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-5 py-3.5">
      <FileText className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1 basis-52">
        <p className="font-medium break-words">{file.name}</p>
        <p className="text-sm text-muted-foreground">
          {formatSize(file.size)}, added by {file.uploaded_by}, {formatTimestamp(file.created_at, timezone)}
        </p>
        {error && <p role="alert" className="text-sm text-critical">{error.message}</p>}
      </div>
      {confirming ? (
        <>
          <Button variant="outline" size="sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
            {remove.isPending ? 'Deleting…' : 'Delete for good'}
          </Button>
          <Button variant="ghost" size="sm" disabled={remove.isPending} onClick={() => setConfirming(false)}>
            Keep
          </Button>
        </>
      ) : (
        <>
          <Button variant="outline" size="sm" disabled={download.isPending} onClick={() => download.mutate()}>
            <Download aria-hidden />
            {download.isPending ? 'Downloading…' : 'Download'}
            <span className="sr-only"> {file.name}</span>
          </Button>
          <Button variant="ghost" size="sm" aria-label={`Delete ${file.name}`} onClick={() => setConfirming(true)}>
            <Trash2 aria-hidden />
          </Button>
        </>
      )}
    </li>
  )
}

export function Files() {
  const client = useQueryClient()
  const { organisation } = useSession()
  const input = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState(0)
  const files = useQuery({ queryKey: ['files'], queryFn: api.files })
  const limit = files.data?.max_file_bytes ?? 30 * MB
  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > limit) throw new Error(`${file.name} is over ${limit / MB} MB. Choose a smaller file.`)
      if (file.size === 0) throw new Error(`${file.name} is empty.`)
      const { id, parts, part_bytes } = await api.startFile({ name: file.name, size: file.size })
      for (let n = 0; n < parts; n++) {
        await api.sendFilePart(id, n, file.slice(n * part_bytes, (n + 1) * part_bytes))
        setProgress(Math.round(((n + 1) / parts) * 100))
      }
      return api.finishFile(id)
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['files'] }),
  })
  return (
    <div className="max-w-4xl space-y-6">
      <header>
        <h1 className="page-title">Files</h1>
        <p className="mt-1 max-w-prose text-muted-foreground">
          Contracts, bills and other papers, kept with your business. The agents don't read them.
        </p>
      </header>
      {files.isPending ? <Skeleton className="h-64" /> : files.isError && !files.data ? (
        <ErrorPanel title="Your files didn't load" error={files.error} onRetry={() => files.refetch()} />
      ) : (
        <Panel
          title="Your files"
          description={`Up to ${limit / MB} MB each. ${formatSize(files.data.used_bytes)} of ${files.data.limit_bytes / MB} MB used.`}
          action={
            <Button disabled={organisation.is_demo || upload.isPending} onClick={() => input.current?.click()}>
              <Upload aria-hidden />
              {upload.isPending ? `Uploading… ${progress}%` : 'Upload a file'}
            </Button>
          }
        >
          <input
            ref={input}
            type="file"
            aria-label="File to upload"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0]
              event.target.value = '' // so the same file can be chosen again
              if (!file) return
              setProgress(0)
              upload.mutate(file)
            }}
          />
          {upload.error && <p role="alert" className="px-5 pb-4 text-critical">{upload.error.message}</p>}
          {files.data.files.length === 0 ? (
            <p className="border-t px-5 py-8 text-muted-foreground">
              {organisation.is_demo
                ? "The demo shop can't keep files. Create your organisation to add them."
                : 'No files yet.'}
            </p>
          ) : (
            <ul>
              {files.data.files.map((file) => (
                <FileRow key={file.id} file={file} partBytes={files.data.part_bytes} />
              ))}
            </ul>
          )}
        </Panel>
      )}
    </div>
  )
}
