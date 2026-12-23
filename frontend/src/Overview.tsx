import { ChevronRight, Layers, Link2, Tag, TriangleAlert } from 'lucide-react'

import type { Health, Snapshot } from './api'
import {
  DataTable,
  Empty,
  HealthBar,
  HealthRing,
  NUM,
  PageHeader,
  Section,
  Stat,
  Stats,
  Status,
  StatusDot,
  TextButton,
  TypeTag,
} from './components'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from './components/ui/table'
import { count, type Filters, groups, HEALTH, NO_FILTERS, NOT_TAGGED, type TrendDay, usd } from './lib'
import { cn } from './lib/utils'
import { Trend } from './Trend'

interface Props {
  snapshot: Snapshot
  days: TrendDay[] // the history, oldest first
  onFilter: (f: Filters) => void
  onOpen: (id: string) => void
  onMap: () => void
  onHistory: () => void
}

const ATTENTION_LIMIT = 6
const RING_ORDER: Health[] = ['ok', 'warn', 'bad', 'off']
const ROW =
  'flex w-full items-center gap-3 px-5 text-left transition-colors duration-(--duration-fast) outline-none hover:bg-surface focus-visible:bg-surface disabled:pointer-events-none disabled:opacity-50'

export function Overview({ snapshot, days, onFilter, onOpen, onMap, onHistory }: Props) {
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
  const down = count(all, 'bad')

  return (
    <>
      <PageHeader title="Overview">Everything in your accounts at a glance</PageHeader>

      <Stats>
        <Stat
          label="Resources"
          value={all.length.toLocaleString()}
          sub={`in ${byGroup.length} ${byGroup.length === 1 ? 'group' : 'groups'}`}
          icon={Layers}
          onClick={() => onFilter(NO_FILTERS)}
        />
        <Stat
          label="Need attention"
          value={problems.length.toLocaleString()}
          sub={`${down} down, ${count(all, 'warn')} degraded`}
          icon={TriangleAlert}
          tone={problems.length ? (down ? 'bad' : 'warn') : 'ok'}
          onClick={() => health(down ? 'bad' : 'warn')}
        />
        <Stat
          label="Not tagged"
          value={untagged.length.toLocaleString()}
          sub={`no "${tag}" tag`}
          icon={Tag}
          tone={untagged.length ? 'warn' : 'ok'}
          onClick={() => onFilter({ ...NO_FILTERS, group: NOT_TAGGED })}
        />
        <Stat
          label="Connections"
          value={snapshot.connections.length.toLocaleString()}
          sub="links between resources"
          icon={Link2}
          onClick={onMap}
        />
      </Stats>

      <Trend days={days} onHistory={onHistory} />

      <div className="mb-6 grid gap-4 xl:grid-cols-3">
        <Section title="Health">
          <div className="flex flex-col items-center gap-4 py-5">
            <HealthRing resources={all} onPick={health} />
            <ul className="w-full">
              {RING_ORDER.map((h) => (
                <li key={h}>
                  <button className={cn(ROW, 'h-9')} onClick={() => health(h)} disabled={count(all, h) === 0}>
                    <StatusDot health={h} />
                    <span className="flex-1 text-s-400">{HEALTH[h].label}</span>
                    <span className="font-mono text-s-500 tabular-nums">{count(all, h)}</span>
                    <span className="w-10 text-right font-mono text-xs-400 text-muted-foreground tabular-nums">
                      {percent(count(all, h))}%
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </Section>

        <Section title="By type">
          <ul className="py-2">
            {types.map((t) => (
              <li key={t.type}>
                <button className={cn(ROW, 'h-11')} onClick={() => onFilter({ ...NO_FILTERS, type: t.type })}>
                  <span className="w-12">
                    <TypeTag type={t.type} />
                  </span>
                  <span className="flex-1">
                    {/* The bar's length is the type's size beside the largest type. */}
                    <span className="block" style={{ width: `${(t.resources.length / largest) * 100}%` }}>
                      <HealthBar resources={t.resources} />
                    </span>
                  </span>
                  <span className="w-8 text-right font-mono text-s-500 tabular-nums">{t.resources.length}</span>
                </button>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Needs attention" count={problems.length}>
          <ul>
            {problems.slice(0, ATTENTION_LIMIT).map((r) => (
              <li key={r.id} className="border-b last:border-b-0">
                <button className={cn(ROW, 'py-2.5')} onClick={() => onOpen(r.id)}>
                  <StatusDot health={r.health} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-s-500">{r.name}</span>
                    <span className="block truncate text-xs-400 text-muted-foreground">{r.issue ?? r.status}</span>
                  </span>
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
          {problems.length > ATTENTION_LIMIT && (
            <div className="border-t px-5 py-3 text-s-400">
              <TextButton onClick={() => health(down ? 'bad' : 'warn')}>
                See all {problems.length} in Inventory
              </TextButton>
            </div>
          )}
          {problems.length === 0 && (
            <Empty>
              <StatusDot health="ok" className="mr-2" />
              Nothing is {HEALTH.bad.label.toLowerCase()} or degraded.
            </Empty>
          )}
          {snapshot.unmatched_alarms.length > 0 && (
            <div className="border-t px-5 py-4">
              <div className="text-label text-muted-foreground">
                Other firing alarms ({snapshot.unmatched_alarms.length})
              </div>
              <p className="mt-1 text-xs-400 text-muted-foreground">These belong to nothing Infraglance collects.</p>
              <ul className="mt-2 space-y-1 text-s-400">
                {snapshot.unmatched_alarms.map((a) => (
                  <li key={a} className="break-words">
                    {a}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Section>
      </div>

      <Section title={`By ${tag}`} count={byGroup.length} hint="Click a row to see its resources">
        <DataTable>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>{tag}</TableHead>
              <TableHead className="text-right">Resources</TableHead>
              <TableHead>Health</TableHead>
              <TableHead className="w-1/4">Breakdown</TableHead>
              {spend && <TableHead className="text-right">Cost this month</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {byGroup.map((g) => (
              <TableRow
                key={g.name}
                className="cursor-pointer"
                onClick={() => onFilter({ ...NO_FILTERS, group: g.name })}
              >
                <TableCell className="text-s-500">{g.name}</TableCell>
                <TableCell className={NUM}>{g.resources.length}</TableCell>
                <TableCell>
                  <Status health={g.worst} />
                </TableCell>
                <TableCell>
                  <HealthBar resources={g.resources} />
                </TableCell>
                {spend && (
                  <TableCell className={cn(NUM, !spend.has(g.name) && 'text-muted-foreground')}>
                    {spend.has(g.name) ? usd(spend.get(g.name)!) : '-'}
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
        {byGroup.length === 0 && <Empty>No resource carries the "{tag}" tag.</Empty>}
      </Section>
    </>
  )
}
