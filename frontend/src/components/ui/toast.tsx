import { cn } from '@/lib/utils'

export interface ToastItem {
  id: number
  title: string
  description?: string
  tone?: 'ok' | 'warn' | 'crit' | 'info'
}

const toneClass = {
  ok: 'border-ok-500/40 bg-ok-950/90 text-ok-400',
  warn: 'border-warn-500/40 bg-warn-950/90 text-warn-400',
  crit: 'border-crit-500/50 bg-crit-950/90 text-crit-400',
  info: 'border-info-500/40 bg-info-950/90 text-info-400',
}

export function ToastStack({ toasts, onDismiss }: { toasts: ToastItem[]; onDismiss: (id: number) => void }) {
  return (
    <div className="pointer-events-none fixed right-4 bottom-11 z-[60] flex w-80 flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={cn('pointer-events-auto flex items-start gap-2 rounded-md border px-3 py-2 shadow-lg shadow-black/40', toneClass[t.tone ?? 'info'])}
        >
          <div className="min-w-0 flex-1">
            <p className="text-[12.5px] font-semibold text-ink-100">{t.title}</p>
            {t.description ? <p className="mt-0.5 text-[11.5px] text-ink-400">{t.description}</p> : null}
          </div>
          <button type="button" onClick={() => onDismiss(t.id)} aria-label="Dismiss notification" className="text-ink-500 hover:text-ink-200">
            ×
          </button>
        </div>
      ))}
    </div>
  )
}
