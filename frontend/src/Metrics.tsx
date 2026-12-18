import { useState } from 'react'

import type { Metric } from './api'
import { StatusDot } from './components'
import { measure } from './lib'

const W = 120
const H = 36
const PAD = 3 // room for the line's own thickness at the top and bottom

const HOUR = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

/** How busy a resource has been over the last day: one row per number CloudWatch keeps for it. */
export function Metrics({ metrics, until }: { metrics: Metric[]; until: string }) {
  return (
    <div className="rounded border">
      {metrics.map((m) => (
        <Row key={m.key} metric={m} until={until} />
      ))}
    </div>
  )
}

function Row({ metric: m, until }: { metric: Metric; until: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const at = hover !== null ? m.points[hover] : null
  // Point i is the hour that ends (points - 1 - i) hours before the snapshot was taken.
  const ends = hover !== null ? Date.parse(until) - (m.points.length - 1 - hover) * 3_600_000 : 0

  const worst = `${m.low_is_bad ? 'Lowest' : 'Peak'} ${measure(m.worst, m.unit)}`
  const of = m.capacity ? ` of ${measure(m.capacity, m.unit)}` : ''
  const limit = m.limit === null ? '' : `${m.breached ? ', past its limit of' : ' · limit'} ${measure(m.limit, m.unit)}`

  return (
    <div className="flex items-center gap-3 border-b px-3 py-2.5 last:border-b-0">
      <div className="min-w-0 flex-1">
        <div className="truncate text-s-500">{m.label}</div>
        <div className="flex items-baseline gap-1.5 text-xs-400 text-muted-foreground">
          {m.breached && <StatusDot health="warn" className="size-1.5 -translate-y-px" />}
          <span>
            {worst}
            {of}
            {limit}
          </span>
        </div>
      </div>
      <Spark metric={m} hover={hover} onHover={setHover} />
      <div className="w-20 shrink-0 text-right">
        <div className="font-mono text-s-500 tabular-nums">
          {hover === null ? measure(m.latest, m.unit) : at == null ? 'No reading' : measure(at, m.unit)}
        </div>
        <div className="text-xs-400 text-muted-foreground">
          {hover === null ? 'Now' : `${HOUR.format(ends - 3_600_000)} to ${HOUR.format(ends)}`}
        </div>
      </div>
    </div>
  )
}

interface SparkProps {
  metric: Metric
  hover: number | null
  onHover: (i: number | null) => void
}

/** The day as a line, one point per hour, with the limit as a dashed rule. Point at it to read an hour. */
function Spark({ metric: m, hover, onHover }: SparkProps) {
  const known = m.points.filter((p): p is number => p !== null)
  // A part runs to its whole and a busy share to 100. Anything else, a small share included (an error rate of
  // 2% would be a flat line under 100), runs to its own highest reading.
  const high = Math.max(...known, m.limit ?? 0)
  const top =
    m.capacity ?? (m.unit === 'percent' && high > 50 ? Math.max(100, high) : Math.max(high, Number.MIN_VALUE) * 1.1)
  const step = W / (m.points.length - 1)
  const x = (i: number) => i * step
  const y = (v: number) => PAD + (1 - v / top) * (H - 2 * PAD)

  // Hours with no reading break the line instead of being drawn through.
  let path = ''
  let pen = false
  m.points.forEach((p, i) => {
    if (p === null) pen = false
    else {
      path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p).toFixed(1)}`
      pen = true
    }
  })
  const lone = m.points.flatMap((p, i) =>
    p !== null && m.points[i - 1] == null && m.points[i + 1] == null ? [[i, p] as const] : [],
  )
  const at = hover !== null ? m.points[hover] : null

  return (
    <svg
      className="shrink-0 overflow-visible"
      width={W}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={`${m.label} over the last ${m.points.length} hours`}
      onMouseLeave={() => onHover(null)}
      onMouseMove={(e) => {
        const box = e.currentTarget.getBoundingClientRect()
        const i = Math.round(((e.clientX - box.left) / box.width) * (m.points.length - 1))
        onHover(Math.min(m.points.length - 1, Math.max(0, i)))
      }}
    >
      <line className="stroke-border" x1="0" x2={W} y1={H - 0.5} y2={H - 0.5} />
      {m.limit !== null && m.limit <= top && (
        <line className="stroke-border-strong" strokeDasharray="3 3" x1="0" x2={W} y1={y(m.limit)} y2={y(m.limit)} />
      )}
      <path
        className="fill-none stroke-chart-1"
        strokeWidth="1.5"
        strokeLinejoin="round"
        strokeLinecap="round"
        d={path}
      />
      {lone.map(([i, p]) => (
        <circle key={i} className="fill-chart-1" cx={x(i)} cy={y(p)} r="1.5" />
      ))}
      {hover !== null && (
        <>
          <line className="stroke-border-strong" x1={x(hover)} x2={x(hover)} y1="0" y2={H} />
          {at != null && (
            <circle className="fill-chart-1 stroke-background" strokeWidth="2" cx={x(hover)} cy={y(at)} r="4" />
          )}
        </>
      )}
      <rect className="fill-transparent" width={W} height={H} />
    </svg>
  )
}
