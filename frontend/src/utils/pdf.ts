import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist/legacy/build/pdf.mjs'
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = workerUrl

const MOST_TEXT = 60_000 // characters, as on the server
const SCANNED_PAGES = 2
const WIDTH = 1200

export type PdfContent = { pages: number; read: number } & ({ text: string } | { image: string })

/** Reads a PDF in the browser, so the file itself is never sent. A scan, which has no text, becomes a picture. */
export async function readPdf(file: File): Promise<PdfContent> {
  const task = getDocument({ data: new Uint8Array(await file.arrayBuffer()) })
  try {
    const pdf = await task.promise.catch((error: unknown) => {
      throw new Error(error instanceof Error && error.name === 'PasswordException'
        ? 'That PDF has a password. Save a copy without one, or type the problem.'
        : "That file can't be opened as a PDF.")
    })
    let text = ''
    let read = 0
    while (read < pdf.numPages && text.length < MOST_TEXT) {
      const { items } = await (await pdf.getPage(++read)).getTextContent()
      text += items.map((item) => ('str' in item ? item.str + (item.hasEOL ? '\n' : ' ') : '')).join('') + '\n\n'
    }
    if (text.replace(/\s/g, '').length >= 20) return { pages: pdf.numPages, read, text: text.slice(0, MOST_TEXT).trim() }

    const shown = Math.min(SCANNED_PAGES, pdf.numPages)
    const drawn: HTMLCanvasElement[] = []
    for (let n = 1; n <= shown; n++) {
      const page = await pdf.getPage(n)
      const viewport = page.getViewport({ scale: WIDTH / page.getViewport({ scale: 1 }).width })
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(viewport.width)
      canvas.height = Math.min(Math.round(viewport.height), 3000)
      await page.render({ canvas, viewport }).promise
      drawn.push(canvas)
    }
    const whole = document.createElement('canvas')
    whole.width = WIDTH
    whole.height = drawn.reduce((sum, canvas) => sum + canvas.height, 0)
    const context = whole.getContext('2d')!
    let top = 0
    for (const canvas of drawn) {
      context.drawImage(canvas, 0, top)
      top += canvas.height
    }
    return { pages: pdf.numPages, read: shown, image: whole.toDataURL('image/jpeg', 0.85) }
  } finally {
    await task.destroy()
  }
}
