import { cn } from '@/lib/utils'
import { Info, TriangleAlert } from 'lucide-react'

export function Callout({
  tone = 'info',
  title,
  children,
  className,
}: {
  tone?: 'info' | 'warn' | 'ok'
  title: React.ReactNode
  children?: React.ReactNode
  className?: string
}) {
  const map = {
    info: { wrap: 'border-info-500/30 bg-info-950/40', icon: 'text-info-400', Icon: Info },
    warn: { wrap: 'border-warn-500/35 bg-warn-950/40', icon: 'text-warn-400', Icon: TriangleAlert },
    ok: { wrap: 'border-ok-500/30 bg-ok-950/35', icon: 'text-ok-400', Icon: Info },
  }[tone]
  return (
    <div className={cn('flex gap-2.5 rounded-md border px-3 py-2.5', map.wrap, className)}>
      <map.Icon className={cn('mt-0.5 size-4 shrink-0', map.icon)} aria-hidden />
      <div className="min-w-0 text-[12px] leading-relaxed text-ink-300">
        <p className="font-semibold text-ink-200">{title}</p>
        {children ? <div className="mt-0.5 text-ink-400">{children}</div> : null}
      </div>
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode
  title: string
  description?: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      {icon ? <div className="text-ink-600 [&_svg]:size-8">{icon}</div> : null}
      <p className="text-[13px] font-medium text-ink-300">{title}</p>
      {description ? <p className="max-w-sm text-[12px] text-ink-500">{description}</p> : null}
      {action}
    </div>
  )
}
