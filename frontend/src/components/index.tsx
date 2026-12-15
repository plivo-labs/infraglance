import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Health, Resource } from '../api'
import { count, HEALTH } from '../lib'
import { cn } from '../lib/utils'
import { Badge } from './ui/badge'
import { Card } from './ui/card'
import { Table } from './ui/table'

/** A status is a mark: one colour per state, used for dots, bars and state text. Never a painted region. */
const DOT: Record<Health, string> = {
  ok: 'bg-status-success',
  warn: 'bg-status-warning',
  bad: 'bg-status-danger',
  off: 'bg-status-neutral',
}
/** The same mark at a 12% wash with the mark as text: one recipe for light and dark. */
const TAG: Record<Health, string> = {
  ok: 'bg-status-success/[0.12] text-status-success',
  warn: 'bg-status-warning/[0.12] text-status-warning',
  bad: 'bg-status-danger/[0.12] text-status-danger',
  off: 'bg-status-neutral/[0.12] text-ink-muted',
}
const STROKE: Record<Health, string> = {
  ok: 'stroke-status-success',
  warn: 'stroke-status-warning',
  bad: 'stroke-status-danger',
  off: 'stroke-status-neutral',
}
export const FILL: Record<Health, string> = {
  ok: 'fill-status-success',
  warn: 'fill-status-warning',
  bad: 'fill-status-danger',
  off: 'fill-status-neutral',
}

export function StatusDot({ health, className }: { health: Health; className?: string }) {
  return <i aria-hidden="true" className={cn('inline-block size-2 shrink-0 rounded-full', DOT[health], className)} />
}

/** Every status has a colour and a word: colour is never the only signal. */
export function StatusTag({ health, children }: { health: Health; children: ReactNode }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded px-2.5 py-0.5 text-xs-600 whitespace-nowrap',
        TAG[health],
      )}
    >
      <StatusDot health={health} className="size-1.5" />
      {children}
    </span>
  )
}

export function Status({ health }: { health: Health }) {
  return <StatusTag health={health}>{HEALTH[health].label}</StatusTag>
}

export function TypeTag({ type }: { type: string }) {
  return (
    <Badge variant="secondary" className="text-ink-muted">
      {type}
    </Badge>
  )
}

export function GroupName({ group }: { group: string | null }) {
  return group ? <>{group}</> : <StatusTag health="warn">Not tagged</StatusTag>
}

const SEGMENTS: Health[] = ['ok', 'warn', 'bad', 'off']

/** A thin bar split by how many resources are in each state. */
export function HealthBar({ resources, className }: { resources: Resource[]; className?: string }) {
  const parts = SEGMENTS.map((h) => [h, count(resources, h)] as const).filter(([, n]) => n > 0)
  return (
    <div
      className={cn('flex h-1.5 w-full min-w-6 gap-0.5', className)}
      title={parts.map(([h, n]) => `${n} ${HEALTH[h].label.toLowerCase()}`).join(', ')}
    >
      {parts.map(([h, n]) => (
        <i key={h} className={cn('min-w-1 rounded-full', DOT[h])} style={{ flex: n }} />
      ))}
    </div>
  )
}

const R = 54 // ring radius
const RING = 2 * Math.PI * R
const SLIT = 3 // gap between segments, in the same units as the ring's length

/** How all resources split by health: a ring with the total in the middle. Each segment filters the inventory. */
export function HealthRing({ resources, onPick }: { resources: Resource[]; onPick: (h: Health) => void }) {
  const parts = SEGMENTS.map((h) => [h, count(resources, h)] as const).filter(([, n]) => n > 0)
  const total = resources.length
  const slit = parts.length > 1 ? SLIT : 0
  let start = 0
  return (
    <svg className="size-40 shrink-0" viewBox="0 0 132 132" role="img" aria-label={`${total} resources by health`}>
      <circle className="fill-none stroke-surface-2" strokeWidth="10" cx="66" cy="66" r={R} />
      {parts.map(([h, n]) => {
        const length = (n / total) * RING
        const seg = (
          <circle
            key={h}
            className={cn('origin-center -rotate-90 cursor-pointer fill-none hover:opacity-80', STROKE[h])}
            strokeWidth="10"
            cx="66"
            cy="66"
            r={R}
            strokeDasharray={`${Math.max(0.5, length - slit)} ${RING}`}
            strokeDashoffset={-start}
            onClick={() => onPick(h)}
          >
            <title>{`${n} ${HEALTH[h].label.toLowerCase()}, ${Math.round((n / total) * 100)}%`}</title>
          </circle>
        )
        start += length
        return seg
      })}
      <text className="fill-foreground font-mono text-[26px] font-medium" x="66" y="70" textAnchor="middle">
        {total}
      </text>
      <text
        className="fill-muted-foreground font-mono text-[8px] tracking-[0.08em] uppercase"
        x="66"
        y="85"
        textAnchor="middle"
      >
        resources
      </text>
    </svg>
  )
}

/** The page's one title, with a line under it saying what the page is for. */
export function PageHeader({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-h1-500">{title}</h1>
      <p className="mt-1 text-ink-muted">{children}</p>
    </div>
  )
}

interface StatProps {
  label: string
  value: ReactNode
  sub: string
  icon: LucideIcon
  tone?: Health // set when the number itself is good or bad news
  onClick?: () => void
}

