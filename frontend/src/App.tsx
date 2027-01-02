import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { useLanguage } from '@/i18n/language'
import { useSignedOutView } from '@/hooks/useSignedOutView'
import { hasAccountHere, useSessionQuery } from '@/hooks/useSession'
import { AgentDetails } from '@/pages/AgentDetails'
import { AgentNetwork } from '@/pages/AgentNetwork'
import { Analytics } from '@/pages/Analytics'
import { Approvals } from '@/pages/Approvals'
import { AuditHistory } from '@/pages/AuditHistory'
import { Collaboration } from '@/pages/Collaboration'
import { QuickSignIn } from '@/pages/QuickSignIn'
import { Report } from '@/pages/Report'
import { Simulator } from '@/pages/Simulator'
import { Assistant } from '@/pages/Assistant'
import { Autopilot } from '@/pages/Autopilot'
import { Files } from '@/pages/Files'
import { Guide } from '@/pages/Guide'
import { HowItWorks } from '@/pages/HowItWorks'
import { Overview } from '@/pages/Overview'
import { SignIn } from '@/pages/SignIn'
import { Terms } from '@/pages/Terms'
import { Welcome } from '@/pages/Welcome'
import { WorkflowDetails } from '@/pages/WorkflowDetails'
import { WorkflowEditor } from '@/pages/WorkflowEditor'
import { Workflows } from '@/pages/Workflows'

function NotFound() {
  return (
    <div>
      <h1 className="page-title">This page doesn't exist</h1>
      <Link to="/" className="mt-3 inline-block font-semibold text-primary-strong hover:underline">
        Go to the overview
      </Link>
    </div>
  )
}

/** The welcome page for someone already signed in. */
function SignedInWelcome() {
  const { hash } = useLocation()
  if (hash === '#how-it-works') return <HowItWorks />
  if (hash === '#terms') return <Terms />
  // Someone who has just signed in from the welcome page goes to work, not back to it.
  if (hash === '#sign-in' || hash === '#register') return <Navigate to="/" replace />
  return <Welcome signedIn />
}

export function App() {
  useLanguage() // dates and numbers are written again when it changes
  const session = useSessionQuery()
  const view = useSignedOutView()
  if (session.isPending) {
    return (
      <p role="status" className="grid min-h-dvh place-items-center text-muted-foreground">
        Loading…
      </p>
    )
  }
  if (session.data === undefined) {
    return (
      <div className="mx-auto max-w-xl px-6 py-24">
        <ErrorPanel
          title="Business OS can't start"
          error={session.error}
          onRetry={() => session.refetch()}
        />
      </div>
    )
  }
  if (!session.data) {
    // Someone with an account wants to sign in, not to be asked to create an organisation again.
    if (view === 'welcome' && !(hasAccountHere() && window.location.hash !== '#welcome')) return <Welcome />
    if (view === 'how') return <HowItWorks />
    if (view === 'terms') return <Terms />
    return <SignIn registering={view === 'register'} />
  }
  return (
    <BrowserRouter>
      <Routes>
        <Route path="welcome" element={<SignedInWelcome />} />
        <Route element={<AppShell />}>
          <Route index element={<Overview />} />
          <Route path="assistant" element={<Assistant />} />
          <Route path="agents" element={<AgentNetwork />} />
          <Route path="agents/:key" element={<AgentDetails />} />
          <Route path="workflows" element={<Workflows />} />
          <Route path="workflows/new" element={<WorkflowEditor />} />
          <Route path="workflows/:id" element={<WorkflowDetails />} />
          <Route path="workflows/:id/edit" element={<WorkflowEditor />} />
          <Route path="approvals" element={<Approvals />} />
          <Route path="autopilot" element={<Autopilot />} />
          <Route path="files" element={<Files />} />
          <Route path="quick-sign-in" element={<QuickSignIn />} />
          <Route path="guide" element={<Guide />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="collaboration" element={<Collaboration />} />
          <Route path="simulator" element={<Simulator />} />
          <Route path="report" element={<Report />} />
          <Route path="audit" element={<AuditHistory />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
