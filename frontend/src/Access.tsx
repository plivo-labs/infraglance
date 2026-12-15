import { Globe, Lock, ShieldCheck, TriangleAlert } from 'lucide-react'
import { useState } from 'react'

import type { Exposure, Health, Login, Snapshot } from './api'
import { DataTable, Empty, PageHeader, Section, Stat, Stats, StatusTag, TextButton } from './components'
import { Badge } from './components/ui/badge'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from './components/ui/table'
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

const Verdict = ({ health }: { health: Health }) => <StatusTag health={health}>{VERDICT[health]}</StatusTag>

const INTRO = 'Who can get into your accounts, and what can be reached from the internet'

export function AccessPage({ snapshot, now, onOpen }: Props) {
  const access = snapshot.access
  const [kind, setKind] = useState<Login['kind'] | ''>('')
  const [showUnused, setShowUnused] = useState(false)

  if (!access) {
    return (
      <>
        <PageHeader title="Access">{INTRO}</PageHeader>
        <Card className="py-0">
          <Empty>Access is switched off in the configuration (access: false).</Empty>
        </Card>
      </>
    )
  }

  const several = severalAccounts([...access.logins, ...access.exposures])
  const logins = [...access.logins].sort((a, b) => byRisk(a, b) || a.name.localeCompare(b.name))
  const kinds = KIND_ORDER.filter((k) => logins.some((l) => l.kind === k))
  const shownLogins = logins.filter((l) => !kind || l.kind === kind)
  const admins = logins.filter((l) => l.admin)
  const flagged = logins.filter((l) => l.health === 'bad' || l.health === 'warn')
  const atRisk = logins.filter((l) => l.health === 'bad').length

  const rules = [...access.exposures].sort((a, b) => byRisk(a, b) || a.group_name.localeCompare(b.group_name))
  const unused = rules.filter((e) => e.health === 'off')
  const reachable = rules.filter((e) => e.public)
  const risky = rules.filter((e) => e.health === 'bad' || e.health === 'warn')
  const shownRules = showUnused ? rules : rules.filter((e) => e.health !== 'off')
  const names = new Map(snapshot.resources.map((r) => [r.id, r.name]))

  return (
    <>
      <PageHeader title="Access">{INTRO}</PageHeader>

      <Stats>
        <Stat label="Can get in" value={logins.length} sub="people, other accounts and systems" icon={Lock} />
        <Stat label="Administrators" value={admins.length} sub="hold full control of the account" icon={ShieldCheck} />
        <Stat
          label="Logins to review"
          value={flagged.length}
          sub={`${atRisk} at risk, ${flagged.length - atRisk} to review`}
          icon={TriangleAlert}
          tone={flagged.length ? (atRisk ? 'bad' : 'warn') : 'ok'}
        />
        <Stat
          label="Reachable from the internet"
          value={reachable.length}
          sub={`open firewall rules in use, ${risky.length} to review`}
          icon={Globe}
          tone={risky.some((e) => e.health === 'bad') ? 'bad' : risky.length ? 'warn' : 'ok'}
        />
      </Stats>

      <Section
        title="Who can get in"
        count={logins.length}
        hint="people, other accounts and systems that can sign in or assume a role"
        className="mb-4"
      >
        <div className="flex flex-wrap items-center gap-2 border-b px-5 py-3">
          {(['', ...kinds] as const).map((k) => (
            <Button
              key={k}
              size="sm"
              variant={kind === k ? 'default' : 'outline'}
              aria-pressed={kind === k}
              onClick={() => setKind(k)}
            >
              {k ? KIND[k] : 'All'}
              <span className="tabular-nums opacity-60">
                {k ? logins.filter((l) => l.kind === k).length : logins.length}
              </span>
            </Button>
          ))}
        </div>
        <div className="max-h-[560px] overflow-y-auto">
          <DataTable>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-1/3">Name</TableHead>
                {several && <TableHead>Account</TableHead>}
                <TableHead>Type</TableHead>
                <TableHead>Gets in with</TableHead>
                <TableHead>Last used</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shownLogins.map((l) => (
                <LoginRow key={l.id} login={l} now={now} several={several} />
              ))}
            </TableBody>
          </DataTable>
        </div>
        <div className="border-t px-5 py-3 text-xs-400 text-muted-foreground">
          {access.service_roles} more roles can only be used by AWS services and are not listed.
          {kinds.includes('sso') &&
            " Single sign-on rows are permission sets: who holds each one is managed in the organisation's identity centre and cannot be seen from inside the account."}
        </div>
      </Section>

      <Section
        title="Open to the internet"
        count={rules.length - unused.length}
        hint="firewall (security group) rules that admit any address"
      >
        <DataTable>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Security group</TableHead>
              <TableHead>Ports</TableHead>
              <TableHead>Used by</TableHead>
              {several && <TableHead>Account</TableHead>}
              <TableHead>Region</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shownRules.map((e) => (
              <RuleRow
                key={`${e.account}/${e.region}/${e.id}`}
                rule={e}
                names={names}
                several={several}
                onOpen={onOpen}
              />
            ))}
          </TableBody>
        </DataTable>
        {shownRules.length === 0 && <Empty>No security group in use admits any address.</Empty>}
        {unused.length > 0 && (
          <div className="border-t px-5 py-3 text-xs-400 text-muted-foreground">
            {unused.length} more open {unused.length === 1 ? 'rule is' : 'rules are'} in security groups that nothing
            uses.{' '}
            <TextButton onClick={() => setShowUnused(!showUnused)}>{showUnused ? 'Hide them' : 'Show them'}</TextButton>
          </div>
        )}
      </Section>
    </>
  )
}

