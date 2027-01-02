import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './index.css'
import { startLanguage } from './i18n/translate'
import { ApiError } from './services/api'
import { setTextSize, textSize } from './utils/textSize'

setTextSize(textSize())

const client = new QueryClient({
  queryCache: new QueryCache({
    // An expired session on any request returns the user to sign-in.
    onError: (error) => {
      if (error instanceof ApiError && error.status === 401) client.setQueryData(['session'], null)
    },
  }),
  defaultOptions: {
    queries: {
      retry: (failures, error) =>
        failures < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
})

// Opening the site always starts at the welcome page, even when still signed in. Refreshing doesn't.
const [visit] = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[]
if (window.location.pathname === '/' && !window.location.hash && visit?.type === 'navigate') {
  window.history.replaceState(null, '', '/welcome')
}

startLanguage().finally(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  )
})
