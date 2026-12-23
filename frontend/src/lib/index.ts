import type { Change, Day, Health, Metric, Resource, Snapshot } from '../api'

export const HEALTH: Record<Health, { label: string; icon: string }> = {
  ok: { label: 'Healthy', icon: '✓' },
  warn: { label: 'Degraded', icon: '!' },
  bad: { label: 'Down', icon: '✕' },
  off: { label: 'Stopped', icon: '–' },
}

/** Problems first. */
export const HEALTH_ORDER: Health[] = ['bad', 'warn', 'ok', 'off']

export const NOT_TAGGED = '__none'
export const NOT_LINKED = 'none'

export interface Filters {
  type: string // '' = all
  group: string // '' = all, NOT_TAGGED = resources without the grouping tag
  health: Health | ''
  region: string
  linked: '' | typeof NOT_LINKED // NOT_LINKED = only resources with no connections
  q: string
}

export const NO_FILTERS: Filters = { type: '', group: '', health: '', region: '', linked: '', q: '' }

/** Whole dollars once the amount is large enough for cents not to matter. */
export const usd = (n: number) => (Math.abs(n) < 100 ? `$${n.toFixed(2)}` : `$${Math.round(n).toLocaleString('en-US')}`)

export const count = (resources: Resource[], health: Health) => resources.filter((r) => r.health === health).length

export function matches(r: Resource, f: Filters, linked: Set<string>): boolean {
  if (f.linked && linked.has(r.id)) return false
  if (f.type && r.type !== f.type) return false
  if (f.health && r.health !== f.health) return false
  if (f.region && r.region !== f.region) return false
  if (f.group && (f.group === NOT_TAGGED ? r.group !== null : r.group !== f.group)) return false
  return !f.q || search(r, f.q)
}

export const search = (r: Resource, q: string) =>
  `${r.name} ${r.type} ${r.group ?? ''}`.toLowerCase().includes(q.trim().toLowerCase())

/** The snapshot as it would be if only this account had been read. '' = every account, unchanged. */
export function scope(s: Snapshot, account: string): Snapshot {
  if (!account) return s
  const resources = s.resources.filter((r) => r.account === account)
  const ids = new Set(resources.map((r) => r.id))
  return {
    ...s,
    resources,
    connections: s.connections.filter((c) => ids.has(c.source) && ids.has(c.target)),
    cost: s.cost && (s.cost.by_account[account] ?? null),
    access: s.access && {
      logins: s.access.logins.filter((l) => l.account === account),
      service_roles: s.access.service_roles_by_account[account] ?? 0,
      service_roles_by_account: s.access.service_roles_by_account,
      exposures: s.access.exposures.filter((e) => e.account === account),
    },
  }
}

/** One day of the history: the accounts in view, added up. */
export interface TrendDay {
  day: string // YYYY-MM-DD
  resources: number
  untagged: number
  attention: number // down or degraded
  by_type: Record<string, number>
  added: Change[]
  removed: Change[]
}

/** The history as one row per day, oldest first, for one account or ('' =) all of them together. */
export function trend(history: Day[], account: string): TrendDay[] {
  const days = new Map<string, TrendDay>()
  for (const d of history) {
    if (account && d.account !== account) continue
    const sum = days.get(d.day) ?? {
      day: d.day,
      resources: 0,
      untagged: 0,
      attention: 0,
      by_type: {},
      added: [],
      removed: [],
    }
    sum.resources += d.resources
    sum.untagged += d.untagged
    sum.attention += (d.by_health.bad ?? 0) + (d.by_health.warn ?? 0)
    for (const [type, n] of Object.entries(d.by_type)) sum.by_type[type] = (sum.by_type[type] ?? 0) + n
    sum.added.push(...d.added)
    sum.removed.push(...d.removed)
    days.set(d.day, sum)
  }
  return [...days.values()].sort((a, b) => a.day.localeCompare(b.day))
}

/** A round number near the given size: 1, 2 or 5 times a power of ten. */
export function niceStep(rough: number): number {
  const power = 10 ** Math.floor(Math.log10(Math.max(rough, 0.01)))
  const unit = rough / power
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power
}

/** True when the rows come from more than one account, so each row has to say which. */
export const severalAccounts = (rows: { account: string }[]) => new Set(rows.map((r) => r.account)).size > 1

export interface Group {
  name: string
  resources: Resource[]
  worst: Health
}

/** Resources per value of the grouping tag, biggest problems first, then largest. */
export function groups(resources: Resource[]): Group[] {
  const by = new Map<string, Resource[]>()
  for (const r of resources) if (r.group) by.set(r.group, [...(by.get(r.group) ?? []), r])
  return [...by]
    .map(([name, rs]) => ({
      name,
      resources: rs,
      worst: HEALTH_ORDER.find((h) => h !== 'off' && count(rs, h) > 0) ?? 'off',
    }))
    .sort(
      (a, b) =>
        HEALTH_ORDER.indexOf(a.worst) - HEALTH_ORDER.indexOf(b.worst) ||
        b.resources.length - a.resources.length ||
        a.name.localeCompare(b.name),
    )
}

export function ago(iso: string, now: number): string {
  const minutes = Math.max(0, Math.round((now - Date.parse(iso)) / 60_000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  return `${hours} hour${hours === 1 ? '' : 's'} ago`
}

/** "instance_type" -> "Instance type" */
export const label = (key: string) => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, ' ')

/** What a resource's updated_at records, by type. AWS keeps a different "last change" for each. */
export const UPDATED: Record<string, string> = {
  ecs: 'Last deployed',
  ec2: 'Last started',
  sqs: 'Settings changed',
}

const DAY = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const TIME = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

/** A date and a time in the reader's own time zone, apart so a table can set them on two lines. */
export function when(iso: string): [day: string, time: string] {
  const d = new Date(iso)
  return [DAY.format(d), TIME.format(d)]
}

/** A metric's value in words: "85%", "0.6 GB", "444", "1.5 hours". Says the same as show() in the backend. */
export function measure(value: number, unit: Metric['unit']): string {
  const short = (n: number) => String(Number(n.toFixed(1)))
  if (unit === 'percent') return `${value >= 10 || value === 0 ? Math.round(value) : short(value)}%`
  if (unit === 'seconds') {
    for (const [size, name] of [
      [86400, 'day'],
      [3600, 'hour'],
      [60, 'min'],
    ] as const) {
      if (value >= size) {
        const n = short(value / size)
        return n === '1' || name === 'min' ? `${n} ${name}` : `${n} ${name}s`
      }
    }
    return value >= 1 || value === 0 ? `${Math.round(value)} s` : `${Math.round(value * 1000)} ms`
  }
  if (unit === 'bytes') {
    const gb = value / 2 ** 30
    if (gb > 0 && gb < 1)
      return value >= 2 ** 20 ? `${Math.round(value / 2 ** 20)} MB` : `${Math.round(value / 2 ** 10)} KB`
    return `${gb >= 10 ? Math.round(gb) : short(gb)} GB`
  }
  return Math.round(value).toLocaleString('en-US')
}
