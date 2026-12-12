import { cn } from '@/lib/utils'

type Tone = 'brand' | 'ok' | 'warn' | 'crit' | 'info' | 'neutral'

const bar: Record<Tone, string> = {
  brand: 'bg-gradient-to-r from-teal-600 to-teal-400',
  ok: 'bg-gradient-to-r from-ok-500/80 to-ok-400',
  warn: 'bg-gradient-to-r from-warn-500/80 to-warn-400',
  crit: 'bg-gradient-to-r from-crit-500 to-crit-400',
  info: 'bg-gradient-to-r from-blue-600 to-blue-400',
  neutral: 'bg-graphite-600',
}

const cell: Record<Tone, string> = {
  brand: 'bg-teal-400',
  ok: 'bg-ok-400',
  warn: 'bg-warn-400',
  crit: 'bg-crit-400',
  info: 'bg-blue-400',
  neutral: 'bg-graphite-600',
}

export function Progress({
  value,
  tone = 'brand',
  className,
  height = 6,
  label,
}: {
  value: number
  tone?: Tone
  className?: string
  height?: number
  label?: string
}) {
  const v = Math.min(100, Math.max(0, value))
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(v)}
      aria-label={label}
      className={cn('relative w-full overflow-hidden rounded-full bg-graphite-800', className)}
      style={{ height }}
    >
      <div
        className={cn('h-full rounded-full transition-[width] duration-500 ease-out', bar[tone])}
        style={{ width: `${v}%` }}
      />
    </div>
  )
}

export function TickMeter({
  value,
  tones = ['ok', 'warn', 'crit'],
  thresholds = [65, 85],
  cells = 16,
}: {
  value: number
  tones?: Tone[]
  thresholds?: [number, number]
  cells?: number
}) {
  const filled = Math.round((Math.min(100, Math.max(0, value)) / 100) * cells)
  const tone = value > thresholds[1] ? tones[2] : value > thresholds[0] ? tones[1] : tones[0]
  return (
    <div className="flex items-center gap-[3px]" aria-hidden>
      {Array.from({ length: cells }).map((_, i) => (
        <span key={i} className={cn('h-3 w-1 rounded-[1px] transition-colors', i < filled ? cell[tone] : 'bg-graphite-750')} />
      ))}
    </div>
  )
}