/** One headline number. The figure is mono so digits line up; the mark beside the note carries its state. */
export function Stat({ label, value, sub, icon: Icon, tone, onClick }: StatProps) {
  const body = (
    <>
      <span className="flex items-center justify-between gap-2">
        <span className="text-label text-muted-foreground">{label}</span>
        <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
      </span>
      <span className="mt-3 block font-mono text-[26px] leading-8 font-medium tabular-nums">{value}</span>
      <span className="mt-1 flex items-center gap-2 text-xs-400 text-muted-foreground">
        {tone && <StatusDot health={tone} />}
        {sub}
      </span>
    </>
  )
  const box = 'block rounded border bg-card p-5 text-left'
  return onClick ? (
    <button
      className={cn(
        box,
        'transition-colors duration-(--duration-fast) outline-none hover:border-border-strong focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
      )}
      onClick={onClick}
    >
      {body}
    </button>
  ) : (
    <div className={box}>{body}</div>
  )
}

export function Stats({ children }: { children: ReactNode }) {
  return <div className="mb-6 grid grid-cols-2 gap-4 xl:grid-cols-4">{children}</div>
}

interface SectionProps {
  title: ReactNode
  count?: number
  hint?: ReactNode
  action?: ReactNode
  className?: string
  children: ReactNode
}

/** A card with a titled header row. Depth is the hairline; nothing here carries a shadow. */
export function Section({ title, count, hint, action, className, children }: SectionProps) {
  return (
    <Card className={cn('gap-0 py-0', className)}>
      <div className="flex min-h-14 items-center gap-3 border-b px-5 py-3">
        <h2 className="text-h4-500">{title}</h2>
        {count !== undefined && (
          <Badge variant="secondary" className="text-ink-muted tabular-nums">
            {count}
          </Badge>
        )}
        {hint && <span className="ml-auto text-right text-xs-400 text-muted-foreground">{hint}</span>}
        {action && <span className={hint ? '' : 'ml-auto'}>{action}</span>}
      </div>
      {children}
    </Card>
  )
}

/** The house table: mono uppercase headers, 13px rows, a hairline per row. */
export function DataTable({ className, ...props }: React.ComponentProps<typeof Table>) {
  return (
    <Table
      className={cn(
        // Cells wrap: one long value must not push the last columns out of the card.
        'text-s-400 [&_td]:px-4 [&_td]:py-3 [&_td]:wrap-anywhere [&_td]:whitespace-normal [&_td:first-child]:pl-5 [&_td:last-child]:pr-5 [&_th]:px-4 [&_th:first-child]:pl-5 [&_th:last-child]:pr-5',
        className,
      )}
      {...props}
    />
  )
}

/** Right-aligned mono figures, so a column of numbers lines up. */
export const NUM = 'text-right font-mono tabular-nums [&&]:whitespace-nowrap'

/** A note that something needs a look. The state is a 2px bar and a mark, not a painted panel. */
export function Notice({ health, children }: { health: Health; children: ReactNode }) {
  const bar: Record<Health, string> = {
    ok: 'border-l-status-success',
    warn: 'border-l-status-warning',
    bad: 'border-l-status-danger',
    off: 'border-l-status-neutral',
  }
  return (
    <div className={cn('flex gap-3 rounded border border-l-2 bg-surface px-4 py-3 text-s-400', bar[health])}>
      <StatusDot health={health} className="mt-1.5" />
      <div className="min-w-0 flex-1 break-words">{children}</div>
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-5 py-10 text-center text-s-400 text-muted-foreground">{children}</div>
}

/** A small mono heading inside a panel: the section kicker, in its quiet product form. */
export function Kicker({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mt-6 mb-2 flex items-center justify-between gap-3">
      <span className="text-label text-muted-foreground">{children}</span>
      {action}
    </div>
  )
}

/** Name and value pairs. */
export function Facts({ rows }: { rows: [name: ReactNode, value: ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,5fr)] gap-x-4 gap-y-2 text-s-400">
      {rows.map(([name, value], i) => (
        <div key={i} className="contents">
          <dt className="min-w-0 wrap-anywhere text-muted-foreground">{name}</dt>
          <dd className="min-w-0 wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** A link in the text's own voice: blue that lifts on dark, underlined on hover. */
export function TextButton({ className, ...props }: React.ComponentProps<'button'>) {
  return (
    <button
      className={cn(
        'text-brand-text underline-offset-4 outline-none hover:underline focus-visible:underline',
        className,
      )}
      {...props}
    />
  )
}

interface LinkedProps {
  resource: Resource
  out: boolean
  label: string
  inferred: boolean
  onClick: () => void
}

/** One connection of a resource: which way it runs, what is at the other end, and why they are linked. */
export function Linked({ resource: r, out, label, inferred, onClick }: LinkedProps) {
  return (
    <button
      className="flex w-full items-center gap-3 border-b px-1 py-2.5 text-left transition-colors duration-(--duration-fast) outline-none last:border-b-0 hover:bg-surface focus-visible:bg-surface"
      onClick={onClick}
    >
      <span className="font-mono text-muted-foreground" aria-label={out ? 'to' : 'from'}>
        {out ? '→' : '←'}
      </span>
      <StatusDot health={r.health} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-s-500">{r.name}</span>
        <span className="block truncate text-xs-400 text-muted-foreground">
          {label}
          {inferred ? ', inferred' : ''}
        </span>
      </span>
      <TypeTag type={r.type} />
    </button>
  )
}
