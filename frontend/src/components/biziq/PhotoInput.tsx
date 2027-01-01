import { useMutation } from '@tanstack/react-query'
import { FileText, ImagePlus, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { api } from '@/services/api'

const LONGEST = 1600
const MOST_MB = 30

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

/** What a PDF says. Its reader is large, so it is only fetched when someone adds one. */
async function pdfToWords(file: File) {
  if (file.size > MOST_MB * 1024 * 1024) throw new Error(`That PDF is over ${MOST_MB} MB. Choose a smaller one.`)
  const { readPdf } = await import('@/utils/pdf')
  const found = await readPdf(file)
  const { text } = 'text' in found ? await api.readDocument(found.text)
    : await api.readPhoto({ kind: 'image/jpeg', data: found.image.slice(found.image.indexOf(',') + 1) })
  return { text, name: file.name, pages: found.pages, read: found.read }
}

/** Reads a photo or a PDF into words, which the person can correct before the agents start. */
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
  const pdfInput = useRef<HTMLInputElement>(null)
  const pdf = useMutation({ mutationFn: pdfToWords, onSuccess: ({ text }) => onRead(text) })
  const busy = read.isPending || pdf.isPending
  const error = read.error ?? pdf.error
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
          pdf.reset()
          read.mutate(file)
        }}
      />
      <input
        ref={pdfInput}
        type="file"
        accept="application/pdf,.pdf"
        aria-label="PDF about the problem"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (!file) return
          setPreview(null)
          read.reset()
          pdf.mutate(file)
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        {preview && <img src={preview} alt="The photo you added" className="size-14 rounded-md border object-cover" />}
        <Button variant="outline" size="sm" disabled={disabled || busy} onClick={() => input.current?.click()}>
          <ImagePlus aria-hidden />
          {read.isPending ? 'Reading the photo…' : preview ? 'Add another photo' : 'Add a photo'}
        </Button>
        <Button variant="outline" size="sm" disabled={disabled || busy} onClick={() => pdfInput.current?.click()}>
          <FileText aria-hidden />
          {pdf.isPending ? 'Reading the PDF…' : 'Add a PDF'}
        </Button>
        {preview && !read.isPending && (
          <Button variant="ghost" size="sm" onClick={() => { setPreview(null); read.reset() }}>
            <X aria-hidden />
            Hide photo
          </Button>
        )}
        <p role="status" className="min-w-0 flex-1 basis-60 text-sm max-sm:basis-full text-muted-foreground">
          {pdf.isSuccess
            ? `BIZIQ read ${pdf.data.name}${pdf.data.read < pdf.data.pages ? `, the first ${pdf.data.read} of ${pdf.data.pages} pages` : ''}. Check the names and numbers above before you start.`
            : read.isSuccess
            ? 'BIZIQ wrote what it sees in the box above. Check the names and numbers before you start.'
            : `A bill, a contract, a damaged delivery. PDFs can be up to ${MOST_MB} MB. What they show goes to the AI model to be read, and Business OS does not keep it.`}
        </p>
      </div>
      {error && <p role="alert" className="mt-2 text-critical">{error.message}</p>}
    </div>
  )
}
