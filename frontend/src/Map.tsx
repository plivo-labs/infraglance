import { Search, TriangleAlert } from 'lucide-react'
import { Fragment, useState } from 'react'

import type { Connection, Health, Resource, Snapshot } from './api'
import { Empty, PageHeader, Section, Status, StatusDot, TextButton, TypeTag } from './components'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { Input } from './components/ui/input'
import { HEALTH, search, severalAccounts } from './lib'
import { cn } from './lib/utils'

interface Props {
  snapshot: Snapshot
  selected: string | null
  onSelect: (id: string | null) => void
  onOpen: (id: string) => void
  onInventory: () => void
}

const ENTRY = new Set(['alb', 'nlb', 'gwlb'])
const COMPUTE = new Set(['ecs', 'ec2', 'lambda'])
const LEGEND: Health[] = ['ok', 'warn', 'bad', 'off']
const TROUBLE: Health[] = ['bad', 'warn']
// The bar down a node's left edge, by health.
const BAR: Record<Health, string> = {
  ok: 'fill-status-success',
  warn: 'fill-status-warning',
  bad: 'fill-status-danger',
  off: 'fill-status-neutral',
}

/** Where a resource sits in the flow of traffic: 0 entry, 1 compute, 2 data and queues. */
const tier = (r: Resource) => (ENTRY.has(r.type) ? 0 : COMPUTE.has(r.type) ? 1 : 2)
const cut = (text: string, max: number) => (text.length > max ? `${text.slice(0, Math.max(1, max - 1))}…` : text)

/** One drawing: the resources of one account and region, or everything when links cross between them. */
interface Area {
  key: string
  title: string
  resources: Resource[]
  connections: Connection[]
}

/** Links almost never leave a region, so each account and region gets a drawing of its own: shorter, and the
 *  lines of one never cross the other's. If any link does cross, everything stays on one drawing. */
function areas(resources: Resource[], connections: Connection[]): Area[] {
  const byId = new Map(resources.map((r) => [r.id, r]))
  const several = severalAccounts(resources)
  const where = (r: Resource) => (several ? `${r.account} / ${r.region}` : r.region)
  const split = connections.every((c) => where(byId.get(c.source)!) === where(byId.get(c.target)!))
  if (!split) return [{ key: 'all', title: '', resources, connections }]
  const titles = [...new Set(resources.map(where))].sort((a, b) => a.localeCompare(b))
  return titles.map((title) => ({
    key: title,
    title,
    resources: resources.filter((r) => where(r) === title),
    connections: connections.filter((c) => where(byId.get(c.source)!) === title),
  }))
}

