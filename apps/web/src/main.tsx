import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'sonner'
import '@xyflow/react/dist/style.css'
import './styles/react-flow.css'
import './styles.css'
import App from './app/App.tsx'
import { Toaster } from './components/ui/sonner'
import { errorMessage } from './lib/errors'

const queryCache = new QueryCache({
  onError: (error, query) => {
    // A failed refetch with cached data on screen is not worth interrupting for.
    if (query.state.data !== undefined || query.meta?.silent) return
    const message = typeof query.meta?.errorMessage === 'string'
      ? query.meta.errorMessage
      : errorMessage(error, 'Could not load data')
    toast.error(message, { id: `query-${JSON.stringify(query.queryKey)}` })
  },
})

const queryClient = new QueryClient({
  queryCache,
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
})

// Sits close to the right edge and clears the workspace status bar below.
const toastOffset = { bottom: 40, right: 12 }

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
      <Toaster position="bottom-right" closeButton offset={toastOffset} mobileOffset={toastOffset} />
    </QueryClientProvider>
  </StrictMode>,
)
