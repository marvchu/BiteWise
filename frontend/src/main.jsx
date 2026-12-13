import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import Portal from './components/Portal.jsx'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {['/ops','/contribute','/restaurant'].includes(window.location.pathname) ? <Portal page={window.location.pathname} /> : <App />}
  </StrictMode>,
)
