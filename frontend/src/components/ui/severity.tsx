import { cn } from '@/lib/utils'

export type Severity = 'critical' | 'major' | 'minor' | 'info'
export type EventLifecycle = 'open' | 'acknowledged' | 'resolved' | 'false_positive'

export const SEVERITY_META: Record<Severity, { label: string; cls: string; dot: string }> = {
  critical: { label: 'Critical', cls: 'border-crit-500/50 bg-crit-950/60 text-crit-400', dot: 'bg-crit-400' },
  major: { label: 'Major', cls: 'border-warn-500/45 bg-warn-950/55 text-warn-400', dot: 'bg-warn-400' },
  minor: { label: 'Minor', cls: 'border-info-500/45 bg-info-950/55 text-info-400', dot: 'bg-info-400' },
  info: { label: 'Info', cls: 'border-line-strong bg-graphite-800 text-ink-400', dot: 'bg-ink-500' },
}

export const LIFECYCLE_META: Record<EventLifecycle, { label: string; cls: string }> = {
  open: { label: 'Open', cls: 'border-crit-500/45 text-crit-400' },
  acknowledged: { label: 'Acknowledged', cls: 'border-warn-500/45 text-warn-400' },
  resolved: { label: 'Resolved', cls: 'border-ok-500/40 text-ok-400' },
  false_positive: { label: 'False positive', cls: 'border-line-strong text-ink-400' },
}

export function SeverityTag({ severity, className }: { severity: Severity; className?: string }) {
  const m = SEVERITY_META[severity]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10.5px] leading-4 font-semibold tracking-[0.06em] uppercase',
        m.cls,
        className,
      )}
    >
      <span aria-hidden className={cn('size-1.5 rounded-full', m.dot, severity === 'critical' && 'animate-blink')} />
      {m.label}
    </span>
  )
}

export function LifecycleTag({ status, className }: { status: EventLifecycle; className?: string }) {
  const m = LIFECYCLE_META[status]
  return (
    <span
      className={cn(
        'inline-flex items-center rounded border px-1.5 py-0.5 text-[10.5px] leading-4 font-medium tracking-[0.06em] uppercase',
        m.cls,
        className,
      )}
    >
      {m.label}
    </span>
  )
}