export function InfraMap({ snapshot, selected, onSelect, onOpen, onInventory }: Props) {
  const [q, setQ] = useState('')
  const [onlyTrouble, setOnlyTrouble] = useState(false)
  const [hover, setHover] = useState<string | null>(null)

  const linkedIds = new Set(snapshot.connections.flatMap((c) => [c.source, c.target]))
  const linked = snapshot.resources.filter((r) => linkedIds.has(r.id))
  const troubled = linked.filter((r) => TROUBLE.includes(r.health))

  // "Only issues" keeps what is not healthy and whatever it is directly linked to, and redraws just that.
  const keep = new Set(troubled.map((r) => r.id))
  const connections = onlyTrouble
    ? snapshot.connections.filter((c) => keep.has(c.source) || keep.has(c.target))
    : snapshot.connections
  const shownIds = new Set(connections.flatMap((c) => [c.source, c.target]))
  const shown = onlyTrouble ? linked.filter((r) => shownIds.has(r.id)) : linked
  const drawn = areas(shown, connections)

  const current = (selected && shown.find((r) => r.id === selected)) || null
  const sel = current?.id ?? null
  // A selection holds; without one, whatever the pointer is over is traced.
  const focus = sel ?? (hover && shownIds.has(hover) ? hover : null)
  const mine = focus ? connections.filter((c) => c.source === focus || c.target === focus) : []
  const neighbours = new Set(mine.flatMap((c) => [c.source, c.target]))
  const found = q.trim() ? new Set(shown.filter((r) => search(r, q.trim())).map((r) => r.id)) : null
  const unlinked = snapshot.resources.length - linked.length

  if (linked.length === 0) {
    return (
      <>
        <PageHeader title="Map">How resources connect. Click one to trace its links.</PageHeader>
        <Card className="py-0">
          <Empty>No connections were found between the collected resources.</Empty>
        </Card>
      </>
    )
  }

  return (
    <>
      <PageHeader title="Map">How resources connect. Click one to trace its links.</PageHeader>

      <Section
        title={`${linked.length} connected resources`}
        count={snapshot.connections.length}
        action={
          <span className="flex items-center gap-2">
            <span className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="h-8 w-56 pl-8"
                placeholder="Find on the map"
                aria-label="Find on the map"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </span>
            <Button
              size="sm"
              variant={onlyTrouble ? 'default' : 'outline'}
              aria-pressed={onlyTrouble}
              disabled={troubled.length === 0}
              onClick={() => setOnlyTrouble(!onlyTrouble)}
            >
              <TriangleAlert />
              Only issues
              <span className="tabular-nums opacity-60">{troubled.length}</span>
            </Button>
          </span>
        }
      >
        {/* What is selected, and the way into its details. It stays in view while the map scrolls under it. */}
        <div className="sticky top-14 z-20 flex min-h-13 flex-wrap items-center gap-x-3 gap-y-2 border-b bg-card px-5 py-2.5">
          {current ? (
            <>
              <StatusDot health={current.health} />
              <span className="text-s-600 wrap-anywhere">{current.name}</span>
              <TypeTag type={current.type} />
              <Status health={current.health} />
              <span className="text-s-400 text-ink-muted">{current.status}</span>
              <span className="text-xs-400 text-muted-foreground">
                {mine.length} {mine.length === 1 ? 'connection' : 'connections'} highlighted
              </span>
              <span className="ml-auto flex items-center gap-2">
                <Button size="sm" onClick={() => onOpen(current.id)}>
                  Open details
                </Button>
                <Button size="sm" variant="outline" onClick={() => onSelect(null)}>
                  Show all links
                </Button>
              </span>
            </>
          ) : (
            <span className="text-s-400 text-ink-muted">
              {found
                ? `${found.size} of ${shown.length} match "${q.trim()}".`
                : 'Point at a resource to see what it is linked to. Click to keep it selected, double-click to open its details.'}
            </span>
          )}
        </div>

        {shown.length === 0 && <Empty>Nothing on the map has an issue.</Empty>}

        {drawn.map((area) => (
          <Fragment key={area.key}>
            {drawn.length > 1 && (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b bg-surface px-5 py-2.5">
                <span className="text-label text-foreground">{area.title}</span>
                <span className="text-xs-400 text-muted-foreground">
                  {area.resources.length} resources, {area.connections.length} links
                </span>
                {TROUBLE.map((h) => {
                  const n = area.resources.filter((r) => r.health === h).length
                  return (
                    n > 0 && (
                      <span key={h} className="flex items-center gap-1.5 text-xs-500">
                        <StatusDot health={h} />
                        {n} {HEALTH[h].label.toLowerCase()}
                      </span>
                    )
                  )
                })}
              </div>
            )}
            <div className={cn('overflow-x-auto p-5', drawn.length > 1 && 'border-b')}>
              <Drawing
                area={area}
                look={{ sel, focus, neighbours, found }}
                act={{ onHover: setHover, onSelect, onOpen }}
              />
            </div>
          </Fragment>
        ))}

        <div
          className={cn(
            'flex flex-wrap items-center gap-x-5 gap-y-2 px-5 py-3 text-xs-400 text-muted-foreground',
            drawn.length <= 1 && 'border-t',
          )}
        >
          <span className="flex items-center gap-2">
            <svg width="26" height="6" aria-hidden="true">
              <path d="M0 3h26" className="stroke-border-strong" strokeWidth={1.25} />
            </svg>
            Set up in AWS
          </span>
          <span className="flex items-center gap-2">
            <svg width="26" height="6" aria-hidden="true">
              <path d="M0 3h26" className="stroke-border-strong [stroke-dasharray:4_3]" strokeWidth={1.25} />
            </svg>
            Allowed to connect (inferred)
          </span>
          <span className="flex items-center gap-2">
            <span className="font-mono text-[10px] text-brand-text">+1</span>
            More links, shown when you point at it
          </span>
          {LEGEND.map((h) => (
            <span key={h} className="flex items-center gap-2">
              <StatusDot health={h} />
              {HEALTH[h].label}
            </span>
          ))}
          {unlinked > 0 && (
            <span className="ml-auto">
              {unlinked} resources have no known connections and are not drawn.{' '}
              <TextButton onClick={onInventory}>See them in Inventory</TextButton>
            </span>
          )}
        </div>
      </Section>
    </>
  )
}

