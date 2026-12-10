import type { Health, Snapshot } from './api'
import { GroupName, Status, TypeTag } from './components'
import { type Filters, HEALTH, HEALTH_ORDER, matches, NO_FILTERS, NOT_TAGGED, usd } from './lib'

interface Props {
  snapshot: Snapshot
  filters: Filters
  onFilter: (f: Filters) => void
  onOpen: (id: string) => void
}

const unique = (values: string[]) => [...new Set(values)].sort((a, b) => a.localeCompare(b))

export function Inventory({ snapshot, filters, onFilter, onOpen }: Props) {
  const all = snapshot.resources
  const set = (patch: Partial<Filters>) => onFilter({ ...filters, ...patch })
  const types = unique(all.map((r) => r.type))
  const regions = unique(all.map((r) => r.region))
  const groupNames = unique(all.flatMap((r) => (r.group ? [r.group] : [])))
  // The type chips count what the other filters leave, so a chip never promises rows it cannot show.
  // A type those filters leave nothing of is not offered at all, unless it is the one selected.
  const linked = new Set(snapshot.connections.flatMap((c) => [c.source, c.target]))
  const others = all.filter((r) => matches(r, { ...filters, type: '' }, linked))
  const rows = others.filter((r) => !filters.type || r.type === filters.type)
  const chips = [
    ['', others.length] as const,
    ...types
      .map((t) => [t, others.filter((r) => r.type === t).length] as const)
      .filter(([t, n]) => n > 0 || t === filters.type),
  ]
  const showCost = all.some((r) => r.cost_mtd !== null)
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS)

  return (
    <>
      <div className="title">
        <h1>Inventory</h1>
        <p>Every resource. Click a row for details.</p>
      </div>

      <div className="card">
        <div className="filters">
          {chips.map(([t, n]) => (
            <button className={`chip ${filters.type === t ? 'on' : ''}`} key={t} onClick={() => set({ type: t })}>
              {t ? t.toUpperCase() : 'All'}
              <b>{n}</b>
            </button>
          ))}
          <span className="sp" />
          <input placeholder="Filter by name…" value={filters.q} onChange={(e) => set({ q: e.target.value })} />
          <select
            value={filters.group}
            onChange={(e) => set({ group: e.target.value })}
            aria-label={snapshot.group_by_tag}
          >
            <option value="">Any {snapshot.group_by_tag.toLowerCase()}</option>
            <option value={NOT_TAGGED}>Not tagged</option>
            {groupNames.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <select
            value={filters.health}
            onChange={(e) => set({ health: e.target.value as Health | '' })}
            aria-label="Health"
          >
            <option value="">Any health</option>
            {HEALTH_ORDER.map((h) => (
              <option key={h} value={h}>
                {HEALTH[h].label}
              </option>
            ))}
          </select>
          {regions.length > 1 && (
            <select value={filters.region} onChange={(e) => set({ region: e.target.value })} aria-label="Region">
              <option value="">Any region</option>
              {regions.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          )}
          {filters.linked && (
            <button className="chip on" onClick={() => set({ linked: '' })} title="Remove this filter">
              No connections ×
            </button>
          )}
          {filtered && (
            <button className="linkbtn" onClick={() => onFilter(NO_FILTERS)}>
              Clear
            </button>
          )}
        </div>
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th className="cap">{snapshot.group_by_tag}</th>
              <th>Health</th>
              <th>Status</th>
              <th>Region</th>
              {showCost && <th className="r">Cost this month</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr className="click" key={r.id} onClick={() => onOpen(r.id)}>
                <td className="name">{r.name}</td>
                <td>
                  <TypeTag type={r.type} />
                </td>
                <td>
                  <GroupName group={r.group} />
                </td>
                <td>
                  <Status health={r.health} />
                </td>
                <td>{r.status}</td>
                <td>{r.region}</td>
                {showCost && <td className="r num">{usd(r.cost_mtd)}</td>}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={7} className="empty">
                  Nothing matches these filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <div className="tfoot sub">
          Showing <b className="num">{rows.length}</b> of <b className="num">{all.length}</b> resources
        </div>
      </div>
    </>
  )
}
