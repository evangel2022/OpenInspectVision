import { cn, fmtClock } from '@/lib/utils'
import { useRuntime, useToasts } from '@/lib/runtime-store'
import { ToastStack } from '@/components/ui/toast'
import { StatusDot } from '@/components/ui/badge'
import { PRODUCT } from '@/lib/product'

/** Persistent status bar: transport, edge identity, build. */
export function StatusBar() {
  const runtime = useRuntime()
  const { toasts, dismiss } = useToasts()
  return (
    <>
      <ToastStack toasts={toasts} onDismiss={dismiss} />
      <footer className="z-30 flex h-7 shrink-0 items-center gap-3 overflow-hidden border-t border-line bg-graphite-925 px-3 font-mono text-[10.5px] tracking-[0.02em] whitespace-nowrap text-ink-500">
        <span className="flex items-center gap-1.5">
          <StatusDot tone={runtime.online ? 'ok' : 'warn'} />
          <span className="uppercase">{runtime.online ? 'api-connected' : 'api-offline'}</span>
        </span>
        <span className="text-ink-700">|</span>
        <span className="hidden border-0 sm:inline" title="Where the data rendered on screen currently comes from">
          transport:{' '}
          <span className={cn(runtime.transport === 'local-api' ? 'text-ok-400' : 'text-warn-400')}>{runtime.transport}</span>
        </span>
        <span className="hidden text-ink-700 sm:inline">|</span>
        <span className="min-w-0">
          edge: <span className="text-ink-300">{runtime.hostname}</span>
          {runtime.probeLatencyMs !== null ? <span className="text-ink-600"> · {runtime.probeLatencyMs.toFixed(1)}ms</span> : null}
        </span>
        <span className="ml-auto hidden shrink-0 items-center gap-3 lg:flex">
          <span className="rounded border border-line-soft px-1.5 py-px text-[9.5px] tracking-[0.1em] text-teal-400 uppercase">edge-first</span>
          <span className="text-ink-600">offline-capable</span>
          <span className="text-ink-700">|</span>
          <span>
            {PRODUCT.name} v{PRODUCT.version}
          </span>
          <span className="text-ink-700">|</span>
          <span>
            {runtime.lastProbeAt ? `poll ${fmtClock(runtime.lastProbeAt)}` : '—'}
            {runtime.reason && !runtime.online ? <span className="text-warn-500"> ({runtime.reason})</span> : null}
          </span>
        </span>
        <span className="ml-auto shrink-0 text-ink-600 lg:hidden">
          {runtime.probeLatencyMs !== null ? `${runtime.probeLatencyMs.toFixed(0)}ms` : '—'}
        </span>
      </footer>
    </>
  )
}
