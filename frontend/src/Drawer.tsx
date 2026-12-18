import type { Resource, Snapshot } from './api'
import { Facts, GroupName, Kicker, Linked, Notice, Status, TextButton, TypeTag } from './components'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from './components/ui/sheet'
import { label, UPDATED, when } from './lib'
import { Metrics } from './Metrics'

interface Props {
  resource: Resource | null
  snapshot: Snapshot
  onOpen: (id: string) => void
  onClose: () => void
  onShowOnMap: (id: string) => void
}

/** Everything known about one resource, sliding in from the right. */
export function Drawer({ resource: r, snapshot, onOpen, onClose, onShowOnMap }: Props) {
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

  const date = (iso: string) => when(iso).join(', ')
  const dates: [string, string][] = r
    ? [
        ...(r.created_at ? [['Created', date(r.created_at)] as [string, string]] : []),
        ...(r.updated_at ? [[UPDATED[r.type] ?? 'Updated', date(r.updated_at)] as [string, string]] : []),
      ]
    : []

  return (
    <Sheet open={!!r} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-[480px] gap-0 sm:max-w-[480px]">
        {r && (
          <>
            <SheetHeader className="border-b px-6 py-5 pr-12">
              <SheetTitle className="font-display break-words">{r.name}</SheetTitle>
              <SheetDescription asChild>
                <div className="flex items-center gap-2">
                  <TypeTag type={r.type} />
                  <Status health={r.health} />
                </div>
              </SheetDescription>
            </SheetHeader>
            <div className="flex-1 overflow-y-auto px-6 py-5">
              <Facts
                rows={[
                  ['Status', r.status],
                  [snapshot.group_by_tag, <GroupName group={r.group} />],
                  ['Account', r.account],
                  ['Region', r.region],
                  ...dates,
                ]}
              />

              {r.issue && (
                <div className="mt-4">
                  <Notice health={r.health}>{r.issue}</Notice>
                </div>
              )}

              {r.alarms.length > 0 && (
                <>
                  <Kicker>Firing alarms ({r.alarms.length})</Kicker>
                  <ul className="space-y-1 text-s-400">
                    {r.alarms.map((a) => (
                      <li key={a} className="break-words">
                        {a}
                      </li>
                    ))}
                  </ul>
                </>
              )}

              {r.metrics.length > 0 && (
                <>
                  <Kicker>Last 24 hours</Kicker>
                  <Metrics metrics={r.metrics} until={snapshot.collected_at} />
                </>
              )}

              {details.length > 0 && (
                <>
                  <Kicker>Details</Kicker>
                  <Facts rows={details.map(([k, v]) => [label(k), v])} />
                </>
              )}

              {links.length > 0 && (
                <>
                  <Kicker
                    action={
                      <TextButton className="text-xs-500" onClick={() => onShowOnMap(r.id)}>
                        View on map
                      </TextButton>
                    }
                  >
                    Connections ({links.length})
                  </Kicker>
                  <div className="rounded border px-2">
                    {links.map((c) => (
                      <Linked
                        key={`${c.source}>${c.target}`}
                        resource={c.other!}
                        out={c.out}
                        label={c.label}
                        inferred={c.inferred}
                        onClick={() => onOpen(c.other!.id)}
                      />
                    ))}
                  </div>
                </>
              )}

              {tags.length > 0 && (
                <>
                  <Kicker>Tags ({tags.length})</Kicker>
                  <Facts rows={tags} />
                </>
              )}

              <Kicker>Identifier</Kicker>
              <div className="rounded border bg-code p-3 font-mono text-xs-400 break-all text-code-foreground">
                {r.id}
              </div>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
