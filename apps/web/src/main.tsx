import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@xyflow/react/dist/style.css'
import './styles.css'
import App from './App.tsx'

const themeKey = 'operad.theme'
let stored: string | null = null
try {
  stored = localStorage.getItem(themeKey)
} catch {
  // Private browsing can block storage; the OS preference still applies.
}

const system = window.matchMedia('(prefers-color-scheme: dark)')
const applyTheme = (dark: boolean) => document.documentElement.classList.toggle('dark', dark)

if (stored === 'light' || stored === 'dark') {
  applyTheme(stored === 'dark')
} else {
  applyTheme(system.matches)
  system.addEventListener('change', (event) => {
    let current: string | null = null
    try {
      current = localStorage.getItem(themeKey)
    } catch {
      current = null
    }
    if (current !== 'light' && current !== 'dark') applyTheme(event.matches)
  })
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
