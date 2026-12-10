import { useState } from 'react'

import type { CostLine, Snapshot } from './api'
import { Icon, ICON } from './components'
import { type Filters, NO_FILTERS, NOT_TAGGED, usd } from './lib'

interface Props {
  snapshot: Snapshot
  onFilter: (f: Filters) => void
}

const day = (iso: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-US', { timeZone: 'UTC', ...options })
const shortDay = (iso: string) => day(iso, { day: 'numeric', month: 'short' })
const monthName = (iso: string) => day(iso, { month: 'long' })
const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

export function CostPage({ snapshot, onFilter }: Props) {
  const cost = snapshot.cost
  const tag = snapshot.group_by_tag

  if (!cost) {
    return (
      <>
        <div className="title">
          <h1>Cost</h1>
          <p>What your accounts cost, by {tag.toLowerCase()} and by AWS service</p>
        </div>
        <div className="card empty-card">
          {snapshot.demo
            ? 'No cost data.'
            : 'No cost data yet. It is read from AWS Cost Explorer, which needs the ce:GetCostAndUsage permission and cost_refresh_hours above 0.'}
        </div>
      </>
    )
  }

  const through = new Date(`${cost.through}T00:00:00Z`)
  const lastMonthDate = new Date(Date.UTC(through.getUTCFullYear(), through.getUTCMonth(), 0))
    .toISOString()
    .slice(0, 10)
  const daysInMonth = new Date(Date.UTC(through.getUTCFullYear(), through.getUTCMonth() + 1, 0)).getUTCDate()
  const week = cost.daily.slice(-7).map((d) => d.amount)
  const perDay = week.length ? sum(week) / week.length : 0
  const projected = cost.month_to_date + perDay * (daysInMonth - through.getUTCDate())
  const untagged = cost.by_group.find((line) => line.name === null)?.month_to_date ?? 0
  const untaggedShare = cost.month_to_date > 0 ? Math.round((untagged / cost.month_to_date) * 100) : 0
  const known = new Set(snapshot.resources.map((r) => r.group))

  const tiles = [
    {
      label: 'Month to date',
      value: usd(cost.month_to_date),
      sub: `${day(cost.through, { month: 'short' })} 1 – ${through.getUTCDate()}`,
      icon: ICON.cost,
      tone: 'accent',
    },
    {
      label: 'Projected this month',
      value: usd(projected),
      sub: `at ${usd(perDay)} a day, the last 7 days' average`,
      icon: ICON.trend,
      tone: 'accent',
    },
    {
      label: 'Last month',
      value: usd(cost.last_month),
      sub: `all of ${monthName(lastMonthDate)}`,
      icon: ICON.calendar,
      tone: 'accent',
    },
    {
      label: 'Not tagged',
      value: `${untaggedShare}%`,
      sub: `${usd(untagged)} this month has no "${tag}" tag`,
      icon: ICON.tag,
      tone: untaggedShare ? 'warn' : 'ok',
    },
  ]

  return (
    <>
      <div className="title">
        <h1>Cost</h1>
        <p>
          Through {shortDay(cost.through)} · from AWS Cost Explorer, which updates about once a day · unblended cost in
          USD
        </p>
      </div>

      <div className="kpis">
        {tiles.map((t) => (
          <div className="card kpi still" key={t.label}>
            <span className={`badge ${t.tone}`}>
              <Icon d={t.icon} />
            </span>
            <span className="l">{t.label}</span>
            <span className="v">{t.value}</span>
            <span className="s">{t.sub}</span>
          </div>
        ))}
      </div>

      <div className="card gap">
        <h2>
          Daily cost <span className="hint">last {cost.daily.length} days</span>
        </h2>
        <DailyChart days={cost.daily} />
      </div>

      <div className="halves">
        <Lines
          title={`By ${tag}`}
          hint="cost per tag value"
          lines={cost.by_group}
          total={cost.month_to_date}
          lastMonth={monthName(lastMonthDate)}
          onPick={(name) => {
            if (name === null) onFilter({ ...NO_FILTERS, group: NOT_TAGGED })
            else if (known.has(name)) onFilter({ ...NO_FILTERS, group: name })
          }}
          canPick={(name) => name === null || known.has(name)}
        />
        <Lines
          aws
          title="By AWS service"
          hint="works whatever the tagging"
          lines={cost.by_service}
          total={cost.month_to_date}
          lastMonth={monthName(lastMonthDate)}
        />
      </div>

      {cost.untagged_by_service.length > 0 && (
        <Lines
          aws
          title="Not tagged, by AWS service"
          hint={`spend with no "${tag}" tag, which cannot be assigned to a group`}
          lines={cost.untagged_by_service}
          total={untagged}
          lastMonth={monthName(lastMonthDate)}
        />
      )}
    </>
  )
}

interface LinesProps {
  title: string
  hint: string
  lines: CostLine[]
  total: number // month-to-date total the shares are of
  lastMonth: string
  aws?: boolean // the names are AWS services: their "Amazon" and "AWS" prefixes are dropped
  onPick?: (name: string | null) => void
  canPick?: (name: string | null) => boolean
}

/** A ranked table of cost lines: this month so far with its share, and last month beside it. */
function Lines({ title, hint, lines, total, lastMonth, aws, onPick, canPick }: LinesProps) {
  const ranked = [...lines].sort((a, b) => b.month_to_date - a.month_to_date || b.last_month - a.last_month)
  const largest = Math.max(0.01, ...ranked.map((line) => line.month_to_date))
  return (
    <div className="card gap">
      <h2>
        <span className="plain">{title}</span> <span>{ranked.length}</span>
        <span className="hint right">{hint}</span>
      </h2>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th className="r">This month</th>
              <th>Share</th>
              <th className="r">{lastMonth}</th>
            </tr>
          </thead>
          <tbody>
            {ranked.map((line) => {
              const pick = onPick && canPick?.(line.name)
              const share = total > 0 ? (line.month_to_date / total) * 100 : 0
              return (
                <tr
                  key={line.name ?? ''}
                  className={pick ? 'click' : ''}
                  onClick={pick ? () => onPick(line.name) : undefined}
                >
                  <td className="name">
                    {(aws ? line.name?.replace(/^(Amazon|AWS) /, '') : line.name) ?? (
                      <span className="tagx review">Not tagged</span>
                    )}
                  </td>
                  <td className="r num">{usd(line.month_to_date)}</td>
                  <td className="nowrap">
                    <span className="share">
                      <i style={{ width: `${Math.max(0, (line.month_to_date / largest) * 100)}%` }} />
                    </span>
                    <span className="num pct">{share >= 0.5 ? `${Math.round(share)}%` : '<1%'}</span>
                  </td>
                  <td className="r num dimmed">{usd(line.last_month)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const CW = 900 // chart width in its own units; it scales to the card
const CH = 200
const LEFT = 46
const BOTTOM = 22
const TOP = 10

/** One bar per day. Hovering a day shows its date and amount. */
function DailyChart({ days }: { days: { day: string; amount: number }[] }) {
  const [hover, setHover] = useState<number | null>(null)
  if (days.length === 0) return <div className="empty-card">No daily figures yet.</div>

  const peak = Math.max(...days.map((d) => d.amount), 1)
  const step = niceStep(peak / 3)
  const top = Math.ceil(peak / step) * step
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step)
  const slot = (CW - LEFT) / days.length
  const bar = Math.min(18, slot - 2)
  const y = (amount: number) => TOP + (CH - TOP - BOTTOM) * (1 - Math.max(0, amount) / top)
  const base = y(0)
  const labelEvery = Math.ceil(days.length / 8)
  const shown = hover === null ? null : days[hover]

  return (
    <div className="chart" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${CW} ${CH}`} width="100%" role="img" aria-label="Cost per day">
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={LEFT} x2={CW} y1={y(t)} y2={y(t)} />
            <text className="tick" x={LEFT - 8} y={y(t) + 3.5} textAnchor="end">
              ${t.toLocaleString('en-US')}
            </text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = LEFT + i * slot + (slot - bar) / 2
          const h = Math.max(1, base - y(d.amount))
          const r = Math.min(3, h)
          return (
            <g key={d.day}>
              {/* Rounded at the top, square on the baseline. */}
              <path
                className={`bar ${hover === i ? 'on' : ''}`}
                d={`M${x},${base} v${-(h - r)} q0,${-r} ${r},${-r} h${bar - 2 * r} q${r},0 ${r},${r} v${h - r} z`}
              />
              {i % labelEvery === 0 && (
                <text className="tick" x={x + bar / 2} y={CH - 5} textAnchor="middle">
                  {shortDay(d.day)}
                </text>
              )}
              {/* The whole column is the hover target, not just the bar. */}
              <rect
                className="hit"
                x={LEFT + i * slot}
                y={0}
                width={slot}
                height={CH}
                onMouseEnter={() => setHover(i)}
              />
            </g>
          )
        })}
      </svg>
      {shown && hover !== null && (
        <div className="tip" style={{ left: `${((LEFT + (hover + 0.5) * slot) / CW) * 100}%` }}>
          <b className="num">{usd(shown.amount)}</b>
          {day(shown.day, { weekday: 'short', day: 'numeric', month: 'short' })}
        </div>
      )}
    </div>
  )
}

/** A round number near the given size: 1, 2 or 5 times a power of ten. */
function niceStep(rough: number): number {
  const power = 10 ** Math.floor(Math.log10(Math.max(rough, 0.01)))
  const unit = rough / power
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power
}
