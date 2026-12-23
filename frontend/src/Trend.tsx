import { ArrowUpDown, Download, Layers, Tag, TriangleAlert, X } from 'lucide-react'
import { useState } from 'react'

import { DataTable, Empty, NUM, PageHeader, Section, Stat, Stats, TextButton, TypeTag } from './components'
import { Button } from './components/ui/button'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from './components/ui/table'
import { Tabs, TabsList, TabsTrigger } from './components/ui/tabs'
import type { Actor, Change } from './api'
import { type Filters, niceStep, NO_FILTERS, type TrendDay } from './lib'
import { cn } from './lib/utils'

const RANGES = [7, 30, 90]
const MS_PER_DAY = 86_400_000

const time = (day: string) => Date.parse(`${day}T00:00:00Z`)
const format = (day: string, options: Intl.DateTimeFormatOptions) =>
  new Date(time(day)).toLocaleDateString('en-US', { timeZone: 'UTC', ...options })
const short = (day: string) => format(day, { day: 'numeric', month: 'short' })
const long = (day: string) => format(day, { weekday: 'short', day: 'numeric', month: 'short' })
/** A change with its sign: "+3", "−2", "0". */
const signed = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toLocaleString()}`
const since = (n: number, day: string) =>
  n === 0 ? `no change since ${short(day)}` : `${signed(n)} since ${short(day)}`

/** The last `range` days that were recorded, ending at the newest. */
function last(days: TrendDay[], range: number): TrendDay[] {
  const newest = days.at(-1)
  if (!newest) return []
  const from = time(newest.day) - (range - 1) * MS_PER_DAY
  return days.filter((d) => time(d.day) >= from)
}

interface Measure {
  key: string
  label: string
  value: (d: TrendDay) => number
}

const MEASURES: Measure[] = [
  { key: 'resources', label: 'Resources', value: (d) => d.resources },
  { key: 'untagged', label: 'Not tagged', value: (d) => d.untagged },
  { key: 'attention', label: 'Need attention', value: (d) => d.attention },
]

function RangeSwitch({ range, onRange }: { range: number; onRange: (r: number) => void }) {
  return (
    <Tabs value={String(range)} onValueChange={(r) => onRange(Number(r))}>
      <TabsList aria-label="Days shown">
        {RANGES.map((r) => (
          <TabsTrigger key={r} value={String(r)} className="px-3 font-mono text-label">
            {r} days
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  )
}

function Waiting({ days }: { days: TrendDay[] }) {
  return (
    <Empty>
      {days.length
        ? `History started on ${short(days[0].day)}. The lines show once there are two days to compare.`
        : 'No history yet. One day is recorded after each refresh.'}
    </Empty>
  )
}

// ---- on the Overview

interface TrendProps {
  days: TrendDay[] // oldest first
  onHistory: () => void
}

/** The three counts as small lines, on the Overview. The History page has the detail. */
export function Trend({ days, onHistory }: TrendProps) {
  const [range, setRange] = useState(30)
  const [hover, setHover] = useState<number | null>(null)
  const shown = last(days, range)
  const at = hover !== null && hover < shown.length ? hover : null
  const pick = (r: number) => {
    setRange(r)
    setHover(null)
  }

  return (
    <Section
      title="Trend"
      className="mb-6"
      action={
        <span className="flex items-center gap-4">
          <TextButton className="text-s-400" onClick={onHistory}>
            Full history
          </TextButton>
          <RangeSwitch range={range} onRange={pick} />
        </span>
      }
    >
      {shown.length < 2 ? (
        <Waiting days={days} />
      ) : (
        <div className="grid divide-y md:grid-cols-3 md:divide-x md:divide-y-0">
          {MEASURES.map((m) => (
            <SmallChart key={m.key} label={m.label} days={shown} value={m.value} hover={at} onHover={setHover} />
          ))}
        </div>
      )}
    </Section>
  )
}

const SW = 320
const SH = 112
const SLEFT = 34 // room for the scale's two figures
const SRIGHT = 8
const STOP = 10
const SBOTTOM = 20
const TICK = 'fill-muted-foreground font-mono text-[10px]'

interface SmallChartProps {
  label: string
  days: TrendDay[]
  value: (d: TrendDay) => number
  hover: number | null
  onHover: (i: number | null) => void
}

/** One count as a line. The scale runs from the lowest day to the highest, so a change of a few resources in
    several hundred still shows; the two figures on the left say what that scale is. The three charts share
    one pointer: pointing at a day reads all three. */
function SmallChart({ label, days, value, hover, onHover }: SmallChartProps) {
  const values = days.map(value)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const x = scaleX(days, SLEFT, SW - SRIGHT)
  const y = (v: number) =>
    high === low ? (STOP + SH - SBOTTOM) / 2 : STOP + (1 - (v - low) / (high - low)) * (SH - STOP - SBOTTOM)
  const shown = hover ?? days.length - 1

  return (
    <div className="px-5 pt-4 pb-3">
      <div className="text-label text-muted-foreground">{label}</div>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="font-mono text-[22px] leading-7 font-medium tabular-nums">
          {values[shown].toLocaleString()}
        </span>
        <span className="text-xs-400 text-muted-foreground">
          {hover !== null ? long(days[shown].day) : since(values.at(-1)! - values[0], days[0].day)}
        </span>
      </div>
      <svg
        className="mt-2 block"
        viewBox={`0 0 ${SW} ${SH}`}
        width="100%"
        role="img"
        aria-label={describe(label, days, values)}
        onMouseLeave={() => onHover(null)}
        onMouseMove={(e) => onHover(nearest(e, days.length, x, SW))}
      >
        {(high === low ? [high] : [high, low]).map((v) => (
          <g key={v}>
            <line className="stroke-border" x1={SLEFT} x2={SW - SRIGHT} y1={y(v)} y2={y(v)} />
            <text className={TICK} x={SLEFT - 8} y={y(v) + 3.5} textAnchor="end">
              {v.toLocaleString()}
            </text>
          </g>
        ))}
        <text className={TICK} x={SLEFT} y={SH - 4}>
          {short(days[0].day)}
        </text>
        <text className={TICK} x={SW - SRIGHT} y={SH - 4} textAnchor="end">
          {short(days.at(-1)!.day)}
        </text>
        {hover !== null && (
          <line className="stroke-border-strong" x1={x(hover)} x2={x(hover)} y1={STOP - 4} y2={SH - SBOTTOM + 4} />
        )}
        <path className="fill-none stroke-chart-1" strokeWidth="2" strokeLinejoin="round" d={line(values, x, y)} />
        <circle className="fill-chart-1 stroke-card" strokeWidth="2" cx={x(shown)} cy={y(values[shown])} r="4" />
        <rect className="fill-transparent" width={SW} height={SH} />
      </svg>
    </div>
  )
}

// ---- shared by both charts

/** Where a day sits across the chart: by date, not by position, so a day nothing was recorded on leaves its
    width empty. */
function scaleX(days: TrendDay[], left: number, right: number) {
  const first = time(days[0].day)
  const span = Math.max(1, time(days.at(-1)!.day) - first)
  return (i: number) => left + ((time(days[i].day) - first) / span) * (right - left)
}

const line = (values: number[], x: (i: number) => number, y: (v: number) => number) =>
  values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')

/** The day nearest the pointer. */
function nearest(e: React.MouseEvent<SVGSVGElement>, count: number, x: (i: number) => number, width: number) {
  const box = e.currentTarget.getBoundingClientRect()
  const px = ((e.clientX - box.left) / box.width) * width
  let best = 0
  for (let i = 1; i < count; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i
  return best
}

const describe = (label: string, days: TrendDay[], values: number[]) =>
  `${label} per day, ${short(days[0].day)} to ${short(days.at(-1)!.day)}: from ${values[0]} to ${values.at(-1)}, ` +
  `lowest ${Math.min(...values)}, highest ${Math.max(...values)}`

// ---- who made a change

const SERVICES: Record<string, string> = {
  'autoscaling.amazonaws.com': 'EC2 Auto Scaling',
  'ecs.application-autoscaling.amazonaws.com': 'Application Auto Scaling',
  'cloudformation.amazonaws.com': 'CloudFormation',
  'elasticbeanstalk.amazonaws.com': 'Elastic Beanstalk',
}
const KIND: Record<Actor['kind'], string> = {
  person: 'Person',
  user: 'IAM user',
  root: 'Root user',
  role: 'Role',
  service: 'AWS service',
}
const UNKNOWN = '__unknown'
const WAITING = '__waiting'

/** The name to show for whoever made a change. */
function actorName(a: Actor): string {
  if (a.kind === 'service') return SERVICES[a.name] ?? a.name.replace(/\.amazonaws\.com$/, '')
  if (a.kind === 'root') return 'Root user'
  return a.name
}

/** Who made a change, or why that is not known: CloudTrail can take a quarter of an hour to show an event, so a
    change from today or yesterday may still be looked up. */
function author(c: Change, day: string, newest: string): { key: string; label: string; actor: Actor | null } {
  if (c.by) return { key: `${c.by.kind}:${c.by.name}`, label: actorName(c.by), actor: c.by }
  const recent = time(newest) - time(day) <= MS_PER_DAY
  return !c.looked_up && recent
    ? { key: WAITING, label: 'Looking up', actor: null }
    : { key: UNKNOWN, label: 'Unknown', actor: null }
}

const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
const moment = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

interface Author {
  key: string
  label: string
  actor: Actor | null
  added: number
  removed: number
  last: string // the newest day with a change of theirs
}

/** Everyone who added or removed something in the days given, most changes first. */
function authors(changes: { day: string; added: Change[]; removed: Change[] }[], newest: string): Author[] {
  const out = new Map<string, Author>()
  for (const d of changes)
    for (const [list, side] of [
      [d.added, 'added'],
      [d.removed, 'removed'],
    ] as const)
      for (const c of list) {
        const who = author(c, d.day, newest)
        const row = out.get(who.key) ?? { ...who, added: 0, removed: 0, last: d.day }
        row[side] += 1
        if (d.day > row.last) row.last = d.day
        out.set(who.key, row)
      }
  // Known people and roles first; "Looking up" and "Unknown" at the end.
  const rank = (a: Author) => (a.actor ? 0 : a.key === WAITING ? 1 : 2)
  return [...out.values()].sort(
    (a, b) => rank(a) - rank(b) || b.added + b.removed - (a.added + a.removed) || a.label.localeCompare(b.label),
  )
}

// ---- the History page

interface HistoryProps {
  days: TrendDay[] // oldest first
  tag: string
  /** Resource ids that can be opened: what went away since cannot. */
  present: Set<string>
  onOpen: (id: string) => void
  onFilter: (f: Filters) => void
}

const CHANGES_SHOWN = 8
const NAMES_SHOWN = 8

/** How the accounts changed day by day: the three counts, each type on its own, and what was added or removed. */
export function HistoryPage({ days, tag, present, onOpen, onFilter }: HistoryProps) {
  const [range, setRange] = useState(30)
  const [measure, setMeasure] = useState(MEASURES[0].key)
  const [hover, setHover] = useState<number | null>(null)
  const [all, setAll] = useState(false)
  const [person, setPerson] = useState<string | null>(null) // Author.key: only their changes are listed

  const shown = last(days, range)
  const header = (
    <PageHeader title="History">
      How your accounts changed day by day. One day is recorded after each refresh and kept for 90 days.
    </PageHeader>
  )
  if (shown.length < 2)
    return (
      <>
        {header}
        <Section title="Per day">
          <Waiting days={days} />
        </Section>
      </>
    )

  const first = shown[0]
  const newest = shown.at(-1)!
  const m = MEASURES.find((x) => x.key === measure)!
  const at = hover !== null && hover < shown.length ? hover : null
  // The first day shown is where the lines start: what changed on it happened before them.
  const changes = shown
    .map((d, i) => ({ ...d, i }))
    .slice(1)
    .filter((d) => d.added.length || d.removed.length)
    .reverse()
  const added = changes.reduce((n, d) => n + d.added.length, 0)
  const removed = changes.reduce((n, d) => n + d.removed.length, 0)
  const who = authors(changes, newest.day)
  const chosen = who.find((a) => a.key === person) ?? null
  const mine = (c: Change, day: string) => !chosen || author(c, day, newest.day).key === chosen.key
  const listed = changes
    .map((d) => ({
      ...d,
      added: d.added.filter((c) => mine(c, d.day)),
      removed: d.removed.filter((c) => mine(c, d.day)),
    }))
    .filter((d) => d.added.length || d.removed.length)
  const types = [...new Set(shown.flatMap((d) => Object.keys(d.by_type)))]
    .map((type) => ({ type, values: shown.map((d) => d.by_type[type] ?? 0) }))
    .sort((a, b) => b.values.at(-1)! - a.values.at(-1)! || a.type.localeCompare(b.type))
  const untagged = newest.untagged - first.untagged
  const attention = newest.attention - first.attention
  const pick = (r: number) => {
    setRange(r)
    setHover(null)
    setAll(false)
    setPerson(null)
  }

  return (
    <>
      {header}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <RangeSwitch range={range} onRange={pick} />
        <span className="text-s-400 text-muted-foreground">
          {long(first.day)} to {long(newest.day)}
          {shown.length < range && ` · ${shown.length} days recorded so far`}
        </span>
        <Button variant="outline" size="sm" className="ml-auto" onClick={() => download(shown, types, newest.day)}>
          <Download aria-hidden="true" />
          Export CSV
        </Button>
      </div>

      <Stats>
        <Stat
          label="Resources"
          value={newest.resources.toLocaleString()}
          sub={since(newest.resources - first.resources, first.day)}
          icon={Layers}
        />
        <Stat
          label="Not tagged"
          value={newest.untagged.toLocaleString()}
          sub={since(untagged, first.day)}
          icon={Tag}
          tone={untagged > 0 ? 'warn' : untagged < 0 || newest.untagged === 0 ? 'ok' : undefined}
        />
        <Stat
          label="Need attention"
          value={newest.attention.toLocaleString()}
          sub={since(attention, first.day)}
          icon={TriangleAlert}
          tone={attention > 0 ? 'warn' : attention < 0 || newest.attention === 0 ? 'ok' : undefined}
        />
        <Stat
          label="Added / removed"
          value={`+${added.toLocaleString()} / −${removed.toLocaleString()}`}
          sub={changes.length ? `on ${changes.length} ${changes.length === 1 ? 'day' : 'days'}` : 'no changes'}
          icon={ArrowUpDown}
        />
      </Stats>

      <Section
        title="Per day"
        className="mb-4"
        action={
          <Tabs value={measure} onValueChange={setMeasure}>
            <TabsList aria-label="What to show">
              {MEASURES.map((x) => (
                <TabsTrigger key={x.key} value={x.key} className="px-3 font-mono text-label">
                  {x.label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        }
      >
        <BigChart measure={m} days={shown} hover={at} onHover={setHover} />
        <p className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t px-5 py-2.5 text-xs-400 text-muted-foreground">
          <span className="inline-flex items-center gap-2">
            <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
              <circle className="fill-card stroke-chart-1" strokeWidth="2" cx="5" cy="5" r="3.5" />
            </svg>
            A day something was added or removed
          </span>
          <span>
            One point per day, in UTC. "Not tagged" counts resources with no "{tag}" tag; "Need attention" counts what
            was down or degraded.
          </span>
        </p>
      </Section>

      <Section title="By type" count={types.length} hint="Click a row to see its resources" className="mb-4">
        <DataTable>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Type</TableHead>
              <TableHead className="text-right">{short(first.day)}</TableHead>
              <TableHead className="text-right">{short(newest.day)}</TableHead>
              <TableHead className="text-right">Change</TableHead>
              <TableHead className="text-right">Lowest</TableHead>
              <TableHead className="text-right">Highest</TableHead>
              <TableHead className="w-1/4">Trend</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {types.map((t) => {
              const change = t.values.at(-1)! - t.values[0]
              return (
                <TableRow
                  key={t.type}
                  className="cursor-pointer"
                  onClick={() => onFilter({ ...NO_FILTERS, type: t.type })}
                >
                  <TableCell>
                    <TypeTag type={t.type} />
                  </TableCell>
                  <TableCell className={cn(NUM, 'text-muted-foreground')}>{t.values[0].toLocaleString()}</TableCell>
                  <TableCell className={NUM}>{t.values.at(-1)!.toLocaleString()}</TableCell>
                  <TableCell className={cn(NUM, change === 0 && 'text-muted-foreground')}>{signed(change)}</TableCell>
                  <TableCell className={cn(NUM, 'text-muted-foreground')}>
                    {Math.min(...t.values).toLocaleString()}
                  </TableCell>
                  <TableCell className={cn(NUM, 'text-muted-foreground')}>
                    {Math.max(...t.values).toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <Spark days={shown} values={t.values} label={t.type} />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </DataTable>
      </Section>

      {who.length > 0 && (
        <Section
          title="Who made changes"
          count={who.filter((a) => a.actor).length}
          hint="Click a row to list only their changes"
          className="mb-4"
        >
          <DataTable>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Who</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead className="text-right">Added</TableHead>
                <TableHead className="text-right">Removed</TableHead>
                <TableHead className="text-right">Last change</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {who.map((a) => (
                <TableRow
                  key={a.key}
                  className={cn('cursor-pointer', person === a.key && 'bg-surface')}
                  aria-selected={person === a.key}
                  onClick={() => {
                    setPerson(person === a.key ? null : a.key)
                    setAll(false)
                  }}
                >
                  <TableCell className={cn('text-s-500', !a.actor && 'text-muted-foreground')}>{a.label}</TableCell>
                  <TableCell className="text-muted-foreground">
                    {a.actor ? KIND[a.actor.kind] + (a.actor.via ? ` · ${a.actor.via}` : '') : '-'}
                  </TableCell>
                  <TableCell className={cn(NUM, !a.added && 'text-muted-foreground')}>{a.added ? `+${a.added}` : '0'}</TableCell>
                  <TableCell className={cn(NUM, !a.removed && 'text-muted-foreground')}>{a.removed ? `−${a.removed}` : '0'}</TableCell>
                  <TableCell className={cn(NUM, 'text-muted-foreground')}>{short(a.last)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </DataTable>
          <p className="border-t px-5 py-2.5 text-xs-400 text-muted-foreground">
            From CloudTrail. A change made by a deploy pipeline shows the pipeline's role; a person is named when they
            signed in through single sign-on. "Looking up" means CloudTrail has not shown the event yet, which can take
            a quarter of an hour.
          </p>
        </Section>
      )}

      <Section
        title="Added and removed"
        count={listed.length}
        hint={listed.length ? 'Point at a day to find it on the chart' : undefined}
        action={
          chosen && (
            <Button variant="outline" size="sm" onClick={() => setPerson(null)}>
              {chosen.label}
              <X aria-hidden="true" />
            </Button>
          )
        }
      >
        {listed.length === 0 && <Empty>Nothing was added or removed in these {shown.length} days.</Empty>}
        <ul>
          {(all ? listed : listed.slice(0, CHANGES_SHOWN)).map((d) => (
            <li
              key={d.day}
              className={cn(
                'flex items-baseline gap-4 border-b px-5 py-3 text-s-400 transition-colors duration-(--duration-fast) last:border-b-0',
                at === d.i && 'bg-surface',
              )}
              onMouseEnter={() => setHover(d.i)}
              onMouseLeave={() => setHover(null)}
            >
              <span className="w-28 shrink-0 text-muted-foreground">{long(d.day)}</span>
              <div className="min-w-0 flex-1 space-y-2">
                <Changed
                  sign="+"
                  what="added"
                  list={d.added}
                  day={d.day}
                  newest={newest.day}
                  present={present}
                  onOpen={onOpen}
                />
                <Changed
                  sign="−"
                  what="removed"
                  list={d.removed}
                  day={d.day}
                  newest={newest.day}
                  present={present}
                  onOpen={onOpen}
                />
              </div>
            </li>
          ))}
        </ul>
        {listed.length > CHANGES_SHOWN && (
          <div className="border-t px-5 py-3 text-s-400">
            <TextButton onClick={() => setAll(!all)}>
              {all ? 'Show fewer' : `Show all ${listed.length} days`}
            </TextButton>
          </div>
        )}
      </Section>
    </>
  )
}

interface ChangedProps {
  sign: string
  what: string
  list: Change[]
  day: string
  newest: string // the newest day recorded: a change from it or the day before may still be looked up
  present: Set<string>
  onOpen: (id: string) => void
}

/** One side of a day, one line per author: how many, by whom and when, then the names. A name still in the
    snapshot opens its details. */
function Changed({ sign, what, list, day, newest, present, onOpen }: ChangedProps) {
  if (list.length === 0) return null
  const groups = new Map<string, { who: ReturnType<typeof author>; list: Change[] }>()
  for (const c of list) {
    const who = author(c, day, newest)
    groups.set(who.key, { who, list: [...(groups.get(who.key)?.list ?? []), c] })
  }
  return (
    <>
      {[...groups.values()].map(({ who, list: theirs }) => (
        <ChangedBy key={who.key} sign={sign} what={what} list={theirs} who={who} present={present} onOpen={onOpen} />
      ))}
    </>
  )
}

interface ChangedByProps {
  sign: string
  what: string
  list: Change[]
  who: ReturnType<typeof author>
  present: Set<string>
  onOpen: (id: string) => void
}

function ChangedBy({ sign, what, list, who, present, onOpen }: ChangedByProps) {
  const [all, setAll] = useState(false)
  const times = [...new Set(list.flatMap((c) => (c.by ? [clock(c.by.at)] : [])))]
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <span className="w-24 shrink-0 font-mono tabular-nums">
        {sign}
        {list.length} {what}
      </span>
      <span
        className={cn('inline-flex items-center gap-1.5', who.actor ? 'text-foreground' : 'text-muted-foreground')}
        title={
          who.actor
            ? `${KIND[who.actor.kind]}${who.actor.via ? ` (${who.actor.via})` : ''} · ${who.actor.event} · ${moment(who.actor.at)}`
            : who.key === WAITING
              ? 'CloudTrail has not shown this event yet. It is looked up again on every refresh.'
              : 'CloudTrail had no event for this change.'
        }
      >
        <span className="text-muted-foreground">by</span>
        <span className="text-s-500">{who.label}</span>
        {times.length === 1 && <span className="font-mono text-xs-400 text-muted-foreground">{times[0]}</span>}
      </span>
      {(all ? list : list.slice(0, NAMES_SHOWN)).map((c) => (
        <span key={c.id} className="inline-flex min-w-0 items-center gap-1.5">
          <TypeTag type={c.type} />
          {present.has(c.id) ? (
            <TextButton className="truncate" onClick={() => onOpen(c.id)}>
              {c.name}
            </TextButton>
          ) : (
            <span className="truncate">{c.name}</span>
          )}
        </span>
      ))}
      {list.length > NAMES_SHOWN && (
        <TextButton onClick={() => setAll(!all)}>{all ? 'fewer' : `and ${list.length - NAMES_SHOWN} more`}</TextButton>
      )}
    </div>
  )
}

const BW = 960
const BH = 280
const BLEFT = 48
const BRIGHT = 16
const BTOP = 16
const BBOTTOM = 30
const DATES = 6 // dates named under the chart, at most

interface BigChartProps {
  measure: Measure
  days: TrendDay[]
  hover: number | null
  onHover: (i: number | null) => void
}

/** One count per day, large. The scale is fitted to the days shown and does not start at zero, so a few
    resources in several hundred still show; the figures on the left say what it is. A ring marks a day
    something was added or removed. Pointing at a day shows its figure and what changed on it. */
function BigChart({ measure, days, hover, onHover }: BigChartProps) {
  const values = days.map(measure.value)
  const step = Math.max(1, niceStep((Math.max(...values) - Math.min(...values)) / 4))
  const low = Math.floor(Math.min(...values) / step) * step
  const high = Math.max(low + step, Math.ceil(Math.max(...values) / step) * step)
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => low + i * step)
  const x = scaleX(days, BLEFT, BW - BRIGHT)
  const y = (v: number) => BTOP + (1 - (v - low) / (high - low)) * (BH - BTOP - BBOTTOM)
  const base = y(low)
  const path = line(values, x, y)
  const every = Math.ceil(days.length / DATES)
  // Counted back from the newest day, so the newest is always named.
  const named = days.map((_, i) => i).filter((i) => (days.length - 1 - i) % every === 0)
  const shown = hover === null ? null : days[hover]
  const before = hover ? values[hover] - values[hover - 1] : null

  return (
    <div className="relative px-5 pt-5 pb-3">
      <svg
        className="block"
        viewBox={`0 0 ${BW} ${BH}`}
        width="100%"
        role="img"
        aria-label={describe(measure.label, days, values)}
        onMouseLeave={() => onHover(null)}
        onMouseMove={(e) => onHover(nearest(e, days.length, x, BW))}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line className="stroke-border" x1={BLEFT} x2={BW - BRIGHT} y1={y(t)} y2={y(t)} />
            <text className={TICK} x={BLEFT - 10} y={y(t) + 3.5} textAnchor="end">
              {t.toLocaleString()}
            </text>
          </g>
        ))}
        {named.map((i) => (
          <text
            key={i}
            className={TICK}
            x={x(i)}
            y={BH - 8}
            textAnchor={i === days.length - 1 ? 'end' : i === 0 ? 'start' : 'middle'}
          >
            {short(days[i].day)}
          </text>
        ))}
        <path
          className="fill-chart-1 opacity-10"
          d={`${path}L${x(days.length - 1).toFixed(1)} ${base}L${x(0)} ${base}Z`}
        />
        {hover !== null && <line className="stroke-border-strong" x1={x(hover)} x2={x(hover)} y1={BTOP} y2={base} />}
        <path className="fill-none stroke-chart-1" strokeWidth="2" strokeLinejoin="round" d={path} />
        {days.map(
          (d, i) =>
            i > 0 &&
            (d.added.length > 0 || d.removed.length > 0) && (
              <circle
                key={d.day}
                className="fill-card stroke-chart-1"
                strokeWidth="2"
                cx={x(i)}
                cy={y(values[i])}
                r="3.5"
              />
            ),
        )}
        {hover !== null && (
          <circle className="fill-chart-1 stroke-card" strokeWidth="2" cx={x(hover)} cy={y(values[hover])} r="5" />
        )}
        <rect className="fill-transparent" width={BW} height={BH} />
      </svg>
      {shown && hover !== null && (
        <div
          className="pointer-events-none absolute top-3 z-10 -translate-x-1/2 rounded border bg-popover px-3 py-2 text-xs-400 whitespace-nowrap text-muted-foreground shadow-sh1"
          // Kept clear of the card's edges, where half of it would be cut off.
          style={{ left: `${Math.min(88, Math.max(12, (x(hover) / BW) * 100))}%` }}
        >
          <span className="block">{long(shown.day)}</span>
          <span className="block font-mono text-s-600 text-foreground tabular-nums">
            {values[hover].toLocaleString()} {measure.label.toLowerCase()}
          </span>
          {before !== null && (
            <span className="block">
              {before === 0 ? 'Same as the day before' : `${signed(before)} from the day before`}
            </span>
          )}
          {hover > 0 && (shown.added.length > 0 || shown.removed.length > 0) && (
            <span className="block">
              {shown.added.length} added, {shown.removed.length} removed
            </span>
          )}
        </div>
      )}
    </div>
  )
}

const PW = 160
const PH = 28
const PPAD = 3 // room for the line's own thickness at the top and bottom

/** One type's count as a small line beside its figures, on its own scale. */
function Spark({ days, values, label }: { days: TrendDay[]; values: number[]; label: string }) {
  const low = Math.min(...values)
  const high = Math.max(...values)
  const x = scaleX(days, PPAD, PW - PPAD)
  const y = (v: number) => (high === low ? PH / 2 : PPAD + (1 - (v - low) / (high - low)) * (PH - 2 * PPAD))
  return (
    <svg width={PW} height={PH} viewBox={`0 0 ${PW} ${PH}`} role="img" aria-label={describe(label, days, values)}>
      <path
        className={cn('fill-none', high === low ? 'stroke-border-strong' : 'stroke-chart-1')}
        strokeWidth="1.5"
        strokeLinejoin="round"
        d={line(values, x, y)}
      />
      <circle className="fill-chart-1" cx={x(values.length - 1)} cy={y(values.at(-1)!)} r="2.5" />
    </svg>
  )
}

/** The days shown as a CSV file: one row per day, one column per count and per type. */
function download(days: TrendDay[], types: { type: string }[], newest: string) {
  const cell = (text: string) => `"${text.replace(/"/g, '""')}"`
  const names = (list: Change[], day: string) =>
    cell(list.map((c) => `${c.type} ${c.name} (by ${author(c, day, newest).label})`).join('; '))
  const head = ['day', 'resources', 'not_tagged', 'need_attention', ...types.map((t) => t.type), 'added', 'removed']
  const rows = days.map((d) =>
    [
      d.day,
      d.resources,
      d.untagged,
      d.attention,
      ...types.map((t) => d.by_type[t.type] ?? 0),
      names(d.added, d.day),
      names(d.removed, d.day),
    ].join(','),
  )
  const url = URL.createObjectURL(new Blob([[head.join(','), ...rows].join('\n') + '\n'], { type: 'text/csv' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `infraglance-history-${days[0].day}-to-${days.at(-1)!.day}.csv`
  link.click()
  URL.revokeObjectURL(url)
}
