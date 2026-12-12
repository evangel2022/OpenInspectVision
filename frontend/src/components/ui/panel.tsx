import * as React from 'react'
import { cn } from '@/lib/utils'

export interface PanelProps extends React.HTMLAttributes<HTMLElement> {
  as?: 'section' | 'div' | 'article'
  edge?: boolean
}

export function Panel({ className, as: Tag = 'section', edge = false, ...props }: PanelProps) {
  return (
    <Tag
      className={cn(
        'relative flex min-w-0 flex-col rounded-lg border border-line bg-graphite-900/70',
        'shadow-[0_1px_0_oklch(1_0_0/0.03)_inset,0_8px_24px_-20px_oklch(0_0_0/0.8)]',
        edge && 'border-line-strong',
        className,
      )}
      {...props}
    />
  )
}

export function PanelHeader({
  title,
  subtitle,
  icon,
  actions,
  className,
  dense = false,
}: {
  title: React.ReactNode
  subtitle?: React.ReactNode
  icon?: React.ReactNode
  actions?: React.ReactNode
  className?: string
  dense?: boolean
}) {
  return (
    <header
      className={cn(
        'flex items-center justify-between gap-3 border-b border-line-soft',
        dense ? 'px-3 py-2' : 'px-4 py-2.5',
        className,
      )}
    >
      <div className="flex min-w-0 items-center gap-2.5">
        {icon ? <span className="text-ink-500 [&_svg]:size-4">{icon}</span> : null}
        <div className="min-w-0">
          <h2 className="truncate text-[12.5px] font-semibold tracking-[0.06em] text-ink-200 uppercase">{title}</h2>
          {subtitle ? <p className="truncate text-[11.5px] text-ink-500">{subtitle}</p> : null}
        </div>
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
    </header>
  )
}

export function PanelBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('flex-1 p-4', className)} {...props} />
}
