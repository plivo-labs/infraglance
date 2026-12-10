import type { Health, Resource } from './api'
import { count, HEALTH } from './lib'

/** Health is always an icon and a label together, never colour alone. */
export function Status({ health }: { health: Health }) {
  return (
    <span className="st">
      <HealthIcon health={health} />
      {HEALTH[health].label}
    </span>
  )
}

export function HealthIcon({ health }: { health: Health }) {
  return (
    <i className={`ic ${health}`} aria-hidden="true">
      {HEALTH[health].icon}
    </i>
  )
}

export function TypeTag({ type }: { type: string }) {
  return <span className="type">{type.toUpperCase()}</span>
}

export function GroupName({ group }: { group: string | null }) {
  return group ? <>{group}</> : <span className="tagx review">Not tagged</span>
}

const SEGMENTS: Health[] = ['ok', 'warn', 'bad', 'off']

/** A thin bar split by how many resources are in each state. */
export function HealthBar({ resources }: { resources: Resource[] }) {
  const parts = SEGMENTS.map((h) => [h, count(resources, h)] as const).filter(([, n]) => n > 0)
  return (
    <div className="hbar" title={parts.map(([h, n]) => `${n} ${HEALTH[h].label.toLowerCase()}`).join(' · ')}>
      {parts.map(([h, n]) => (
        <i key={h} className={h} style={{ flex: n }} />
      ))}
    </div>
  )
}
