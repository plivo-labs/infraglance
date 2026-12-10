import { useEffect } from 'react'

import type { Resource, Snapshot } from './api'
import { GroupName, HealthIcon, Icon, ICON, Status, TypeTag } from './components'
import { label, usd } from './lib'

interface Props {
  resource: Resource | null
  snapshot: Snapshot
  onOpen: (id: string) => void
  onClose: () => void
  onShowOnMap: (id: string) => void
}

/** Everything known about one resource, sliding in from the right. */
export function Drawer({ resource: r, snapshot, onOpen, onClose, onShowOnMap }: Props) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  const byId = new Map(snapshot.resources.map((x) => [x.id, x]))
  const links = r
    ? snapshot.connections
        .filter((c) => c.source === r.id || c.target === r.id)
        .map((c) => ({
          ...c,
          out: c.source === r.id,
          other: byId.get(c.source === r.id ? c.target : c.source),
        }))
        .filter((c) => c.other)
    : []
  const details = r ? Object.entries(r.details).filter(([, v]) => v !== '') : []
  const tags = r ? Object.entries(r.tags).sort(([a], [b]) => a.localeCompare(b)) : []

  return (
    <>
      <div className={`shade ${r ? 'on' : ''}`} onClick={onClose} />
      <aside className={`drawer ${r ? 'on' : ''}`} aria-hidden={!r}>
        {r && (
          <>
            <div className="head">
              <div>
                <h3>{r.name}</h3>
                <div className="chips">
                  <TypeTag type={r.type} />
                  <Status health={r.health} />
                </div>
              </div>
              <button className="iconbtn x" onClick={onClose} aria-label="Close">
                <Icon d={ICON.close} />
              </button>
            </div>
            <div className="body">
              <dl className="kv">
                <dt>Status</dt>
                <dd>{r.status}</dd>
                <dt className="cap">{snapshot.group_by_tag}</dt>
                <dd>
                  <GroupName group={r.group} />
                </dd>
                <dt>Account</dt>
                <dd>{r.account}</dd>
                <dt>Region</dt>
                <dd>{r.region}</dd>
                {r.cost_mtd !== null && (
                  <>
                    <dt>Cost this month</dt>
                    <dd className="num">{usd(r.cost_mtd)}</dd>
                  </>
                )}
              </dl>

              {r.issue && (
                <div className={`alarm ${r.health === 'warn' ? 'warn' : ''}`}>
                  <HealthIcon health={r.health} />
                  <div>{r.issue}</div>
                </div>
              )}

              {r.alarms.length > 0 && (
                <>
                  <div className="sec">Firing alarms ({r.alarms.length})</div>
                  <ul className="plain">
                    {r.alarms.map((a) => (
                      <li key={a} className="wrap">
                        {a}
                      </li>
                    ))}
                  </ul>
                </>
              )}

              {details.length > 0 && (
                <>
                  <div className="sec">Details</div>
                  <dl className="kv">
                    {details.map(([k, v]) => (
                      <Row key={k} name={label(k)} value={v} />
                    ))}
                  </dl>
                </>
              )}

              {links.length > 0 && (
                <>
                  <div className="sec">
                    Connections ({links.length})
                    <button className="linkbtn" onClick={() => onShowOnMap(r.id)}>
                      View on map
                    </button>
                  </div>
                  {links.map((c) => (
                    <button className="conn" key={`${c.source}>${c.target}`} onClick={() => onOpen(c.other!.id)}>
                      <span className="dir">{c.out ? '→' : '←'}</span>
                      <HealthIcon health={c.other!.health} />
                      <span>
                        <span className="name">{c.other!.name}</span>
                        <span className="sub">
                          {c.label}
                          {c.inferred ? ' · inferred' : ''}
                        </span>
                      </span>
                      <TypeTag type={c.other!.type} />
                    </button>
                  ))}
                </>
              )}

              {tags.length > 0 && (
                <>
                  <div className="sec">Tags ({tags.length})</div>
                  <dl className="kv">
                    {tags.map(([k, v]) => (
                      <Row key={k} name={k} value={v} />
                    ))}
                  </dl>
                </>
              )}

              <div className="sec">Identifier</div>
              <div className="mono wrap">{r.id}</div>
            </div>
          </>
        )}
      </aside>
    </>
  )
}

function Row({ name, value }: { name: string; value: string }) {
  return (
    <>
      <dt>{name}</dt>
      <dd className="wrap">{value}</dd>
    </>
  )
}
