import { useEffect, useState } from 'react'

import { getMeta, getSnapshot, type Health, type Meta, type Snapshot } from './api'

const HEALTH: Record<Health, { label: string; icon: string }> = {
  ok: { label: 'Healthy', icon: '✓' },
  warn: { label: 'Degraded', icon: '!' },
  bad: { label: 'Down', icon: '✕' },
  off: { label: 'Stopped', icon: '–' },
}

const usd = (n: number | null) => (n === null ? '—' : `$${Math.round(n).toLocaleString()}`)

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stop = false
    const load = () =>
      Promise.all([getMeta(), getSnapshot()])
        .then(([m, s]) => {
          if (stop) return
          setMeta(m)
          setSnapshot(s)
          setError(null)
        })
        .catch((e: Error) => {
          if (!stop) setError(e.message)
        })
    load()
    const timer = setInterval(load, 60_000)
    return () => {
      stop = true
      clearInterval(timer)
    }
  }, [])

  const count = (h: Health) => snapshot?.resources.filter((r) => r.health === h).length ?? 0

  return (
    <>
      <header>
        <h1>Infraglance</h1>
        {meta?.demo && <span className="badge">Demo data</span>}
        {snapshot && <span className="dim">Updated {new Date(snapshot.collected_at).toLocaleTimeString()}</span>}
        {meta && <span className="dim right">v{meta.version}</span>}
      </header>
      <main>
        {error && <p className="error">{error}</p>}
        {!snapshot && !error && <p className="dim">Loading…</p>}
        {snapshot && (
          <>
            {snapshot.errors.length > 0 && (
              <div className="error">
                <b>Some resources are missing.</b> These collectors failed in the last refresh:
                <ul>
                  {snapshot.errors.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="tiles">
              <div className="tile">
                <b>{snapshot.resources.length}</b>Resources
              </div>
              <div className="tile">
                <b>{count('ok')}</b>Healthy
              </div>
              <div className="tile">
                <b>{count('warn') + count('bad')}</b>Need attention
              </div>
              <div className="tile">
                <b>{snapshot.connections.length}</b>Connections
              </div>
            </div>
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Type</th>
                  <th>Region</th>
                  <th>{snapshot.group_by_tag}</th>
                  <th>Health</th>
                  <th>Status</th>
                  <th className="num">Cost this month</th>
                </tr>
              </thead>
              <tbody>
                {snapshot.resources.map((r) => (
                  <tr key={r.id}>
                    <td className="name">{r.name}</td>
                    <td>{r.type.toUpperCase()}</td>
                    <td>{r.region}</td>
                    <td>{r.group ?? <span className="dim">Not tagged</span>}</td>
                    <td>
                      <span className={`icon ${r.health}`}>{HEALTH[r.health].icon}</span>
                      {HEALTH[r.health].label}
                    </td>
                    <td>{r.status}</td>
                    <td className="num">{usd(r.cost_mtd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </main>
    </>
  )
}
