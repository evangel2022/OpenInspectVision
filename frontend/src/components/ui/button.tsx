import * as React from 'react'
import { cn } from '@/lib/utils'

type Variant = 'default' | 'secondary' | 'outline' | 'ghost' | 'destructive'
type Size = 'sm' | 'md' | 'icon' | 'icon-sm'

const base =
  'inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-md text-[13px] font-medium ' +
  'transition-[background-color,border-color,color,box-shadow,opacity] duration-150 ' +
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/60 ' +
  'disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0'

const variants: Record<Variant, string> = {
  default:
    'bg-teal-500 text-graphite-950 font-semibold ring-1 ring-teal-400/50 hover:bg-teal-400 active:bg-teal-600',
  secondary:
    'bg-graphite-800 text-ink-200 border border-line hover:bg-graphite-750 hover:text-ink-100 hover:border-line-strong',
  outline:
    'bg-transparent text-ink-300 border border-line hover:bg-graphite-850 hover:text-ink-100 hover:border-line-strong',
  ghost: 'bg-transparent text-ink-400 hover:bg-graphite-850 hover:text-ink-100',
  destructive: 'bg-crit-500/90 text-white border border-crit-400/40 hover:bg-crit-500',
}

const sizes: Record<Size, string> = {
  sm: 'h-7 px-2.5 text-[12px] [&_svg]:size-3.5',
  md: 'h-[34px] px-3.5',
  icon: 'size-[34px] p-0',
  'icon-sm': 'size-7 p-0 [&_svg]:size-3.5',
}

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  loading?: boolean
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'secondary', size = 'md', loading = false, disabled, children, ...props }, ref) => (
    <button
      ref={ref}
      type={props.type ?? 'button'}
      className={cn(base, variants[variant], sizes[size], className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? (
        <span aria-hidden className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
      ) : null}
      {children}
    </button>
  ),
)
Button.displayName = 'Button'
