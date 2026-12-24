import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.tsx'
import { ColorModeProvider } from './colorMode.tsx'
import { SessionProvider } from './session.tsx'

// Browsers only allow this on https:// and on this computer itself.
if (import.meta.env.PROD) navigator.serviceWorker?.register('/sw.js').catch(console.error)

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ColorModeProvider>
        <SessionProvider>
          <App />
        </SessionProvider>
      </ColorModeProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
