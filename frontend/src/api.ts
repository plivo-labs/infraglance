// Mirrors backend/infraglance/models.py.
export type Health = 'ok' | 'warn' | 'bad' | 'off'

export interface Resource {
  id: string
  type: string
  name: string
  account: string
  region: string
  group: string | null
  health: Health
  status: string
  issue: string | null
  alarms: string[]
  tags: Record<string, string>
  details: Record<string, string>
}

export interface Connection {
  source: string
  target: string
  label: string
  inferred: boolean
}

export interface CostLine {
  name: string | null // a value of the grouping tag, or an AWS service; null = carries no grouping tag
  month_to_date: number
  last_month: number
}

export interface Cost {
  collected_at: string
  through: string // last complete day included in month_to_date, as YYYY-MM-DD
  month_to_date: number
  last_month: number
  by_group: CostLine[]
  by_service: CostLine[]
  untagged_by_service: CostLine[]
  daily: { day: string; amount: number }[]
}

export interface Snapshot {
  collected_at: string
  demo: boolean
  group_by_tag: string
  resources: Resource[]
  connections: Connection[]
  unmatched_alarms: string[]
  cost: Cost | null
  errors: string[]
}

export interface Meta {
  version: string
  demo: boolean
  poll_interval_minutes: number
  group_by_tag: string
  accounts: string[]
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path)
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail ?? `${path} answered ${response.status}`)
  }
  return response.json()
}

export const getMeta = () => get<Meta>('/api/meta')
export const getSnapshot = () => get<Snapshot>('/api/snapshot')
