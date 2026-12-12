import * as React from 'react'
import { cn } from '@/lib/utils'

export interface Column<T> {
  key: string
  header: React.ReactNode
  width?: string
  align?: 'left' | 'right' | 'center'
  render: (row: T) => React.ReactNode
  sortValue?: (row: T) => string | number
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  onRowClick,
  selectedKey,
  empty = 'No records',
  dense = false,
  className,
}: {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string
  onRowClick?: (row: T) => void
  selectedKey?: string | null
  empty?: string
  dense?: boolean
  className?: string
}) {
  const [sort, setSort] = React.useState<{ key: string; dir: 1 | -1 } | null>(null)

  const sorted = React.useMemo(() => {
    if (!sort) return rows
    const col = columns.find((c) => c.key === sort.key)
    if (!col?.sortValue) return rows
    return [...rows].sort((a, b) => {
      const av = col.sortValue!(a)
      const bv = col.sortValue!(b)
      if (av < bv) return -1 * sort.dir
      if (av > bv) return 1 * sort.dir
      return 0
    })
  }, [rows, sort, columns])

  return (
    <div className={cn('min-h-0 w-full overflow-auto', className)}>
      <table className="w-full border-collapse text-[12.5px]">
        <thead className="sticky top-0 z-10 bg-graphite-900">
          <tr>
            {columns.map((c) => {
              const active = sort?.key === c.key
              return (
                <th
                  key={c.key}
                  style={{ width: c.width }}
                  className={cn(
                    'border-b border-line px-3 text-left text-[10.5px] font-semibold tracking-[0.1em] whitespace-nowrap text-ink-500 uppercase',
                    dense ? 'py-1.5' : 'py-2',
                    c.align === 'right' && 'text-right',
                    c.align === 'center' && 'text-center',
                    c.sortValue && 'cursor-pointer select-none hover:text-ink-300',
                  )}
                  onClick={
                    c.sortValue
                      ? () =>
                          setSort((s) =>
                            s?.key === c.key ? { key: c.key, dir: s.dir === 1 ? -1 : 1 } : { key: c.key, dir: 1 },
                          )
                      : undefined
                  }
                >
                  <span className="inline-flex items-center gap-1">
                    {c.header}
                    {active ? <span className="text-teal-400">{sort!.dir === 1 ? '↑' : '↓'}</span> : null}
                  </span>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="px-3 py-10 text-center text-[12.5px] text-ink-600">
                {empty}
              </td>
            </tr>
          ) : (
            sorted.map((row) => {
              const key = rowKey(row)
              const selected = selectedKey === key
              return (
                <tr
                  key={key}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={cn(
                    'border-b border-line-soft/70 transition-colors',
                    onRowClick && 'cursor-pointer hover:bg-graphite-850/80',
                    selected && 'bg-teal-950/35 hover:bg-teal-950/45',
                  )}
                >
                  {columns.map((c) => (
                    <td
                      key={c.key}
                      className={cn(
                        'px-3 align-middle text-ink-300',
                        dense ? 'py-1.5' : 'py-2',
                        c.align === 'right' && 'text-right',
                        c.align === 'center' && 'text-center',
                      )}
                    >
                      {c.render(row)}
                    </td>
                  ))}
                </tr>
              )
            })
          )}
        </tbody>
      </table>
    </div>
  )
}

export function KeyValue({
  items,
  columns = 2,
  className,
}: {
  items: { label: string; value: React.ReactNode; mono?: boolean }[]
  columns?: 1 | 2 | 3
  className?: string
}) {
  return (
    <dl
      className={cn(
        'grid gap-x-4 gap-y-2',
        columns === 1 ? 'grid-cols-1' : columns === 2 ? 'grid-cols-2' : 'grid-cols-3',
        className,
      )}
    >
      {items.map((it) => (
        <div key={it.label} className="min-w-0">
          <dt className="text-[10.5px] font-medium tracking-[0.08em] text-ink-600 uppercase">{it.label}</dt>
          <dd className={cn('truncate text-[12.5px] text-ink-200', it.mono && 'font-mono text-[12px]')}>{it.value}</dd>
        </div>
      ))}
    </dl>
  )
}
