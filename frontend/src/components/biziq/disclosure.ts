import type { AiStatus } from '@/types/api'

/** Where a question goes. Shown wherever someone types something for the AI model. */
export const DISCLOSURE: Record<AiStatus['provider'], string> = {
  Claude: 'What you type and the records the agents read for it are sent to Anthropic, which makes Claude.',
  Gemini:
    "What you type and the records the agents read for it are sent to Google, which makes Gemini. On Google's free tier, Google may use and review them, so leave out personal or confidential details.",
}
