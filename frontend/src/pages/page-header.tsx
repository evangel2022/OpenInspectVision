import { cn } from '@/lib/utils'

export function PageHeader({
  title,
  description,
  badges,
  actions,
  className,
}: {
  title: string
  description?: string
  badges?: React.ReactNode
  actions?: React.ReactNode
  className?: string
}) {
  return (
    <header className={cn('flex flex-wrap items-end justify-between gap-x-4 gap-y-2', className)}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-[19px] leading-7 font-semibold tracking-[-0.01em] text-ink-100">{title}</h1>
          {badges}
        </div>
        {description ? <p className="mt-0.5 text-[12.5px] text-ink-500">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-1.5">{actions}</div> : null}
    </header>
  )
}
