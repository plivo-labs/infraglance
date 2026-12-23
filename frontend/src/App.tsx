import {
  ChartLine,
  CircleDollarSign,
  LayoutDashboard,
  type LucideIcon,
  Lock,
  Moon,
  Rows3,
  Search,
  Share2,
  Sun,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { AccessPage } from './Access'
import { type Day, getHistory, getMeta, getSnapshot, type Meta, type Snapshot } from './api'
import { Notice, StatusDot, TypeTag } from './components'
import { Badge } from './components/ui/badge'
import { Button } from './components/ui/button'
import { Input } from './components/ui/input'
import { Skeleton } from './components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from './components/ui/tabs'
import { CostPage } from './Cost'
import { Drawer } from './Drawer'
import { Inventory } from './Inventory'
import { ago, type Filters, NO_FILTERS, NOT_LINKED, scope, search, severalAccounts, trend } from './lib'
import { cn } from './lib/utils'
import { InfraMap } from './Map'
import { Overview } from './Overview'
import { HistoryPage } from './Trend'

type Page = 'overview' | 'map' | 'inventory' | 'history' | 'cost' | 'access'

const NAV: { page: Page; label: string; icon: LucideIcon }[] = [
  { page: 'overview', label: 'Overview', icon: LayoutDashboard },
  { page: 'map', label: 'Map', icon: Share2 },
  { page: 'inventory', label: 'Inventory', icon: Rows3 },
  { page: 'history', label: 'History', icon: ChartLine },
  { page: 'cost', label: 'Cost', icon: CircleDollarSign },
  { page: 'access', label: 'Access', icon: Lock },
]

type Theme = 'light' | 'dark'
const REPO_URL = 'https://github.com/plivo-labs/infraglance'

// GitHub's mark; lucide-react no longer ships brand icons.
function GitHubMark() {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  )
}

const THEME_KEY = 'infraglance-theme'
const ACCOUNT_KEY = 'infraglance-account'
const EVERY_ACCOUNT = 'all' // the switch needs a value for "no account chosen"

