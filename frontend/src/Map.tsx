import type { Connection, Health, Resource, Snapshot } from './api'
import {
  Empty,
  Facts,
  FILL,
  GroupName,
  Kicker,
  Linked,
  Notice,
  PageHeader,
  Section,
  Status,
  StatusDot,
  TextButton,
  TypeTag,
} from './components'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { HEALTH } from './lib'
import { cn } from './lib/utils'

interface Props {
  snapshot: Snapshot
  selected: string | null
  onSelect: (id: string | null) => void
  onOpen: (id: string) => void
  onInventory: () => void
}

const W = 240 // node width
const H = 30 // node height
const GAP = 38 // distance between rows
const TOP = 34
const X = [10, 315, 620] // leaves room on the right for links that loop within the last column
const COLUMNS = ['Entry', 'Compute', 'Data and queues']
const ENTRY = new Set(['alb', 'nlb', 'gwlb'])
const COMPUTE = new Set(['ecs', 'ec2', 'lambda'])
const LEGEND: Health[] = ['ok', 'warn', 'bad', 'off']

const column = (r: Resource) => (ENTRY.has(r.type) ? 0 : COMPUTE.has(r.type) ? 1 : 2)

interface Placed {
  resource: Resource
  col: number
  y: number
}

/** Three columns, left to right in the direction traffic flows, ordered so that most lines run level. */
function layout(resources: Resource[], connections: Connection[]): Map<string, Placed> {
  const cols: Resource[][] = [[], [], []]
  for (const r of resources) cols[column(r)].push(r)
  const byName = (a: Resource, b: Resource) => a.name.localeCompare(b.name)
  const placed = new Map<string, Placed>()
  const sources = (id: string) => connections.filter((c) => c.target === id).map((c) => c.source)
  const targets = (id: string) => connections.filter((c) => c.source === id).map((c) => c.target)
  const mean = (ys: number[]) => ys.reduce((a, b) => a + b, 0) / ys.length
  const ysOf = (ids: string[]) => ids.flatMap((id) => (placed.has(id) ? [placed.get(id)!.y] : []))

  // Compute: grouped by the entry point in front of it, so each load balancer fans out to one block.
  cols[0].sort(byName)
  const entryRank = new Map(cols[0].map((r, i) => [r.id, i]))
  const rank = (r: Resource) =>
    Math.min(cols[0].length, ...sources(r.id).map((s) => entryRank.get(s) ?? cols[0].length))
  cols[1].sort((a, b) => rank(a) - rank(b) || byName(a, b))
  cols[1].forEach((r, i) => placed.set(r.id, { resource: r, col: 1, y: TOP + i * GAP }))

  // Entry and data nodes sit level with the middle of what they connect to, then are spread so none overlap.
  const spread = (col: number, wanted: (r: Resource) => number) => {
    let next = TOP
    for (const [r, y] of cols[col]
      .map((r) => [r, wanted(r)] as const)
      .sort((a, b) => a[1] - b[1] || byName(a[0], b[0]))) {
      const at = Math.max(next, Number.isFinite(y) ? y : next)
      placed.set(r.id, { resource: r, col, y: at })
      next = at + GAP
    }
  }
  spread(0, (r) => (ysOf(targets(r.id)).length ? mean(ysOf(targets(r.id))) : Infinity))
  // A node fed only from its own column (a dead-letter queue) follows straight after its source.
  const fed = (r: Resource) => ysOf(sources(r.id).filter((s) => placed.get(s)?.col === 1))
  const independent = cols[2].filter((r) => fed(r).length > 0 || sources(r.id).length === 0)
  const followers = cols[2].filter((r) => !independent.includes(r))
  const ordered = independent
    .map((r) => [r, fed(r).length ? mean(fed(r)) : Infinity] as const)
    .sort((a, b) => a[1] - b[1] || byName(a[0], b[0]))
    .flatMap(([r]) => [r, ...followers.filter((f) => sources(f.id).includes(r.id))])
  for (const f of followers) if (!ordered.includes(f)) ordered.push(f)
  const wanted = new Map(ordered.map((r) => [r.id, fed(r).length ? mean(fed(r)) : NaN])) // NaN: next free row
  cols[2] = ordered
  let next = TOP
  for (const r of ordered) {
    const y = wanted.get(r.id)!
    const at = Math.max(next, Number.isFinite(y) ? y : next)
    placed.set(r.id, { resource: r, col: 2, y: at })
    next = at + GAP
  }
  return placed
}

