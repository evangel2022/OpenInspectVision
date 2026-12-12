import * as React from 'react'
import { cn } from '@/lib/utils'

export type InputProps = React.InputHTMLAttributes<HTMLInputElement>

export const Input = React.forwardRef<HTMLInputElement, InputProps>(({ className, ...props }, ref) => (
  <input
    ref={ref}
    className={cn(
      'h-[34px] w-full rounded-md border border-line bg-graphite-925 px-2.5 text-[13px] text-ink-100',
      'placeholder:text-ink-600 transition-colors',
      'hover:border-line-strong focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-600/25',
      'disabled:cursor-not-allowed disabled:opacity-50',
      className,
    )}
    {...props}
  />
))
Input.displayName = 'Input'

export type SelectProps = React.SelectHTMLAttributes<HTMLSelectElement>

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(({ className, children, ...props }, ref) => (
  <select
    ref={ref}
    className={cn(
      'h-[34px] w-full appearance-none rounded-md border border-line bg-graphite-925 px-2.5 pr-7 text-[13px] text-ink-100',
      'hover:border-line-strong focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-600/25',
      'disabled:cursor-not-allowed disabled:opacity-50',
      className,
    )}
    {...props}
  >
    {children}
  </select>
))
Select.displayName = 'Select'

export type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement>

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(
      'w-full rounded-md border border-line bg-graphite-925 px-2.5 py-2 text-[13px] text-ink-100',
      'placeholder:text-ink-600 hover:border-line-strong focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-600/25',
      className,
    )}
    {...props}
  />
))
Textarea.displayName = 'Textarea'

export function Label({ className, ...props }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn('mb-1.5 block text-[11px] font-medium tracking-[0.08em] text-ink-500 uppercase', className)}
      {...props}
    />
  )
}
