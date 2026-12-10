import type { Health, Snapshot } from './api'
import { HealthBar, HealthIcon, Status } from './components'
import { count, type Filters, groups, HEALTH, NO_FILTERS, NOT_TAGGED, usd } from './lib'

interface Props {
  snapshot: Snapshot
  onFilter: (f: Filters) => void
  onOpen: (id: string) => void
}

const ATTENTION_LIMIT = 8

export function Overview({ snapshot, onFilter, onOpen }: Props) {
  const all = snapshot.resources
  const byGroup = groups(all)
  const untagged = all.filter((r) => r.group === null)
  const problems = [...all.filter((r) => r.health === 'bad'), ...all.filter((r) => r.health === 'warn')]
  const showCost = all.some((r) => r.cost_mtd !== null)
  const tag = snapshot.group_by_tag
  const health = (h: Health) => onFilter({ ...NO_FILTERS, health: h })

  const tiles: { label: string; value: number; sub: string; icon?: Health; go: () => void }[] = [
    { label: 'Resources', value: all.length, sub: `in ${byGroup.length} groups`, go: () => onFilter(NO_FILTERS) },
    {
      label: 'Healthy',
      value: count(all, 'ok'),
      sub: all.length ? `${Math.round((count(all, 'ok') / all.length) * 100)}% of all resources` : '',
      icon: 'ok',
      go: () => health('ok'),
    },
    {
      label: 'Need attention',
      value: problems.length,
      sub: `${count(all, 'bad')} down · ${count(all, 'warn')} degraded`,
      icon: 'bad',
      go: () => health(count(all, 'bad') ? 'bad' : 'warn'),
    },
    { label: 'Stopped', value: count(all, 'off'), sub: 'scaled to zero or switched off', icon: 'off', go: () => health('off') },
    {
      label: 'Not tagged',
      value: untagged.length,
      sub: `no "${tag}" tag`,
      icon: 'warn',
      go: () => onFilter({ ...NO_FILTERS, group: NOT_TAGGED }),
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
            <span className="l">
              {t.icon && <HealthIcon health={t.icon} />}
              {t.label}
            </span>
            <span className="v">{t.value}</span>
            <span className="s">{t.sub}</span>
          </button>
        ))}
      </div>

      <div className="two">
        <div className="card">
          <h2>
            <span className="cap">By {tag}</span> <span>click a row to see its resources</span>
          </h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th className="cap">{tag}</th>
                  <th>Resources</th>
                  <th>Health</th>
                  <th />
                  {showCost && <th className="r">Cost this month</th>}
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
                    {showCost && <td className="r num">{usd(g.cost)}</td>}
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

        <div className="card">
          <h2>
            Needs attention <span>{problems.length} resources</span>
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
                  <span className="go">›</span>
                </button>
              </li>
            ))}
            {problems.length > ATTENTION_LIMIT && (
              <li>
                <button className="more" onClick={() => health(count(all, 'bad') ? 'bad' : 'warn')}>
                  See all {problems.length} in Inventory ›
                </button>
              </li>
            )}
            {problems.length === 0 && <li className="empty">Nothing is {HEALTH.bad.label.toLowerCase()} or degraded.</li>}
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
    </>
  )
}
