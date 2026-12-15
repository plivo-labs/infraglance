import { useState } from 'react'

import type { Exposure, Health, Login, Snapshot } from './api'
import { HealthIcon, Icon, ICON } from './components'
import { HEALTH_ORDER, severalAccounts } from './lib'

interface Props {
  snapshot: Snapshot
  now: number
  onOpen: (id: string) => void
}

const KIND: Record<Login['kind'], string> = {
  root: 'Root user',
  user: 'IAM user',
  sso: 'Single sign-on',
  account: 'AWS account',
  github: 'GitHub Actions',
  federated: 'Identity provider',
  anyone: 'Anyone',
}
const KIND_ORDER = Object.keys(KIND) as Login['kind'][]

/** Access is judged, not measured, so it gets its own words for the four states. */
const VERDICT: Record<Health, string> = { ok: 'OK', warn: 'Review', bad: 'At risk', off: 'Unused' }

const byRisk = <T extends { health: Health }>(a: T, b: T) =>
  HEALTH_ORDER.indexOf(a.health) - HEALTH_ORDER.indexOf(b.health)

function lastUsed(iso: string | null, now: number): string {
  if (!iso) return 'No record'
  const days = Math.floor((now - Date.parse(iso)) / 86_400_000)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 60) return `${days} days ago`
  return `${Math.round(days / 30)} months ago`
}

function Verdict({ health }: { health: Health }) {
  return (
    <span className={`st ${health}`}>
      <HealthIcon health={health} />
      {VERDICT[health]}
    </span>
  )
}

export function AccessPage({ snapshot, now, onOpen }: Props) {
  const access = snapshot.access
  const [kind, setKind] = useState<Login['kind'] | ''>('')
  const [showUnused, setShowUnused] = useState(false)

  if (!access) {
    return (
      <>
        <div className="title">
          <h1>Access</h1>
          <p>Who can get into your accounts, and what can be reached from the internet</p>
        </div>
        <div className="card empty-card">Access is switched off in the configuration (access: false).</div>
      </>
    )
  }

  const several = severalAccounts([...access.logins, ...access.exposures])
  const logins = [...access.logins].sort((a, b) => byRisk(a, b) || a.name.localeCompare(b.name))
  const kinds = KIND_ORDER.filter((k) => logins.some((l) => l.kind === k))
  const shownLogins = logins.filter((l) => !kind || l.kind === kind)
  const admins = logins.filter((l) => l.admin)
  const flagged = logins.filter((l) => l.health === 'bad' || l.health === 'warn')

  const rules = [...access.exposures].sort((a, b) => byRisk(a, b) || a.group_name.localeCompare(b.group_name))
  const unused = rules.filter((e) => e.health === 'off')
  const reachable = rules.filter((e) => e.public)
  const risky = rules.filter((e) => e.health === 'bad' || e.health === 'warn')
  const shownRules = showUnused ? rules : rules.filter((e) => e.health !== 'off')
  const names = new Map(snapshot.resources.map((r) => [r.id, r.name]))

  const tiles = [
    {
      label: 'Can get in',
      value: logins.length,
      sub: 'people, other accounts and systems',
      icon: ICON.access,
      tone: 'accent',
    },
    {
      label: 'Administrators',
      value: admins.length,
      sub: 'hold full control of the account',
      icon: ICON.shield,
      tone: 'accent',
    },
    {
      label: 'Logins to review',
      value: flagged.length,
      sub: `${logins.filter((l) => l.health === 'bad').length} at risk · ${logins.filter((l) => l.health === 'warn').length} to review`,
      icon: ICON.alert,
      tone: flagged.length ? (flagged.some((l) => l.health === 'bad') ? 'bad' : 'warn') : 'ok',
    },
    {
      label: 'Reachable from the internet',
      value: reachable.length,
      sub: `open firewall rules in use · ${risky.length} to review`,
      icon: ICON.globe,
      tone: risky.some((e) => e.health === 'bad') ? 'bad' : risky.length ? 'warn' : 'ok',
    },
  ]

  return (
    <>
      <div className="title">
        <h1>Access</h1>
        <p>Who can get into your accounts, and what can be reached from the internet</p>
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
          Who can get in <span>{logins.length}</span>
          <span className="hint right">people, other accounts and systems that can sign in or assume a role</span>
        </h2>
        <div className="filters">
          {(['', ...kinds] as const).map((k) => (
            <button className={`chip ${kind === k ? 'on' : ''}`} key={k} onClick={() => setKind(k)}>
              {k ? KIND[k] : 'All'}
              <b>{k ? logins.filter((l) => l.kind === k).length : logins.length}</b>
            </button>
          ))}
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th className="wide">Name</th>
                {several && <th>Account</th>}
                <th>Type</th>
                <th>Gets in with</th>
                <th>Last used</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shownLogins.map((l) => (
                <LoginRow key={l.id} login={l} now={now} several={several} />
              ))}
            </tbody>
          </table>
        </div>
        <div className="tfoot sub">
          {access.service_roles} more roles can only be used by AWS services and are not listed.
          {kinds.includes('sso') &&
            " Single sign-on rows are permission sets: who holds each one is managed in the organisation's identity centre and cannot be seen from inside the account."}
        </div>
      </div>

      <div className="card gap">
        <h2>
          Open to the internet <span>{rules.length - unused.length}</span>
          <span className="hint right">firewall (security group) rules that admit any address</span>
        </h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Security group</th>
                <th>Ports</th>
                <th>Used by</th>
                {several && <th>Account</th>}
                <th>Region</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shownRules.map((e) => (
                <RuleRow
                  key={`${e.account}/${e.region}/${e.id}`}
                  rule={e}
                  names={names}
                  several={several}
                  onOpen={onOpen}
                />
              ))}
              {shownRules.length === 0 && (
                <tr>
                  <td colSpan={several ? 6 : 5} className="empty">
                    No security group in use admits any address.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {unused.length > 0 && (
          <div className="tfoot sub">
            {unused.length} more open {unused.length === 1 ? 'rule is' : 'rules are'} in security groups that nothing
            uses.{' '}
            <button className="linkbtn" onClick={() => setShowUnused(!showUnused)}>
              {showUnused ? 'Hide them' : 'Show them'}
            </button>
          </div>
        )}
      </div>
    </>
  )
}

