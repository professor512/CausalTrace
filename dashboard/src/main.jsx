import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import ApiProvider from './api/ApiProvider.jsx'
import App from './App.jsx'
import './theme/tokens.css'
import './theme/base.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ApiProvider>
      <App />
    </ApiProvider>
  </StrictMode>,
)
