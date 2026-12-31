const STORE = 'business-os-text'

export type TextSize = 'standard' | 'large'

export function textSize(): TextSize {
  return localStorage.getItem(STORE) === 'large' ? 'large' : 'standard'
}

/** Applies a text size and remembers it on this browser. */
export function setTextSize(size: TextSize) {
  localStorage.setItem(STORE, size)
  document.documentElement.dataset.text = size
}
