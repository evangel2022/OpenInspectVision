import { cn } from '@/lib/utils'
import type { DetectionBox } from '@/lib/types'

const PALETTE = [
  'oklch(0.79 0.14 185)',
  'oklch(0.74 0.13 252)',
  'oklch(0.83 0.15 78)',
  'oklch(0.72 0.17 152)',
  'oklch(0.70 0.20 22)',
  'oklch(0.75 0.15 320)',
]

export function classColor(classId: number): string {
  return PALETTE[classId % PALETTE.length]
}

/**
 * Renders normalised detection boxes over a media surface.
 * Only ever fed real backend detections (Phase 2+).
 */
export function DetectionOverlay({
  detections,
  hoveredId,
  onHover,
  showLabels = true,
  dimmed = false,
}: {
  detections: DetectionBox[]
  hoveredId?: string | null
  onHover?: (id: string | null) => void
  showLabels?: boolean
  dimmed?: boolean
}) {
  return (
    <div className={cn('pointer-events-none absolute inset-0', dimmed && 'opacity-40')}>
      {detections.map((d) => {
        const [x1, y1, x2, y2] = d.bbox
        const color = classColor(d.classId)
        const active = hoveredId === d.id
        return (
          <div
            key={d.id}
            className="pointer-events-auto absolute"
            style={{
              left: `${x1 * 100}%`,
              top: `${y1 * 100}%`,
              width: `${(x2 - x1) * 100}%`,
              height: `${(y2 - y1) * 100}%`,
              outline: `${active ? 2 : 1.5}px solid ${color}`,
              boxShadow: active ? `0 0 18px -2px ${color}` : undefined,
            }}
            onMouseEnter={() => onHover?.(d.id)}
            onMouseLeave={() => onHover?.(null)}
          >
            {['top-0 left-0 border-t-2 border-l-2', 'top-0 right-0 border-t-2 border-r-2', 'bottom-0 left-0 border-b-2 border-l-2', 'bottom-0 right-0 border-b-2 border-r-2'].map(
              (c) => (
                <span key={c} className={cn('absolute size-1.5', c)} style={{ borderColor: color }} />
              ),
            )}
            {showLabels ? (
              <span
                className="absolute -top-[18px] left-[-1.5px] flex max-w-full items-center gap-1 px-1 font-mono text-[10px] leading-[16px] font-semibold whitespace-nowrap text-graphite-950"
                style={{ background: color }}
              >
                {d.label}
                <span className="opacity-80">{d.score.toFixed(2)}</span>
              </span>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