export function InfraMap({ snapshot, selected, onSelect, onOpen, onInventory }: Props) {
  const linkedIds = new Set(snapshot.connections.flatMap((c) => [c.source, c.target]))
  const linked = snapshot.resources.filter((r) => linkedIds.has(r.id))
  const placed = layout(linked, snapshot.connections)
  const height = Math.max(TOP, ...[...placed.values()].map((p) => p.y + H)) + 10
  const sel = selected && placed.has(selected) ? selected : null
  const mine = sel ? snapshot.connections.filter((c) => c.source === sel || c.target === sel) : []
  const neighbours = new Set(mine.flatMap((c) => [c.source, c.target]))
  const current = sel ? placed.get(sel)!.resource : null

  const path = (c: Connection) => {
    const a = placed.get(c.source)!
    const b = placed.get(c.target)!
    const [x1, y1, y2] = [X[a.col] + W, a.y + H / 2, b.y + H / 2]
    if (a.col === b.col) return `M${x1},${y1} C${x1 + 34},${y1} ${x1 + 34},${y2} ${x1},${y2}` // loops round the right
    const x2 = X[b.col]
    const bend = (x2 - x1) / 2
    return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`
  }
  // With a resource selected, its own links take the accent and everything unrelated steps back.
  const edge = (c: Connection) => {
    const hot = c.source === sel || c.target === sel
    return cn(
      'fill-none',
      hot ? 'stroke-brand' : 'stroke-border-strong',
      sel && !hot && 'opacity-25',
      c.inferred && '[stroke-dasharray:4_3]',
    )
  }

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

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Section
          title={`${linked.length} connected resources`}
          count={snapshot.connections.length}
          action={
            sel && (
              <Button size="sm" variant="outline" onClick={() => onSelect(null)}>
                Show all links
              </Button>
            )
          }
        >
          <div className="overflow-x-auto p-5">
            <svg viewBox={`0 0 900 ${height}`} width="100%" className="min-w-[720px]" onClick={() => onSelect(null)}>
              {COLUMNS.map((t, i) => (
                <text
                  key={t}
                  className="fill-muted-foreground font-mono text-[10px] font-medium tracking-[0.08em] uppercase"
                  x={X[i]}
                  y={16}
                >
                  {t}
                </text>
              ))}
              {snapshot.connections.map((c) => (
                <path key={`${c.source}>${c.target}`} className={edge(c)} strokeWidth={1.25} d={path(c)} />
              ))}
              {[...placed.values()].map(({ resource: r, col, y }) => {
                const on = r.id === sel
                const near = neighbours.has(r.id)
                return (
                  <g
                    key={r.id}
                    className={cn('group cursor-pointer', sel && !on && !near && 'opacity-35')}
                    onClick={(e) => {
                      e.stopPropagation()
                      onSelect(on ? null : r.id)
                    }}
                  >
                    <title>{`${r.name}, ${HEALTH[r.health].label}, ${r.status}`}</title>
                    <rect
                      className={cn(
                        'transition-colors duration-(--duration-fast)',
                        on
                          ? 'fill-surface-2 stroke-brand'
                          : 'fill-card stroke-border group-hover:fill-surface group-hover:stroke-border-strong',
                      )}
                      strokeWidth={on ? 1.5 : 1}
                      x={X[col]}
                      y={y}
                      width={W}
                      height={H}
                      rx={2}
                    />
                    <circle className={FILL[r.health]} cx={X[col] + 13} cy={y + H / 2} r={4} />
                    <text className="fill-foreground text-[11.5px]" x={X[col] + 25} y={y + H / 2 + 4}>
                      {r.name.length > 27 ? `${r.name.slice(0, 26)}…` : r.name}
                    </text>
                    <text
                      className="fill-muted-foreground font-mono text-[9px] tracking-[0.08em] uppercase"
                      x={X[col] + W - 9}
                      y={y + H / 2 + 3.5}
                      textAnchor="end"
                    >
                      {r.type}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t px-5 py-3 text-xs-400 text-muted-foreground">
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
            {LEGEND.map((h) => (
              <span key={h} className="flex items-center gap-2">
                <StatusDot health={h} />
                {HEALTH[h].label}
              </span>
            ))}
          </div>
        </Section>

        <Card className="sticky top-20 gap-0 py-0">
          {current ? (
            <>
              <div className="border-b px-5 py-4">
                <h2 className="text-h4-500 break-words">{current.name}</h2>
                <div className="mt-2 flex items-center gap-2">
                  <TypeTag type={current.type} />
                  <Status health={current.health} />
                </div>
              </div>
              <div className="px-5 py-4">
                <Facts
                  rows={[
                    ['Status', current.status],
                    [snapshot.group_by_tag, <GroupName group={current.group} />],
                  ]}
                />
                {current.issue && (
                  <div className="mt-4">
                    <Notice health={current.health}>{current.issue}</Notice>
                  </div>
                )}
                <Button className="mt-4 w-full" onClick={() => onOpen(current.id)}>
                  Open details
                </Button>
                <Kicker>Connections ({mine.length})</Kicker>
                <div className="max-h-[420px] overflow-y-auto rounded border px-2">
                  {mine.map((c) => {
                    const out = c.source === sel
                    const other = placed.get(out ? c.target : c.source)!.resource
                    return (
                      <Linked
                        key={`${c.source}>${c.target}`}
                        resource={other}
                        out={out}
                        label={c.label}
                        inferred={c.inferred}
                        onClick={() => onSelect(other.id)}
                      />
                    )
                  })}
                </div>
              </div>
            </>
          ) : (
            <>
              <div className="border-b px-5 py-4">
                <h2 className="text-h4-500">Details</h2>
              </div>
              <div className="space-y-3 px-5 py-4 text-s-400 text-ink-muted">
                <p>Click any box on the map to see its health and everything it connects to.</p>
                <p>
                  {snapshot.resources.length - linked.length} resources have no known connections and are not drawn.{' '}
                  <TextButton onClick={onInventory}>See them in Inventory</TextButton>
                </p>
              </div>
            </>
          )}
        </Card>
      </div>
    </>
  )
}
