// Mirrors backend/infraglance/models.py.
export type Health = 'ok' | 'warn' | 'bad' | 'off'

/** One number CloudWatch keeps about a resource, over the last 24 hours. */
export interface Metric {
  key: string
  label: string
  unit: 'percent' | 'count' | 'bytes' | 'seconds'
  low_is_bad: boolean // true where running out is the worry: free memory, free storage
  latest: number
  worst: number // the highest reading of the day, or the lowest where low_is_bad
  points: (number | null)[] // one per hour, oldest first, each the worst of its hour
  capacity: number | null // what the number is a part of, in the same unit
  limit: number | null // past this the resource counts as degraded; null = not judged
  breached: boolean
}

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
  metrics: Metric[]
  created_at: string | null
  /** The last change AWS keeps a time for; what that is differs by type (see UPDATED in lib). */
  updated_at: string | null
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
  by_account: Record<string, Cost> // the same figures per account; empty when there is only one
}

export interface Login {
  id: string
  kind: 'root' | 'user' | 'sso' | 'account' | 'github' | 'federated' | 'anyone'
  name: string
  account: string
  via: string // how it gets in
  admin: boolean
  last_used: string | null
  health: Health
  issues: string[]
}

export interface Exposure {
  id: string
  account: string
  region: string
  group_id: string
  group_name: string
  ports: string
  used_by: string[]
  resources: string[] // Resource.id of the users that are in the snapshot
  public: boolean
  health: Health
  issue: string
}

export interface Access {
  logins: Login[]
  service_roles: number
  service_roles_by_account: Record<string, number>
  exposures: Exposure[]
}

export interface Snapshot {
  collected_at: string
  demo: boolean
  group_by_tag: string
  resources: Resource[]
  connections: Connection[]
  unmatched_alarms: string[]
  cost: Cost | null
  access: Access | null
  errors: string[]
}

/** Who made a change, as CloudTrail recorded it. */
export interface Actor {
  // a person through single sign-on, an IAM user, the root user, a role (a deploy pipeline), or an AWS service
  kind: 'person' | 'user' | 'root' | 'role' | 'service'
  name: string
  via: string | null // a person's single sign-on permission set
  at: string
  event: string // "RunInstances", "DeleteQueue", ...
}

export interface Change {
  id: string // Resource.id
  type: string
  name: string
  by: Actor | null
  looked_up: boolean // CloudTrail had nothing, so `by` stays null
}

/** One account's counts on one day: the history kept after the snapshot itself is replaced. */
export interface Day {
  day: string // YYYY-MM-DD, UTC
  account: string
  resources: number
  untagged: number
  by_type: Record<string, number>
  by_health: Partial<Record<Health, number>>
  added: Change[] // were not there on the day recorded before this one
  removed: Change[]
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
export const getHistory = () => get<Day[]>('/api/history')
