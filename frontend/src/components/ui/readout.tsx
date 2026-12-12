import { cn } from '@/lib/utils'

export function Readout({
  label,
  value,
  unit,
  target,
  direction = 'higher',
  tone = 'neutral',
  className,
  hint,
}: {
  label: string
  value: string | number
  unit?: string
  target?: number
  direction?: 'higher' | 'lower'
  tone?: 'ok' | 'warn' | 'crit' | 'neutral' | 'brand'
  className?: string
  hint?: string
}) {
  const color = {
    ok: 'text-ok-400',
    warn: 'text-warn-400',
    crit: 'text-crit-400',
    neutral: 'text-ink-100',
    brand: 'text-teal-300',
  }[tone]
  return (
    <div className={cn('flex min-w-0 flex-col gap-0.5', className)} title={hint}>
      <span className="truncate text-[10px] font-medium tracking-[0.1em] text-ink-600 uppercase">{label}</span>
      <span className="flex items-baseline gap-1">
        <span className={cn('font-mono text-[19px] leading-6 font-semibold tabular', color)}>{value}</span>
        {unit ? <span className="text-[11px] text-ink-500">{unit}</span> : null}
      </span>
      {target !== undefined ? (
        <span className="text-[10px] text-ink-600">
          target {direction === 'higher' ? '≥' : '≤'} {target}
          {unit}
        </span>
      ) : null}
    </div>
  )
}
