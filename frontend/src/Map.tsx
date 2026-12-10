import type { Connection, Resource, Snapshot } from './api'
import { GroupName, HealthIcon, Status, TypeTag } from './components'
import { HEALTH } from './lib'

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
const FILL = { ok: 'var(--good)', warn: 'var(--warning)', bad: 'var(--critical)', off: 'var(--off)' }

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
  const rank = (r: Resource) => Math.min(cols[0].length, ...sources(r.id).map((s) => entryRank.get(s) ?? cols[0].length))
  cols[1].sort((a, b) => rank(a) - rank(b) || byName(a, b))
  cols[1].forEach((r, i) => placed.set(r.id, { resource: r, col: 1, y: TOP + i * GAP }))

  // Entry and data nodes sit level with the middle of what they connect to, then are spread so none overlap.
  const spread = (col: number, wanted: (r: Resource) => number) => {
    let next = TOP
    for (const [r, y] of cols[col].map((r) => [r, wanted(r)] as const).sort((a, b) => a[1] - b[1] || byName(a[0], b[0]))) {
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

  return (
    <>
      <div className="title">
        <h1>Map</h1>
        <p>How resources connect. Click one to trace its links.</p>
      </div>

      {linked.length === 0 ? (
        <div className="card empty-card">No connections were found between the collected resources.</div>
      ) : (
        <div className="mapgrid">
          <div className="card">
            <h2>
              {linked.length} connected resources <span>{snapshot.connections.length} links</span>
              {sel && (
                <button className="linkbtn right" onClick={() => onSelect(null)}>
                  Show all links
                </button>
              )}
            </h2>
            <div className="pad">
              <svg
                className={`graph ${sel ? 'dim' : ''}`}
                viewBox={`0 0 900 ${height}`}
                width="100%"
                onClick={() => onSelect(null)}
              >
                {COLUMNS.map((t, i) => (
                  <text key={t} className="colh" x={X[i]} y={16}>
                    {t.toUpperCase()}
                  </text>
                ))}
                {snapshot.connections.map((c) => (
                  <path
                    key={`${c.source}>${c.target}`}
                    className={`edge ${c.inferred ? 'inf' : ''} ${c.source === sel || c.target === sel ? 'hot' : ''}`}
                    d={path(c)}
                  />
                ))}
                {[...placed.values()].map(({ resource: r, col, y }) => (
                  <g
                    key={r.id}
                    className={`node ${r.id === sel ? 'sel' : neighbours.has(r.id) ? 'lnk' : ''}`}
                    onClick={(e) => {
                      e.stopPropagation()
                      onSelect(r.id === sel ? null : r.id)
                    }}
                  >
                    <title>{`${r.name} · ${HEALTH[r.health].label} · ${r.status}`}</title>
                    <rect x={X[col]} y={y} width={W} height={H} rx={7} />
                    <circle cx={X[col] + 15} cy={y + H / 2} r={6.5} fill={FILL[r.health]} />
                    <text className={`glyph ${r.health}`} x={X[col] + 15} y={y + H / 2 + 3.2} textAnchor="middle">
                      {HEALTH[r.health].icon}
                    </text>
                    <text x={X[col] + 29} y={y + H / 2 + 4}>
                      {r.name.length > 26 ? `${r.name.slice(0, 25)}…` : r.name}
                    </text>
                    <text className="tt" x={X[col] + W - 9} y={y + H / 2 + 3.5} textAnchor="end">
                      {r.type.toUpperCase()}
                    </text>
                  </g>
                ))}
              </svg>
            </div>
            <div className="legend">
              <span>
                <svg width="26" height="6">
                  <path d="M0 3h26" className="edge" />
                </svg>
                Set up in AWS
              </span>
              <span>
                <svg width="26" height="6">
                  <path d="M0 3h26" className="edge inf" />
                </svg>
                Allowed to connect (inferred)
              </span>
              <Status health="ok" />
              <Status health="warn" />
              <Status health="bad" />
              <Status health="off" />
            </div>
          </div>

          <div className="card sticky">
            {current ? (
              <>
                <h2>
                  <strong className="wrap">{current.name}</strong> <TypeTag type={current.type} />
                </h2>
                <div className="pad">
                  <dl className="kv">
                    <dt>Health</dt>
                    <dd>
                      <Status health={current.health} />
                    </dd>
                    <dt>Status</dt>
                    <dd>{current.status}</dd>
                    <dt className="cap">{snapshot.group_by_tag}</dt>
                    <dd>
                      <GroupName group={current.group} />
                    </dd>
                  </dl>
                  {current.issue && (
                    <div className={`alarm ${current.health === 'bad' ? '' : 'warn'}`}>
                      <HealthIcon health={current.health} />
                      <div>{current.issue}</div>
                    </div>
                  )}
                  <button className="btn" onClick={() => onOpen(current.id)}>
                    Open details
                  </button>
                  <div className="sec">Connections ({mine.length})</div>
                  <div className="connlist">
                    {mine.map((c) => {
                      const out = c.source === sel
                      const other = placed.get(out ? c.target : c.source)!.resource
                      return (
                        <button className="conn" key={`${c.source}>${c.target}`} onClick={() => onSelect(other.id)}>
                          <span className="dir">{out ? '→' : '←'}</span>
                          <HealthIcon health={other.health} />
                          <span>
                            <span className="name">{other.name}</span>
                            <span className="sub">
                              {c.label}
                              {c.inferred ? ' · inferred' : ''}
                            </span>
                          </span>
                          <TypeTag type={other.type} />
                        </button>
                      )
                    })}
                  </div>
                </div>
              </>
            ) : (
              <>
                <h2>Details</h2>
                <div className="pad sub">
                  Click any box on the map to see its health and everything it connects to.
                  <p>
                    {snapshot.resources.length - linked.length} resources have no known connections and are not drawn.{' '}
                    <button className="linkbtn" onClick={onInventory}>
                      See them in Inventory
                    </button>
                  </p>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
