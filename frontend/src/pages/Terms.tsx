import { useEffect } from 'react'
import { Logo } from '@/components/shared/Logo'

const PARTS: [title: string, lines: string[]][] = [
  ['What Business OS is', [
    'Business OS is a competition project. Agents read your business records, point out problems and prepare work for you to approve.',
    'It is offered as it is, free of charge, without a promise that it will always be available.',
  ]],
  ['You make the decisions', [
    'Agents can prepare orders, reminders and replies. Nothing goes to a customer or supplier until a person approves it and chooses to send it.',
    'Agents and the AI model can be wrong. Check names, dates and amounts before you act. Business OS does not give legal, tax or financial advice.',
  ]],
  ['Your account', [
    'Use your own email address, keep your password private, and add only records you are allowed to use.',
    'If you set up fingerprint sign-in, your device checks your finger, face or PIN. Business OS never receives it. It keeps only a public key, the name of your device, and when it was used. A PIN is kept scrambled, with a cookie that makes it work only in that browser.',
    "Don't use Business OS to mislead people, send spam, or try to see another organisation's records.",
  ]],
  ['Your records', [
    'Your records belong to you. People in other organisations cannot see them in Business OS. Whoever runs this copy looks after the database they are kept in.',
    'Important actions are kept in an audit history that cannot be edited.',
    'Files you upload are kept in the same database until you delete them. The agents and the AI model do not read them.',
    'Demo shops contain made-up records and are temporary.',
  ]],
  ['The AI model', [
    'When you ask a question or describe a problem, your words and the records needed to answer are sent to the AI provider, which is Google (Gemini) or Anthropic (Claude). The page shows which one before you send.',
    'On a free plan, the provider may review and use what it receives, so leave out personal or confidential details.',
    'A photo you add, or the words in a PDF you add to a problem, are sent to the AI provider to be read. Business OS does not keep them.',
  ]],
  ['Problems you email', [
    'If you email a problem, Business OS reads that message, saves its text as your problem and replies to the address it came from. Emails pass through Google Gmail.',
  ]],
  ['Questions, or removing your records', [
    'Ask the person who gave you access to this copy of Business OS.',
  ]],
]

/** Plain-language terms and privacy, for anyone, signed in or not. */
export function Terms() {
  useEffect(() => {
    window.scrollTo(0, 0) // in braces, as newer browsers return something React would try to call
  }, [])
  return (
    <div className="min-h-dvh bg-background">
      <header className="border-b">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-6 py-5">
          <a href="#welcome" aria-label="Business OS, back to the welcome page">
            <Logo />
          </a>
          <a href="#welcome" className="rounded-md px-3 py-2 font-medium hover:bg-muted">Back</a>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-6 py-12 sm:py-16">
        <h1 className="page-title">Terms and privacy</h1>
        <p className="mt-3 text-muted-foreground">In plain words. Last updated 2 January 2027.</p>
        {PARTS.map(([title, lines]) => (
          <section key={title} className="mt-10">
            <h2 className="font-display text-[1.75rem] leading-tight font-semibold">{title}</h2>
            {lines.map((line) => <p key={line} className="mt-3 max-w-prose leading-relaxed">{line}</p>)}
          </section>
        ))}
      </main>
    </div>
  )
}
