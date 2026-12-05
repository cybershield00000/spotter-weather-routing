import { useEffect, useState } from 'react'
import { fetchHealth } from './services/api'
import './App.css'

type ConnectionState = 'checking' | 'connected' | 'unreachable'

function App() {
  const [connection, setConnection] = useState<ConnectionState>('checking')

  useEffect(() => {
    let cancelled = false
    fetchHealth()
      .then((health) => {
        if (!cancelled) {
          setConnection(health.status === 'ok' ? 'connected' : 'unreachable')
        }
      })
      .catch(() => {
        if (!cancelled) setConnection('unreachable')
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <main>
      <h1>RouteShield</h1>
      <p>Weather-aware truck routing — Spotter assessment.</p>
      <p>
        Backend status:{' '}
        {connection === 'checking' && 'checking…'}
        {connection === 'connected' && 'connected'}
        {connection === 'unreachable' && 'unreachable'}
      </p>
    </main>
  )
}

export default App
