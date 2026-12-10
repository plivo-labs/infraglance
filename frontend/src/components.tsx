import type { Health, Resource } from './api'
import { count, HEALTH } from './lib'

export const ICON = {
  logo: 'M8.300 11l7.400-4M8.300 13l7.400 4M6 9.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM18 3.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM18 15.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5z',
  overview: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z',
  inventory: 'M4 6h16M4 12h16M4 18h16',
  map: 'M7.300 11l9.400-5M7.300 13l9.400 5M5 9.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM19 2.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM19 16.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5z',
  cost: 'M12 3v18M16.500 7.500C15.900 6 14.200 5 12 5 9.500 5 7.500 6.300 7.500 8.500c0 4.500 9.500 2 9.500 7 0 2.200-2.200 3.500-5 3.500-2.500 0-4.300-1-5-2.800',
  access: 'M5 11h14v10H5zM8 11V8a4 4 0 018 0v3',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-3.500-3.500',
  sun: 'M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2.500M12 19.500V22M2 12h2.500M19.500 12H22M4.900 4.900l1.800 1.800M17.300 17.300l1.800 1.800M4.900 19.100l1.800-1.800M17.300 6.700l1.800-1.800',
  moon: 'M20.500 14.500A8.500 8.500 0 019.500 3.500a8.500 8.500 0 1011 11z',
  stack: 'M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5M3 17.500l9 5 9-5',
  alert: 'M12 3.500l9.500 16.500h-19L12 3.500zM12 10v4.500M12 17.300v.200',
  tag: 'M3.500 3.500h8l9 9-8 8-9-9v-8zM8 8h.010',
  link: 'M10 14a4.500 4.500 0 006.400 0l3-3a4.500 4.500 0 00-6.400-6.400l-1 1M14 10a4.500 4.500 0 00-6.400 0l-3 3a4.500 4.500 0 006.400 6.400l1-1',
  trend: 'M3 17l6-6 4 4 8-8M15 7h6v6',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  shield: 'M12 3l8 3v6c0 4.500-3.200 8-8 9-4.800-1-8-4.500-8-9V6l8-3zM9 12l2.200 2.200L15.500 10',
  globe:
    'M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c2.500 2.600 3.800 5.600 3.800 9s-1.300 6.400-3.800 9c-2.500-2.600-3.800-5.600-3.800-9S9.500 5.600 12 3z',
  chevron: 'M9 6l6 6-6 6',
  close: 'M6 6l12 12M18 6L6 18',
}

export function Icon({ d }: { d: string }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  )
}

/** Health is always an icon and a label together, never colour alone. */
export function Status({ health }: { health: Health }) {
  return (
    <span className={`st ${health}`}>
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

const R = 54 // ring radius
const RING = 2 * Math.PI * R
const SLIT = 3 // gap between segments, in the same units as the ring's length

/** How all resources split by health: a ring with the total in the middle. Each segment filters the inventory. */
export function HealthRing({ resources, onPick }: { resources: Resource[]; onPick: (h: Health) => void }) {
  const parts = SEGMENTS.map((h) => [h, count(resources, h)] as const).filter(([, n]) => n > 0)
  const total = resources.length
  const slit = parts.length > 1 ? SLIT : 0
  let start = 0
  return (
    <svg className="ring" viewBox="0 0 132 132" role="img" aria-label={`${total} resources by health`}>
      <circle className="track" cx="66" cy="66" r={R} />
      {parts.map(([h, n]) => {
        const length = (n / total) * RING
        const seg = (
          <circle
            key={h}
            className={`seg ${h}`}
            cx="66"
            cy="66"
            r={R}
            strokeDasharray={`${Math.max(0.5, length - slit)} ${RING}`}
            strokeDashoffset={-start}
            onClick={() => onPick(h)}
          >
            <title>{`${n} ${HEALTH[h].label.toLowerCase()} · ${Math.round((n / total) * 100)}%`}</title>
          </circle>
        )
        start += length
        return seg
      })}
      <text className="total" x="66" y="65" textAnchor="middle">
        {total}
      </text>
      <text className="unit" x="66" y="82" textAnchor="middle">
        resources
      </text>
    </svg>
  )
}