function remembered(key: string): string {
  try {
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

const PAGES: Page[] = ['overview', 'map', 'inventory', 'history', 'cost', 'access']
const pageFromHash = (): Page => PAGES.find((p) => location.hash === `#${p}`) ?? 'overview'

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [whole, setWhole] = useState<Snapshot | null>(null)
  const [history, setHistory] = useState<Day[]>([])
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
    document.documentElement.classList.contains('dark') ? 'dark' : 'light',
  )
  const searchBox = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let stop = false
    const load = () =>
      // The history is an extra: without it the trend is empty and everything else still shows.
      Promise.all([getMeta(), getSnapshot(), getHistory().catch(() => [])])
        .then(([m, s, h]) => {
          if (stop) return
          setMeta(m)
          setWhole(s)
          setHistory(h)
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
    document.documentElement.classList.toggle('dark', next === 'dark')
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
  const days = useMemo(() => trend(history, account), [history, account])
  const present = useMemo(() => new Set(snapshot?.resources.map((r) => r.id)), [snapshot])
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
    <div className="grid min-h-screen grid-cols-[232px_minmax(0,1fr)]">
      <nav className="sticky top-0 flex h-screen flex-col border-r px-3 py-4">
        <div className="mb-6 flex items-center gap-2.5 px-2">
          <span className="grid size-7 place-items-center rounded bg-primary text-primary-foreground">
            <Share2 className="size-4" aria-hidden="true" />
          </span>
          <span className="font-display text-h4-500">Infraglance</span>
        </div>
        <div className="mb-2 px-2 text-label text-muted-foreground">Monitor</div>
        {NAV.map((n) => (
          <button
            key={n.page}
            aria-current={page === n.page ? 'page' : undefined}
            className={cn(
              'mb-0.5 flex h-9 items-center gap-2.5 rounded px-2 text-left transition-colors duration-(--duration-fast) outline-none focus-visible:ring-2 focus-visible:ring-ring',
              page === n.page
                ? 'bg-surface-2 text-s-500 text-foreground'
                : 'text-s-400 text-ink-muted hover:bg-surface hover:text-foreground',
            )}
            onClick={() => go(n.page)}
          >
            <n.icon className="size-4" aria-hidden="true" />
            {n.label}
          </button>
        ))}
        <div className="mt-auto rounded border bg-surface p-3 text-xs-400 text-muted-foreground">
          <div className="mb-1 text-label text-foreground">Read-only</div>
          Infraglance never changes anything in AWS.
          {meta && <div className="mt-2 font-mono text-xxs-400">v{meta.version}</div>}
        </div>
      </nav>

      <div className="min-w-0">
        {meta?.demo && (
          <div className="border-b bg-surface-2 px-8 py-2 text-s-400 text-ink-muted">
            <span className="mr-2 text-label text-foreground">Demo mode</span>
            Sample data, not a real account. Add a config file to read your own.
          </div>
        )}
        <header className="sticky top-0 z-30 flex h-14 items-center gap-4 border-b bg-background/80 px-8 backdrop-blur">
          {meta && meta.accounts.length === 1 && <Badge variant="secondary">{meta.accounts[0]}</Badge>}
          {meta && meta.accounts.length > 1 && (
            <Tabs value={account || EVERY_ACCOUNT} onValueChange={(a) => pick(a === EVERY_ACCOUNT ? '' : a)}>
              <TabsList aria-label="Account">
                {[EVERY_ACCOUNT, ...meta.accounts].map((a) => (
                  <TabsTrigger key={a} value={a} className="px-3 font-mono text-label">
                    {a === EVERY_ACCOUNT ? 'All accounts' : a}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
          )}
          {snapshot && meta && (
            <div className="flex items-center gap-2 text-s-400 text-muted-foreground">
              <StatusDot health={stale ? 'bad' : 'ok'} className={stale ? '' : 'ig-pulse'} />
              <span>
                Updated {ago(snapshot.collected_at, now)}, refreshes every {meta.poll_interval_minutes} min
                {stale && <span className="text-status-danger">, refresh is failing</span>}
              </span>
            </div>
          )}
          <div className="relative ml-auto w-80">
            <Search
              className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              ref={searchBox}
              className="px-9"
              placeholder="Search any resource"
              aria-label="Search any resource"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  setQuery('')
                  e.currentTarget.blur()
                }
              }}
            />
            <kbd className="pointer-events-none absolute top-2 right-2 rounded border bg-surface px-1.5 font-mono text-xs-400 text-muted-foreground">
              /
            </kbd>
            {query.trim() && (
              <div className="absolute top-11 right-0 left-0 z-40 rounded border bg-popover p-1 shadow-sh1">
                {hits.map((r) => (
                  <button
                    key={r.id}
                    className="flex w-full items-center gap-2.5 rounded px-2 py-2 text-left outline-none hover:bg-accent focus-visible:bg-accent"
                    onClick={() => {
                      setOpenId(r.id)
                      setQuery('')
                    }}
                  >
                    <StatusDot health={r.health} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-s-500">{r.name}</span>
                      <span className="block truncate text-xs-400 text-muted-foreground">
                        {several && `${r.account}, `}
                        {r.group ?? 'Not tagged'}
                      </span>
                    </span>
                    <TypeTag type={r.type} />
                  </button>
                ))}
                {hits.length === 0 && (
                  <div className="px-2 py-3 text-s-400 text-muted-foreground">No resource matches.</div>
                )}
              </div>
            )}
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            {theme === 'dark' ? <Sun /> : <Moon />}
          </Button>
          <Button variant="ghost" size="icon" asChild>
            <a
              href={REPO_URL}
              target="_blank"
              rel="noreferrer"
              aria-label="Infraglance on GitHub"
              title="Infraglance on GitHub"
            >
              <GitHubMark />
            </a>
          </Button>
        </header>

        <main className="mx-auto max-w-[1280px] px-8 pt-8 pb-16">
          {error && (
            <div className="mb-6">
              <Notice health="bad">{error}</Notice>
            </div>
          )}
          {!snapshot && !error && (
            <div aria-label="Loading">
              <Skeleton className="mb-2 h-8 w-48" />
              <Skeleton className="mb-6 h-5 w-80" />
              <div className="mb-6 grid grid-cols-2 gap-4 xl:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-[118px]" />
                ))}
              </div>
              <Skeleton className="h-96" />
            </div>
          )}
          {snapshot && (
            <>
              {snapshot.errors.length > 0 && (
                <div className="mb-6">
                  <Notice health="warn">
                    <span className="text-s-600">Some resources are missing.</span> These collectors failed in the last
                    refresh:
                    <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                      {snapshot.errors.map((e) => (
                        <li key={e}>{e}</li>
                      ))}
                    </ul>
                  </Notice>
                </div>
              )}
              {page === 'overview' && (
                <Overview
                  snapshot={snapshot}
                  days={days}
                  onFilter={showFiltered}
                  onOpen={setOpenId}
                  onMap={() => go('map')}
                  onHistory={() => go('history')}
                />
              )}
              {page === 'history' && (
                <HistoryPage
                  days={days}
                  tag={snapshot.group_by_tag}
                  present={present}
                  onOpen={setOpenId}
                  onFilter={showFiltered}
                />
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
