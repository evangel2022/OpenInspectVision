import { cn } from '@/lib/utils'

const TONES = {
  default: 'border-line-strong bg-graphite-800 text-ink-300',
  brand: 'border-teal-600/45 bg-teal-950/60 text-teal-300',
  ok: 'border-ok-500/35 bg-ok-950/55 text-ok-400',
  warn: 'border-warn-500/35 bg-warn-950/55 text-warn-400',
  crit: 'border-crit-500/45 bg-crit-950/60 text-crit-400',
  info: 'border-info-500/35 bg-info-950/55 text-info-400',
  muted: 'border-line-soft bg-graphite-900 text-ink-500',
} as const

export type BadgeTone = keyof typeof TONES

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone
  dot?: boolean
  mono?: boolean
}

export function Badge({ className, tone = 'default', dot, mono, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10.5px] leading-4 font-medium tracking-[0.05em] whitespace-nowrap uppercase',
        mono && 'font-mono tracking-[0.03em] normal-case',
        TONES[tone],
        className,
      )}
      {...props}
    >
      {dot ? <span aria-hidden className="size-1.5 rounded-full bg-current" /> : null}
      {children}
    </span>
  )
}

export function StatusDot({ tone = 'default', pulse = false }: { tone?: BadgeTone; pulse?: boolean }) {
  const color: Record<BadgeTone, string> = {
    default: 'bg-ink-500',
    brand: 'bg-teal-400',
    ok: 'bg-ok-400',
    warn: 'bg-warn-400',
    crit: 'bg-crit-400',
    info: 'bg-info-400',
    muted: 'bg-graphite-600',
  }
  return (
    <span className="relative inline-flex size-2">
      {pulse ? (
        <span aria-hidden className={cn('absolute inline-flex size-full animate-ping rounded-full opacity-50', color[tone])} />
      ) : null}
      <span className={cn('relative inline-flex size-2 rounded-full', color[tone])} />
    </span>
  )
}
