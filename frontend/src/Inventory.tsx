import { X } from 'lucide-react'

import type { Health, Snapshot } from './api'
import { DataTable, Empty, GroupName, PageHeader, Status, TypeTag } from './components'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { Input } from './components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './components/ui/select'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from './components/ui/table'
import { type Filters, HEALTH, HEALTH_ORDER, matches, NO_FILTERS, NOT_TAGGED, severalAccounts } from './lib'

interface Props {
  snapshot: Snapshot
  filters: Filters
  onFilter: (f: Filters) => void
  onOpen: (id: string) => void
}

const unique = (values: string[]) => [...new Set(values)].sort((a, b) => a.localeCompare(b))
const ANY = '__any' // the select cannot hold an empty value, so "no filter" needs one of its own

interface PickProps {
  label: string // what the filter is of, for screen readers
  any: string // what the unfiltered choice says
  value: string
  options: [value: string, label: string][]
  onChange: (value: string) => void
}

function Pick({ label, any, value, options, onChange }: PickProps) {
  return (
    <Select value={value || ANY} onValueChange={(v) => onChange(v === ANY ? '' : v)}>
      <SelectTrigger aria-label={label} className="min-w-36">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ANY}>{any}</SelectItem>
        {options.map(([v, text]) => (
          <SelectItem key={v} value={v}>
            {text}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

export function Inventory({ snapshot, filters, onFilter, onOpen }: Props) {
  const all = snapshot.resources
  const set = (patch: Partial<Filters>) => onFilter({ ...filters, ...patch })
  const types = unique(all.map((r) => r.type))
  const regions = unique(all.map((r) => r.region))
  const several = severalAccounts(all)
  const groupNames = unique(all.flatMap((r) => (r.group ? [r.group] : [])))
  // The type buttons count what the other filters leave, so a button never promises rows it cannot show.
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
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS)
  const tag = snapshot.group_by_tag

  return (
    <>
      <PageHeader title="Inventory">Every resource. Click a row for details.</PageHeader>

      <Card className="gap-0 py-0">
        {/* Filters sit in a hairline bar directly above the table. */}
        <div className="flex flex-wrap items-center gap-2 border-b px-5 py-3">
          {chips.map(([t, n]) => (
            <Button
              key={t}
              size="sm"
              variant={filters.type === t ? 'default' : 'outline'}
              aria-pressed={filters.type === t}
              onClick={() => set({ type: t })}
            >
              {t || 'All'}
              <span className="tabular-nums opacity-60">{n}</span>
            </Button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 border-b px-5 py-3">
          <Input
            className="w-64"
            placeholder="Filter by name"
            aria-label="Filter by name"
            value={filters.q}
            onChange={(e) => set({ q: e.target.value })}
          />
          <Pick
            label={tag}
            any={`Any ${tag.toLowerCase()}`}
            value={filters.group}
            options={[[NOT_TAGGED, 'Not tagged'], ...groupNames.map((g): [string, string] => [g, g])]}
            onChange={(group) => set({ group })}
          />
          <Pick
            label="Health"
            any="Any health"
            value={filters.health}
            options={HEALTH_ORDER.map((h): [string, string] => [h, HEALTH[h].label])}
            onChange={(health) => set({ health: health as Health | '' })}
          />
          {regions.length > 1 && (
            <Pick
              label="Region"
              any="Any region"
              value={filters.region}
              options={regions.map((r): [string, string] => [r, r])}
              onChange={(region) => set({ region })}
            />
          )}
          {filters.linked && (
            <Button size="sm" variant="secondary" onClick={() => set({ linked: '' })} title="Remove this filter">
              No connections
              <X />
            </Button>
          )}
          {filtered && (
            <Button size="sm" variant="ghost" onClick={() => onFilter(NO_FILTERS)}>
              Clear
            </Button>
          )}
          <span className="ml-auto text-xs-400 text-muted-foreground">
            Showing <span className="font-mono text-foreground tabular-nums">{rows.length}</span> of{' '}
            <span className="font-mono text-foreground tabular-nums">{all.length}</span> resources
          </span>
        </div>
        <DataTable>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Name</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>{tag}</TableHead>
              <TableHead>Health</TableHead>
              <TableHead>Status</TableHead>
              {several && <TableHead>Account</TableHead>}
              <TableHead>Region</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow className="cursor-pointer" key={r.id} onClick={() => onOpen(r.id)}>
                <TableCell className="text-s-500">{r.name}</TableCell>
                <TableCell>
                  <TypeTag type={r.type} />
                </TableCell>
                <TableCell>
                  <GroupName group={r.group} />
                </TableCell>
                <TableCell>
                  <Status health={r.health} />
                </TableCell>
                <TableCell className="text-ink-muted">{r.status}</TableCell>
                {several && <TableCell className="text-ink-muted">{r.account}</TableCell>}
                <TableCell className="font-mono text-xs-400 text-ink-muted [&&]:whitespace-nowrap">
                  {r.region}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
        {rows.length === 0 && <Empty>Nothing matches these filters.</Empty>}
      </Card>
    </>
  )
}
