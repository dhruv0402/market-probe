import React from 'react'
import ReactDOM from 'react-dom/client'
import './index.css'
import MarketProbeApp from './MarketProbeApp.jsx'
import ErrorBoundary from './ErrorBoundary.jsx'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <MarketProbeApp />
    </ErrorBoundary>
  </React.StrictMode>,
)
