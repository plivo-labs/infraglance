import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { getMeta, getSnapshot, type Meta, type Snapshot } from './api'
import { HealthIcon, Icon, ICON, TypeTag } from './components'
import { AccessPage } from './Access'
import { CostPage } from './Cost'
import { Drawer } from './Drawer'
import { Inventory } from './Inventory'
import { ago, type Filters, NO_FILTERS, NOT_LINKED, scope, search, severalAccounts } from './lib'
import { InfraMap } from './Map'
import { Overview } from './Overview'

type Page = 'overview' | 'map' | 'inventory' | 'cost' | 'access'

const NAV: { page: Page; label: string; icon: string }[] = [
  { page: 'overview', label: 'Overview', icon: ICON.overview },
  { page: 'map', label: 'Map', icon: ICON.map },
  { page: 'inventory', label: 'Inventory', icon: ICON.inventory },
  { page: 'cost', label: 'Cost', icon: ICON.cost },
  { page: 'access', label: 'Access', icon: ICON.access },
]

type Theme = 'light' | 'dark'
const THEME_KEY = 'infraglance-theme'
const ACCOUNT_KEY = 'infraglance-account'

function remembered(key: string): string {
  try {
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

const PAGES: Page[] = ['overview', 'map', 'inventory', 'cost', 'access']
const pageFromHash = (): Page => PAGES.find((p) => location.hash === `#${p}`) ?? 'overview'

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [whole, setWhole] = useState<Snapshot | null>(null)
  const [chosen, setChosen] = useState(() => remembered(ACCOUNT_KEY))
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState<Page>(pageFromHash)
  const [filters, setFilters] = useState<Filters>(NO_FILTERS)
  const [openId, setOpenId] = useState<string | null>(null)
  const [mapSelected, setMapSelected] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [now, setNow] = useState(Date.now)
  // index.html has already set the theme on <html> before the first paint; this only mirrors and changes it.
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light',
  )
  const searchBox = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let stop = false
    const load = () =>
      Promise.all([getMeta(), getSnapshot()])
        .then(([m, s]) => {
          if (stop) return
          setMeta(m)
          setWhole(s)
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

  const toggleTheme = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try {
      localStorage.setItem(THEME_KEY, next)
    } catch {
      // Private browsing can refuse storage; the choice then lasts for this visit only.
    }
    setTheme(next)
  }
  // '' = every account. A remembered account that is no longer configured counts as every account.
  const account = meta?.accounts.includes(chosen) ? chosen : ''
  const snapshot = useMemo(() => whole && scope(whole, account), [whole, account])
  const pick = (a: string) => {
    try {
      localStorage.setItem(ACCOUNT_KEY, a)
    } catch {
      // As with the theme: the choice then lasts for this visit only.
    }
    setChosen(a)
    setFilters(NO_FILTERS)
    setMapSelected(null)
    setOpenId(null)
  }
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
  const several = !!snapshot && severalAccounts(snapshot.resources)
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
        <div className="navh">Monitor</div>
        {NAV.map((n) => (
          <button key={n.page} className={page === n.page ? 'on' : ''} onClick={() => go(n.page)}>
            <Icon d={n.icon} />
            {n.label}
          </button>
        ))}
        <div className="foot">
          <b>Read-only</b>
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
          {meta && meta.accounts.length === 1 && (
            <div className="seg">
              <span>{meta.accounts[0]}</span>
            </div>
          )}
          {meta && meta.accounts.length > 1 && (
            <div className="seg pick" role="group" aria-label="Account">
              {['', ...meta.accounts].map((a) => (
                <button
                  key={a}
                  className={account === a ? 'on' : ''}
                  aria-pressed={account === a}
                  onClick={() => pick(a)}
                >
                  {a || 'All accounts'}
                </button>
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
                    <span className="sub">
                      {several && `${r.account} · `}
                      {r.group ?? 'Not tagged'}
                    </span>
                    <TypeTag type={r.type} />
                  </button>
                ))}
                {hits.length === 0 && <div className="none">No resource matches.</div>}
              </div>
            )}
          </div>
          <button
            className="iconbtn"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            <Icon d={theme === 'dark' ? ICON.sun : ICON.moon} />
          </button>
        </header>

        <main>
          {error && <div className="alarm">{error}</div>}
          {!snapshot && !error && (
            <div className="loading" aria-label="Loading">
              <i />
              <i />
              <i />
              <i />
            </div>
          )}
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
              {page === 'overview' && (
                <Overview snapshot={snapshot} onFilter={showFiltered} onOpen={setOpenId} onMap={() => go('map')} />
              )}
              {page === 'map' && (
                <InfraMap
                  snapshot={snapshot}
                  selected={mapSelected}
                  onSelect={setMapSelected}
                  onOpen={setOpenId}
                  onInventory={() => showFiltered({ ...NO_FILTERS, linked: NOT_LINKED })}
                />
              )}
              {page === 'cost' && <CostPage snapshot={snapshot} onFilter={showFiltered} />}
              {page === 'access' && <AccessPage snapshot={snapshot} now={now} onOpen={setOpenId} />}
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
