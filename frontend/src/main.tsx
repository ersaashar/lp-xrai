import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'
import { ErrorBoundary } from './components/ErrorBoundary'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
)

// Electron bridge is unavailable in normal browser dev mode.
if (window.ipcRenderer) {
  window.ipcRenderer.on('main-process-message', (_event: unknown, message: unknown) => {
    console.log(message)
  })
}
