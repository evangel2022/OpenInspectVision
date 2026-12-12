import { cn } from '@/lib/utils'
import type { TaskStatus } from '@/lib/types'

const META: Record<TaskStatus, { label: string; cls: string; dot: string }> = {
  scheduled: { label: 'Scheduled', cls: 'border-line-strong text-ink-400', dot: 'bg-ink-500' },
  running: { label: 'Running', cls: 'border-teal-600/50 bg-teal-950/50 text-teal-300', dot: 'bg-teal-400' },
  paused: { label: 'Paused', cls: 'border-warn-500/40 bg-warn-950/40 text-warn-400', dot: 'bg-warn-400' },
  completed: { label: 'Completed', cls: 'border-ok-500/40 bg-ok-950/40 text-ok-400', dot: 'bg-ok-400' },
  failed: { label: 'Failed', cls: 'border-crit-500/50 bg-crit-950/50 text-crit-400', dot: 'bg-crit-400' },
  cancelled: { label: 'Cancelled', cls: 'border-line-strong text-ink-500', dot: 'bg-ink-600' },
}

export function TaskStatusTag({ status, className }: { status: TaskStatus; className?: string }) {
  const m = META[status]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10.5px] leading-4 font-medium tracking-[0.06em] uppercase',
        m.cls,
        className,
      )}
    >
      <span aria-hidden className={cn('size-1.5 rounded-full', m.dot, status === 'running' && 'animate-blink')} />
      {m.label}
    </span>
  )
}
