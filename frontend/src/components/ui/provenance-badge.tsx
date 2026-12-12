import { cn } from '@/lib/utils'
import { PROVENANCE_DESCRIPTIONS, PROVENANCE_LABELS, type DataProvenance } from '@/lib/provenance'
import { Badge, type BadgeTone } from './badge'

const toneByProvenance: Record<DataProvenance, BadgeTone> = {
  model_inference: 'ok',
  classical_cv: 'info',
  replay: 'warn',
  simulation: 'brand',
  fixture: 'muted',
}

export function ProvenanceBadge({ source, className }: { source: DataProvenance; className?: string }) {
  return (
    <Badge
      tone={toneByProvenance[source]}
      className={cn('gap-1', className)}
      title={PROVENANCE_DESCRIPTIONS[source]}
      data-provenance={source}
    >
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {PROVENANCE_LABELS[source]}
    </Badge>
  )
}
