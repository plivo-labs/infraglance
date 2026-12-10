import { useCallback, useEffect, useRef, useState } from 'react'

import { getMeta, getSnapshot, type Meta, type Snapshot } from './api'
import { HealthIcon, TypeTag } from './components'
import { Drawer } from './Drawer'
import { Inventory } from './Inventory'
import { ago, type Filters, NO_FILTERS, NOT_LINKED, search } from './lib'
import { InfraMap } from './Map'
import { Overview } from './Overview'

type Page = 'overview' | 'map' | 'inventory'

const ICON = {
  logo: 'M8.300 11l7.400-4M8.300 13l7.400 4M6 9.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM18 3.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM18 15.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5z',
  overview: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z',
  inventory: 'M4 6h16M4 12h16M4 18h16',
  map: 'M7.300 11l9.400-5M7.300 13l9.400 5M5 9.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM19 2.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM19 16.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5z',
  cost: 'M12 3v18M16.500 7.500C15.900 6 14.200 5 12 5 9.500 5 7.500 6.300 7.500 8.500c0 4.500 9.500 2 9.500 7 0 2.200-2.200 3.500-5 3.500-2.500 0-4.300-1-5-2.800',
  access: 'M5 11h14v10H5zM8 11V8a4 4 0 018 0v3',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-3.500-3.500',
}

const NAV: { page: Page; label: string; icon: string }[] = [
  { page: 'overview', label: 'Overview', icon: ICON.overview },
  { page: 'map', label: 'Map', icon: ICON.map },
  { page: 'inventory', label: 'Inventory', icon: ICON.inventory },
]
const SOON: { label: string; icon: string }[] = [
  { label: 'Cost', icon: ICON.cost },
  { label: 'Access', icon: ICON.access },
]

const PAGES: Page[] = ['overview', 'map', 'inventory']
const pageFromHash = (): Page => PAGES.find((p) => location.hash === `#${p}`) ?? 'overview'

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState<Page>(pageFromHash)
  const [filters, setFilters] = useState<Filters>(NO_FILTERS)
  const [openId, setOpenId] = useState<string | null>(null)
  const [mapSelected, setMapSelected] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [now, setNow] = useState(Date.now)
  const searchBox = useRef<HTMLInputElement>(null)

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
        .finally(() => setNow(Date.now()))
    load()
    const timer = setInterval(load, 60_000)
    return () => {
      stop = true
      clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    const onKey = (e: KeyboardEvent) => {
      const typing = /INPUT|SELECT|TEXTAREA/.test((e.target as HTMLElement).tagName)
      if (e.key === '/' && !typing) {
        e.preventDefault()
        searchBox.current?.focus()
      }
    }
    addEventListener('hashchange', onHash)
    document.addEventListener('keydown', onKey)
    return () => {
      removeEventListener('hashchange', onHash)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  const go = (p: Page) => {
    location.hash = p
    setPage(p)
  }
  const showFiltered = (f: Filters) => {
    setFilters(f)
    go('inventory')
  }
  const close = useCallback(() => setOpenId(null), [])

  const hits = snapshot && query.trim() ? snapshot.resources.filter((r) => search(r, query)).slice(0, 8) : []
  const open = snapshot?.resources.find((r) => r.id === openId) ?? null
  // Twice the poll interval without a new snapshot means the collector is failing.
  const stale = !!snapshot && !!meta && now - Date.parse(snapshot.collected_at) > meta.poll_interval_minutes * 120_000

  return (
    <div className="app">
      <nav className="side">
        <div className="brand">
          <span className="logo">
            <Icon d={ICON.logo} />
          </span>
          Infraglance
        </div>
        {NAV.map((n) => (
          <button key={n.page} className={page === n.page ? 'on' : ''} onClick={() => go(n.page)}>
            <Icon d={n.icon} />
            {n.label}
          </button>
        ))}
        {SOON.map((n) => (
          <button key={n.label} disabled title="Not built yet">
            <Icon d={n.icon} />
            {n.label}
            <span className="soon">Soon</span>
          </button>
        ))}
        <div className="foot">
          <b>Read-only.</b>
          <br />
          Infraglance never changes anything in AWS.
          {meta && <div className="ver">v{meta.version}</div>}
        </div>
      </nav>

      <div className="main">
        {meta?.demo && (
          <div className="banner">
            <b>Demo mode</b> · sample data, not a real account. Add a config file to read your own.
          </div>
        )}
        <header>
          {meta && meta.accounts.length > 0 && (
            <div className="seg">
              {meta.accounts.map((a) => (
                <span key={a}>{a}</span>
              ))}
            </div>
          )}
          {snapshot && meta && (
            <div className={`fresh ${stale ? 'stale' : ''}`}>
              <span className="pulse" />
              Updated {ago(snapshot.collected_at, now)} · refreshes every {meta.poll_interval_minutes} min
              {stale && ' · refresh is failing'}
            </div>
          )}
          <div className="searchbox">
            <Icon d={ICON.search} />
            <input
              ref={searchBox}
              placeholder="Search any resource…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  setQuery('')
                  e.currentTarget.blur()
                }
              }}
            />
            <kbd>/</kbd>
            {query.trim() && (
              <div className="results">
                {hits.map((r) => (
                  <button
                    key={r.id}
                    onClick={() => {
                      setOpenId(r.id)
                      setQuery('')
                    }}
                  >
                    <HealthIcon health={r.health} />
                    <span className="name">{r.name}</span>
                    <span className="sub">{r.group ?? 'Not tagged'}</span>
                    <TypeTag type={r.type} />
                  </button>
                ))}
                {hits.length === 0 && <div className="none">No resource matches.</div>}
              </div>
            )}
          </div>
        </header>

        <main>
          {error && <div className="alarm">{error}</div>}
          {!snapshot && !error && <p className="sub">Loading…</p>}
          {snapshot && (
            <>
              {snapshot.errors.length > 0 && (
                <div className="alarm warn">
                  <div>
                    <b>Some resources are missing.</b> These collectors failed in the last refresh:
                    <ul>
                      {snapshot.errors.map((e) => (
                        <li key={e}>{e}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
              {page === 'overview' && <Overview snapshot={snapshot} onFilter={showFiltered} onOpen={setOpenId} />}
              {page === 'map' && (
                <InfraMap
                  snapshot={snapshot}
                  selected={mapSelected}
                  onSelect={setMapSelected}
                  onOpen={setOpenId}
                  onInventory={() => showFiltered({ ...NO_FILTERS, linked: NOT_LINKED })}
                />
              )}
              {page === 'inventory' && (
                <Inventory snapshot={snapshot} filters={filters} onFilter={setFilters} onOpen={setOpenId} />
              )}
            </>
          )}
        </main>
      </div>

      {snapshot && (
        <Drawer
          resource={open}
          snapshot={snapshot}
          onOpen={setOpenId}
          onClose={close}
          onShowOnMap={(id) => {
            setMapSelected(id)
            setOpenId(null)
            go('map')
          }}
        />
      )}
    </div>
  )
}

function Icon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  )
}