/** How the page looks at a resource: selected, in focus, linked to the focus, or matched by the search. */
interface Look {
  sel: string | null
  focus: string | null // the selection, or else what the pointer is over
  neighbours: Set<string>
  found: Set<string> | null // what the search matches; null when nothing is searched for
}
interface Act {
  onHover: (id: string | null) => void
  onSelect: (id: string | null) => void
  onOpen: (id: string) => void
}

// The drawing is 1200 units wide and scales with the page, so these are units, not pixels.
const VIEW = 1200
const COLS = 5 // nodes across the page
const BASE = VIEW / COLS
const H = 44 // node height: a name and, under it, the status line
const VGAP = 10 // between nodes in a column
const DROP = 30 // from the bottom of a tree's head to its first row
const ROWGAP = 34 // between one row of trees and the next
const R = 6 // corner of a link where it turns

interface Box {
  resource: Resource
  x: number
  y: number
  w: number
}
interface Wire {
  c: Connection
  d: string
}
/** A tree: one resource on top, and under it, in columns, what it links to. */
interface Tree {
  head: Resource
  members: { resource: Resource; c: Connection }[]
  cols: number
  rows: number
}

/** Every resource is drawn once. A load balancer heads a tree of what it routes to; a resource behind two
 *  load balancers hangs under the bigger one, and its other link is kept aside to be drawn when asked for.
 *  The trees are then packed left to right, top to bottom, so the page is filled, not one long column. */