function LoginRow({ login: l, now, several }: { login: Login; now: number; several: boolean }) {
  return (
    <TableRow>
      <TableCell>
        <span className="text-s-500">{l.name}</span>
        {l.admin && (
          <Badge variant="outline" className="ml-2 border-brand-text/40 text-brand-text">
            Admin
          </Badge>
        )}
        {l.issues.length > 0 && <div className="mt-0.5 text-xs-400 text-muted-foreground">{l.issues.join(', ')}</div>}
      </TableCell>
      {several && <TableCell className="text-ink-muted">{l.account}</TableCell>}
      <TableCell>
        <Badge variant="secondary" className="text-ink-muted">
          {KIND[l.kind]}
        </Badge>
      </TableCell>
      <TableCell className="text-ink-muted">{l.via}</TableCell>
      <TableCell
        className="text-ink-muted [&&]:whitespace-nowrap"
        title={l.last_used ? new Date(l.last_used).toLocaleString() : undefined}
      >
        {lastUsed(l.last_used, now)}
      </TableCell>
      <TableCell>
        <Verdict health={l.health} />
      </TableCell>
    </TableRow>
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
    <TableRow>
      <TableCell>
        <span className="text-s-500">{e.group_name}</span>
        <div className="mt-0.5 font-mono text-xs-400 text-muted-foreground">{e.group_id}</div>
      </TableCell>
      <TableCell className="font-mono tabular-nums [&&]:whitespace-nowrap">{e.ports}</TableCell>
      <TableCell>
        {linked.map((id) => (
          <TextButton className="block text-left" key={id} onClick={() => onOpen(id)}>
            {names.get(id)}
          </TextButton>
        ))}
        {others.slice(0, 3).map((name) => (
          <div key={name}>{name}</div>
        ))}
        {others.length > 3 && <div className="text-xs-400 text-muted-foreground">and {others.length - 3} more</div>}
        {e.used_by.length === 0 && <span className="text-muted-foreground">Nothing</span>}
      </TableCell>
      {several && <TableCell className="text-ink-muted">{e.account}</TableCell>}
      <TableCell className="font-mono text-xs-400 text-ink-muted [&&]:whitespace-nowrap">{e.region}</TableCell>
      <TableCell>
        <Verdict health={e.health} />
        <div className="mt-1 text-xs-400 text-muted-foreground">{e.issue}</div>
      </TableCell>
    </TableRow>
  )
}
