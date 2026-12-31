import { useMutation } from '@tanstack/react-query'
import { ImagePlus, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { api } from '@/services/api'

const LONGEST = 1600

/** A smaller copy. Drawing it again also leaves out hidden details, such as where it was taken. */
async function shrink(file: File) {
  const image = await createImageBitmap(file).catch(() => {
    throw new Error("That file can't be opened as a photo. Try a JPG or PNG.")
  })
  const scale = Math.min(1, LONGEST / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(image.width * scale))
  canvas.height = Math.max(1, Math.round(image.height * scale))
  const context = canvas.getContext('2d')!
  context.fillStyle = 'white'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  image.close()
  return canvas.toDataURL('image/jpeg', 0.95) // high, so small numbers stay readable
}

/** Reads a photo into words, which the person can correct before the agents start. */
export function PhotoInput({ disabled, onRead }: { disabled?: boolean; onRead: (text: string) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const read = useMutation({
    mutationFn: async (file: File) => {
      const url = await shrink(file)
      setPreview(url)
      return api.readPhoto({ kind: 'image/jpeg', data: url.slice(url.indexOf(',') + 1) })
    },
    onSuccess: ({ text }) => onRead(text),
  })
  return (
    <div className="mt-4">
      <input
        ref={input}
        type="file"
        accept="image/*"
        aria-label="Photo of the problem"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0]
          event.target.value = '' // so the same photo can be chosen again
          if (!file) return
          setPreview(null)
          read.mutate(file)
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        {preview && <img src={preview} alt="The photo you added" className="size-14 rounded-md border object-cover" />}
        <Button variant="outline" size="sm" disabled={disabled || read.isPending} onClick={() => input.current?.click()}>
          <ImagePlus aria-hidden />
          {read.isPending ? 'Reading the photo…' : preview ? 'Add another photo' : 'Add a photo'}
        </Button>
        {preview && !read.isPending && (
          <Button variant="ghost" size="sm" onClick={() => { setPreview(null); read.reset() }}>
            <X aria-hidden />
            Hide photo
          </Button>
        )}
        <p role="status" className="min-w-0 flex-1 basis-60 text-sm max-sm:basis-full text-muted-foreground">
          {read.isSuccess
            ? 'BIZIQ wrote what it sees in the box above. Check the names and numbers before you start.'
            : 'A bill, a damaged delivery, an empty shelf. The photo goes to the AI model to be read, and Business OS does not keep it.'}
        </p>
      </div>
      {read.error && <p role="alert" className="mt-2 text-critical">{read.error.message}</p>}
    </div>
  )
}
