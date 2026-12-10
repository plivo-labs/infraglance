import type { Health, Snapshot } from './api'
import { HealthBar, HealthIcon, HealthRing, Icon, ICON, Status, TypeTag } from './components'
import { count, type Filters, groups, HEALTH, NO_FILTERS, NOT_TAGGED, usd } from './lib'

interface Props {
  snapshot: Snapshot
  onFilter: (f: Filters) => void
  onOpen: (id: string) => void
  onMap: () => void
}

const ATTENTION_LIMIT = 6
const RING_ORDER: Health[] = ['ok', 'warn', 'bad', 'off']

export function Overview({ snapshot, onFilter, onOpen, onMap }: Props) {
  const all = snapshot.resources
  const byGroup = groups(all)
  const untagged = all.filter((r) => r.group === null)
  const problems = [...all.filter((r) => r.health === 'bad'), ...all.filter((r) => r.health === 'warn')]
  // Cost is known per value of the grouping tag, so it lines up with the rows of the group table.
  const spend = snapshot.cost && new Map(snapshot.cost.by_group.map((line) => [line.name, line.month_to_date]))
  const tag = snapshot.group_by_tag
  const health = (h: Health) => onFilter({ ...NO_FILTERS, health: h })
  const percent = (n: number) => (all.length ? Math.round((n / all.length) * 100) : 0)
  const types = [...new Set(all.map((r) => r.type))]
    .map((type) => ({ type, resources: all.filter((r) => r.type === type) }))
    .sort((a, b) => b.resources.length - a.resources.length || a.type.localeCompare(b.type))
  const largest = Math.max(1, ...types.map((t) => t.resources.length))

  const tiles: {
    label: string
    value: number
    sub: string
    icon: string
    tone: string
    go: () => void
  }[] = [
    {
      label: 'Resources',
      value: all.length,
      sub: `in ${byGroup.length} ${byGroup.length === 1 ? 'group' : 'groups'}`,
      icon: ICON.stack,
      tone: 'accent',
      go: () => onFilter(NO_FILTERS),
    },
    {
      label: 'Need attention',
      value: problems.length,
      sub: `${count(all, 'bad')} down · ${count(all, 'warn')} degraded`,
      icon: ICON.alert,
      tone: problems.length ? (count(all, 'bad') ? 'bad' : 'warn') : 'ok',
      go: () => health(count(all, 'bad') ? 'bad' : 'warn'),
    },
    {
      label: 'Not tagged',
      value: untagged.length,
      sub: `no "${tag}" tag`,
      icon: ICON.tag,
      tone: untagged.length ? 'warn' : 'ok',
      go: () => onFilter({ ...NO_FILTERS, group: NOT_TAGGED }),
    },
    {
      label: 'Connections',
      value: snapshot.connections.length,
      sub: 'links between resources',
      icon: ICON.link,
      tone: 'accent',
      go: onMap,
    },
  ]

  return (
    <>
      <div className="title">
        <h1>Overview</h1>
        <p>Everything in your accounts at a glance</p>
      </div>

      <div className="kpis">
        {tiles.map((t) => (
          <button className="card kpi" key={t.label} onClick={t.go}>
            <span className={`badge ${t.tone}`}>
              <Icon d={t.icon} />
            </span>
            <span className="l">{t.label}</span>
            <span className="v">{t.value.toLocaleString()}</span>
            <span className="s">{t.sub}</span>
          </button>
        ))}
      </div>

      <div className="three">
        <div className="card">
          <h2>Health</h2>
          <div className="healthcard">
            <HealthRing resources={all} onPick={health} />
            <ul className="ringkey">
              {RING_ORDER.map((h) => (
                <li key={h}>
                  <button onClick={() => health(h)} disabled={count(all, h) === 0}>
                    <HealthIcon health={h} />
                    <span>{HEALTH[h].label}</span>
                    <b className="num">{count(all, h)}</b>
                    <span className="pct num">{percent(count(all, h))}%</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="card">
          <h2>By type</h2>
          <ul className="types">
            {types.map((t) => (
              <li key={t.type}>
                <button onClick={() => onFilter({ ...NO_FILTERS, type: t.type })}>
                  <TypeTag type={t.type} />
                  <span
                    className="track"
                    style={{
                      width: `${(t.resources.length / largest) * 100}%`,
                    }}
                  >
                    <HealthBar resources={t.resources} />
                  </span>
                  <b className="num">{t.resources.length}</b>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="card">
          <h2>
            Needs attention <span>{problems.length}</span>
          </h2>
          <ul className="att">
            {problems.slice(0, ATTENTION_LIMIT).map((r) => (
              <li key={r.id}>
                <button onClick={() => onOpen(r.id)}>
                  <HealthIcon health={r.health} />
                  <span>
                    <span className="name">{r.name}</span>
                    <span className="sub">{r.issue ?? r.status}</span>
                  </span>
                  <span className="go">
                    <Icon d={ICON.chevron} />
                  </span>
                </button>
              </li>
            ))}
            {problems.length > ATTENTION_LIMIT && (
              <li>
                <button className="more" onClick={() => health(count(all, 'bad') ? 'bad' : 'warn')}>
                  See all {problems.length} in Inventory
                </button>
              </li>
            )}
            {problems.length === 0 && (
              <li className="empty">
                <HealthIcon health="ok" />
                Nothing is {HEALTH.bad.label.toLowerCase()} or degraded.
              </li>
            )}
          </ul>
          {snapshot.unmatched_alarms.length > 0 && (
            <div className="other-alarms">
              <div className="sec">Other firing alarms ({snapshot.unmatched_alarms.length})</div>
              <p className="sub">These belong to nothing Infraglance collects.</p>
              <ul className="plain">
                {snapshot.unmatched_alarms.map((a) => (
                  <li key={a} className="wrap">
                    {a}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <h2>
          <span className="cap">By {tag}</span> <span>{byGroup.length}</span>
          <span className="hint right">Click a row to see its resources</span>
        </h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th className="cap">{tag}</th>
                <th>Resources</th>
                <th>Health</th>
                <th>Breakdown</th>
                {spend && <th className="r">Cost this month</th>}
              </tr>
            </thead>
            <tbody>
              {byGroup.map((g) => (
                <tr className="click" key={g.name} onClick={() => onFilter({ ...NO_FILTERS, group: g.name })}>
                  <td className="name">{g.name}</td>
                  <td className="num">{g.resources.length}</td>
                  <td>
                    <Status health={g.worst} />
                  </td>
                  <td>
                    <HealthBar resources={g.resources} />
                  </td>
                  {spend && <td className="r num">{spend.has(g.name) ? usd(spend.get(g.name)!) : '—'}</td>}
                </tr>
              ))}
              {byGroup.length === 0 && (
                <tr>
                  <td colSpan={5} className="empty">
                    No resource carries the "{tag}" tag.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}