function plan(area: Area) {
  const byId = new Map(area.resources.map((r) => [r.id, r]))
  const links = (id: string) => area.connections.filter((c) => c.source === id || c.target === id)
  const other = (c: Connection, id: string) => byId.get(c.source === id ? c.target : c.source)!
  const byName = (a: Resource, b: Resource) => a.name.localeCompare(b.name)

  // Heads, in the order they get to claim members: entry points (the busiest first), then data stores that
  // compute reaches, then whatever is left that starts a link (a queue with a dead-letter queue).
  const reach = (r: Resource) => links(r.id).length
  const order = [...area.resources].sort(
    (a, b) =>
      Number(tier(a) !== 0) - Number(tier(b) !== 0) ||
      (tier(a) === 0 ? reach(b) - reach(a) : 0) ||
      Number(!links(a.id).some((c) => c.target === a.id && tier(other(c, a.id)) === 1)) -
        Number(!links(b.id).some((c) => c.target === b.id && tier(other(c, b.id)) === 1)) ||
      Number(!links(a.id).some((c) => c.source === a.id)) - Number(!links(b.id).some((c) => c.source === b.id)) ||
      byName(a, b),
  )
  const heads = new Set(area.resources.filter((r) => tier(r) === 0).map((r) => r.id))
  const placed = new Set<string>()
  const used = new Set<Connection>()
  const trees: Tree[] = []
  for (const head of order) {
    if (placed.has(head.id)) continue
    placed.add(head.id)
    const members = links(head.id)
      .map((c) => ({ resource: other(c, head.id), c }))
      .filter((m) => !placed.has(m.resource.id) && !heads.has(m.resource.id))
      .sort((a, b) => byName(a.resource, b.resource))
      .filter((m, i, all) => all.findIndex((x) => x.resource.id === m.resource.id) === i)
    for (const m of members) {
      placed.add(m.resource.id)
      used.add(m.c)
    }
    const rows = Math.ceil(members.length / COLS)
    trees.push({ head, members, rows, cols: rows ? Math.ceil(members.length / rows) : 1 })
  }

  // First fit: each tree goes in the first row with room, so small trees fill the gaps beside big ones.
  const rows: { trees: Tree[]; cols: number }[] = []
  for (const t of [...trees].sort((a, b) => b.cols - a.cols)) {
    const row = rows.find((r) => r.cols + t.cols <= COLS)
    if (row) {
      row.trees.push(t)
      row.cols += t.cols
    } else rows.push({ trees: [t], cols: t.cols })
  }

  const boxes = new Map<string, Box>()
  const wires: Wire[] = []
  let y = 4
  for (const row of rows) {
    const unit = Math.min(VIEW / row.cols, BASE * 1.5) // a row that is not full widens its nodes, up to a point
    const w = unit - 30
    let x = (VIEW - unit * row.cols) / 2
    for (const t of row.trees) {
      const cx = x + (t.cols * unit) / 2
      const hw = t.cols > 1 ? Math.min(w * 1.5, t.cols * unit - 30) : w // room for the name where there is room
      boxes.set(t.head.id, { resource: t.head, x: cx - hw / 2, y, w: hw })
      const rail = y + H + DROP / 2
      t.members.forEach((m, i) => {
        const [col, line] = [Math.floor(i / t.rows), i % t.rows]
        const my = y + H + DROP + line * (H + VGAP)
        const mid = my + H / 2
        if (t.members.length === 1) {
          boxes.set(m.resource.id, { resource: m.resource, x: cx - w / 2, y: my, w })
          wires.push({ c: m.c, d: `M${cx},${y + H} V${my}` })
          return
        }
        const trunk = x + col * unit + 12
        const nx = trunk + 14
        boxes.set(m.resource.id, { resource: m.resource, x: nx, y: my, w })
        wires.push({
          c: m.c,
          d: `M${cx},${y + H} V${rail} H${trunk} V${mid - R} Q${trunk},${mid} ${trunk + R},${mid} H${nx}`,
        })
      })
      x += t.cols * unit
    }
    const tallest = Math.max(...row.trees.map((t) => (t.rows ? DROP + t.rows * (H + VGAP) - VGAP : 0)))
    y += H + tallest + ROWGAP
  }

  // Links the trees do not show: a second load balancer in front of a service, a link between two trees.
  const extras = area.connections.filter((c) => !used.has(c))
  const more = new Map<string, number>()
  for (const c of extras) for (const id of [c.source, c.target]) more.set(id, (more.get(id) ?? 0) + 1)
  const arc = (c: Connection) => {
    const [a, b] = [boxes.get(c.source)!, boxes.get(c.target)!]
    const [ax, bx] = [a.x + a.w / 2, b.x + b.w / 2]
    if (Math.abs(a.y - b.y) < 1)
      return `M${ax},${a.y + H} C${ax},${a.y + H + 40} ${bx},${b.y + H + 40} ${bx},${b.y + H}`
    const down = a.y < b.y
    const [ay, by] = down ? [a.y + H, b.y] : [a.y, b.y + H]
    const pull = Math.max(40, Math.abs(by - ay) / 2) * (down ? 1 : -1)
    return `M${ax},${ay} C${ax},${ay + pull} ${bx},${by - pull} ${bx},${by}`
  }
  return {
    boxes: [...boxes.values()],
    wires,
    extras: extras.map((c) => ({ c, d: arc(c) })),
    more,
    height: y - ROWGAP + 8,
  }
}

