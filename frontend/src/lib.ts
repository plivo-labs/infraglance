import type { Health, Resource } from './api'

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

export const usd = (n: number | null) => (n === null ? '—' : `$${Math.round(n).toLocaleString()}`)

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

export interface Group {
  name: string
  resources: Resource[]
  worst: Health
  cost: number | null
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
      cost: rs.some((r) => r.cost_mtd !== null) ? rs.reduce((sum, r) => sum + (r.cost_mtd ?? 0), 0) : null,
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
