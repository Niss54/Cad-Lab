import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { decideBackend } from './backend'
import './index.css'

const root = createRoot(document.getElementById('root')!)

// GET /status first (4 s at most): every panel then knows whether it talks to the GX10 or plays the replay
root.render(
  <div className="grid h-full place-items-center bg-canvas text-[0.875rem] text-secondary" role="status">
    Connecting to the GX10…
  </div>,
)
decideBackend().then(() =>
  root.render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
)