function LoginRow({ login: l, now, several }: { login: Login; now: number; several: boolean }) {
  return (
    <tr>
      <td>
        <span className="name wrap">{l.name}</span>
        {l.admin && <span className="tagx admin">Admin</span>}
        {l.issues.length > 0 && <div className="sub">{l.issues.join(' · ')}</div>}
      </td>
      {several && <td className="nowrap">{l.account}</td>}
      <td>
        <span className="tagx">{KIND[l.kind]}</span>
      </td>
      <td className="wrap">{l.via}</td>
      <td className="nowrap" title={l.last_used ? new Date(l.last_used).toLocaleString() : undefined}>
        {lastUsed(l.last_used, now)}
      </td>
      <td>
        <Verdict health={l.health} />
      </td>
    </tr>
  )
}

interface RuleRowProps {
  rule: Exposure
  names: Map<string, string>
  several: boolean
  onOpen: (id: string) => void
}

function RuleRow({ rule: e, names, several, onOpen }: RuleRowProps) {
  const linked = e.resources.filter((id) => names.has(id))
  const linkedNames = new Set(linked.map((id) => names.get(id)))
  const others = e.used_by.filter((name) => !linkedNames.has(name))
  return (
    <tr>
      <td>
        <span className="name wrap">{e.group_name}</span>
        <div className="sub mono">{e.group_id}</div>
      </td>
      <td className="nowrap">{e.ports}</td>
      <td>
        {linked.map((id) => (
          <button className="linkbtn block" key={id} onClick={() => onOpen(id)}>
            {names.get(id)}
          </button>
        ))}
        {others.slice(0, 3).map((name) => (
          <div className="wrap" key={name}>
            {name}
          </div>
        ))}
        {others.length > 3 && <div className="sub">and {others.length - 3} more</div>}
        {e.used_by.length === 0 && <span className="dimmed">Nothing</span>}
      </td>
      {several && <td className="nowrap">{e.account}</td>}
      <td className="nowrap">{e.region}</td>
      <td>
        <Verdict health={e.health} />
        <div className="sub">{e.issue}</div>
      </td>
    </tr>
  )
}