function Drawing({ area, look, act }: { area: Area; look: Look; act: Act }) {
  const { boxes, wires, extras, more, height } = plan(area)
  const { sel, focus, neighbours, found } = look
  const hot = (c: Connection) => c.source === focus || c.target === focus
  // With a resource in focus, its own links take the accent and everything unrelated steps back.
  const stroke = (c: Connection) =>
    cn(
      'fill-none transition-opacity duration-(--duration-fast)',
      hot(c) ? 'stroke-brand' : 'stroke-border-strong',
      focus && !hot(c) && 'opacity-20',
      c.inferred && '[stroke-dasharray:4_3]',
    )
  // Drawn last, the links in focus lie on top of the shared lines they run along.
  const drawn = [...wires].sort((a, b) => Number(hot(a.c)) - Number(hot(b.c)))

  return (
    <svg
      viewBox={`0 0 ${VIEW} ${height}`}
      width="100%"
      className="min-w-[900px] select-none"
      onClick={() => act.onSelect(null)}
    >
      {drawn.map(({ c, d }) => (
        <path key={`${c.source}>${c.target}`} className={stroke(c)} strokeWidth={hot(c) ? 1.75 : 1.25} d={d} />
      ))}
      {boxes.map(({ resource: r, x, y, w }) => {
        const on = r.id === sel
        const lit = r.id === focus || neighbours.has(r.id)
        const faded = (focus && !lit) || (!focus && found && !found.has(r.id))
        const extra = more.get(r.id)
        return (
          <g
            key={r.id}
            className={cn('group cursor-pointer transition-opacity duration-(--duration-fast)', faded && 'opacity-30')}
            onMouseEnter={() => act.onHover(r.id)}
            onMouseLeave={() => act.onHover(null)}
            onClick={(e) => {
              e.stopPropagation()
              act.onSelect(on ? null : r.id)
            }}
            onDoubleClick={(e) => {
              e.stopPropagation()
              act.onSelect(r.id)
              act.onOpen(r.id)
            }}
          >
            <title>{`${r.name}, ${HEALTH[r.health].label}, ${r.status}`}</title>
            <rect
              className={cn(
                'transition-colors duration-(--duration-fast)',
                on
                  ? 'fill-surface-2 stroke-brand'
                  : tier(r) === 0
                    ? 'fill-surface stroke-border-strong group-hover:fill-surface-2'
                    : 'fill-card stroke-border group-hover:fill-surface group-hover:stroke-border-strong',
              )}
              strokeWidth={on ? 1.5 : 1}
              x={x}
              y={y}
              width={w}
              height={H}
              rx={2}
            />
            <rect className={BAR[r.health]} x={x} y={y} width={3.5} height={H} rx={1} />
            <text className="fill-foreground text-[13px] font-medium" x={x + 14} y={y + 18}>
              {cut(r.name, Math.floor((w - 24 - (extra ? 22 : 0)) / 7))}
            </text>
            {extra && (
              <text className="fill-brand-text font-mono text-[10px]" x={x + w - 9} y={y + 17} textAnchor="end">
                +{extra}
              </text>
            )}
            <text
              className={cn('text-[11px]', TROUBLE.includes(r.health) ? 'fill-foreground' : 'fill-muted-foreground')}
              x={x + 14}
              y={y + 34}
            >
              {cut(r.status, Math.floor((w - 56) / 5.9))}
            </text>
            <text
              className="fill-muted-foreground font-mono text-[10px] tracking-[0.08em] uppercase"
              x={x + w - 9}
              y={y + 34}
              textAnchor="end"
            >
              {r.type}
            </text>
          </g>
        )
      })}
      {/* Links the trees leave out are drawn over everything, and only for what is in focus. */}
      {extras
        .filter(({ c }) => hot(c))
        .map(({ c, d }) => (
          <path
            key={`${c.source}>${c.target}`}
            className={cn('pointer-events-none fill-none stroke-brand', c.inferred && '[stroke-dasharray:4_3]')}
            strokeWidth={1.75}
            d={d}
          />
        ))}
    </svg>
  )
}
