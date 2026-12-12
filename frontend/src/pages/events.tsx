import * as React from 'react'
import {
  AlertTriangle,
  Check,
  CircleSlash,
  Database,
  Flag,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
} from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Label, Select } from '@/components/ui/input'
import { Modal } from '@/components/ui/overlay'
import { Callout } from '@/components/ui/callout'
import { KeyValue } from '@/components/ui/data-table'
import { PageHeader } from './page-header'
import { useToasts } from '@/lib/runtime-store'
import { businessApi, VisionApiRequestError } from '@/lib/api'
import { businessErrorMessage, useEvents } from '@/lib/business-hooks'
import {
  EVENT_STATUS_LABEL,
  PROVENANCE_LABEL,
  SEVERITY_LABEL,
  eventStatusTone,
  measured,
  provenanceTone,
  severityTone,
} from '@/lib/business-format'
import type {
  BusinessProvenance,
  EventSeverityName,
  EventStatusName,
  EventWire,
} from '@/lib/business-types'
import { cn, fmtDateTime } from '@/lib/utils'

const PAGE_SIZE = 25
const STATUSES: (EventStatusName | 'all')[] = ['all', 'open', 'acknowledged', 'resolved', 'false_positive']
const SEVERITIES: (EventSeverityName | 'all')[] = ['all', 'critical', 'major', 'minor', 'info']
const PROVENANCES: (BusinessProvenance | 'all')[] = ['all', 'model_inference', 'manual', 'simulation']

function errorText(error: unknown): string {
  return error instanceof VisionApiRequestError
    ? `${error.info.code}: ${error.info.message}`
    : businessErrorMessage(error)
}

function DispositionDialog({
  event,
  action,
  onClose,
  onDone,
}: {
  event: EventWire | null
  action: 'resolve' | 'false_positive' | null
  onClose: () => void
  onDone: () => void
}) {
  const { push } = useToasts()
  const [note, setNote] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    setNote('')
    setError(null)
  }, [event, action])

  const submit = async () => {
    if (!event || !action) return
    setSaving(true)
    setError(null)
    try {
      const updated =
        action === 'resolve'
          ? await businessApi.resolveEvent(event.id, note.trim())
          : await businessApi.markFalsePositive(event.id, note.trim())
      push({
        title: action === 'resolve' ? 'Event resolved' : 'Marked as false positive',
        description: `${updated.code} · ${EVENT_STATUS_LABEL[updated.status]}`,
        tone: 'ok',
      })
      onDone()
      onClose()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      open={Boolean(event && action)}
      onClose={onClose}
      title={action === 'resolve' ? 'Resolve event' : 'Mark as false positive'}
      subtitle={event ? `${event.code} · ${event.description}` : ''}
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="resolution-note">
            {action === 'resolve' ? 'Resolution note (required)' : 'Reason (required)'}
          </Label>
          <Input
            id="resolution-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={action === 'resolve' ? 'What was done about it?' : 'Why is it a false positive?'}
            maxLength={1000}
          />
          <p className="text-[11px] text-ink-600">
            The note, operator and timestamp are stored with the event in the database.
          </p>
        </div>
        {error ? <Callout tone="warn" title="Could not save the disposition">{error}</Callout> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => void submit()} disabled={!note.trim() || saving} loading={saving}>
            <Check /> Save
          </Button>
        </div>
      </div>
    </Modal>
  )
}

function ManualFindingDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  onCreated: () => void
}) {
  const { push } = useToasts()
  const [severity, setSeverity] = React.useState<EventSeverityName>('minor')
  const [category, setCategory] = React.useState('manual')
  const [description, setDescription] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (open) {
      setSeverity('minor')
      setCategory('manual')
      setDescription('')
      setError(null)
    }
  }, [open])

  const submit = async () => {
    setSaving(true)
    setError(null)
    try {
      const event = await businessApi.createManualEvent({
        severity,
        category: category.trim() || 'manual',
        description: description.trim(),
      })
      push({ title: 'Finding recorded', description: `${event.code} · manual entry`, tone: 'ok' })
      onCreated()
      onClose()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Log a manual finding" subtitle="Stored with provenance=manual">
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="finding-severity">Severity</Label>
            <Select
              id="finding-severity"
              value={severity}
              onChange={(e) => setSeverity(e.target.value as EventSeverityName)}
            >
              {(['critical', 'major', 'minor', 'info'] as EventSeverityName[]).map((s) => (
                <option key={s} value={s}>
                  {SEVERITY_LABEL[s]}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="finding-category">Category</Label>
            <Input id="finding-category" value={category} onChange={(e) => setCategory(e.target.value)} />
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="finding-description">Description</Label>
          <Input
            id="finding-description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What did you observe?"
            maxLength={2000}
          />
        </div>
        {error ? <Callout tone="warn" title="Could not record the finding">{error}</Callout> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => void submit()} disabled={!description.trim() || saving} loading={saving}>
            <Check /> Record finding
          </Button>
        </div>
      </div>
    </Modal>
  )
}

export function EventsPage() {
  const { push } = useToasts()
  const [status, setStatus] = React.useState<EventStatusName | 'all'>('all')
  const [severity, setSeverity] = React.useState<EventSeverityName | 'all'>('all')
  const [provenance, setProvenance] = React.useState<BusinessProvenance | 'all'>('all')
  const [search, setSearch] = React.useState('')
  const [page, setPage] = React.useState(0)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState<string | null>(null)
  const [manualOpen, setManualOpen] = React.useState(false)
  const [disposition, setDisposition] = React.useState<{ event: EventWire; action: 'resolve' | 'false_positive' } | null>(
    null,
  )

  const query = useEvents(
    {
      status: status === 'all' ? undefined : status,
      severity: severity === 'all' ? undefined : severity,
      provenance: provenance === 'all' ? undefined : provenance,
      q: search.trim() || undefined,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
      sort: 'desc',
    },
    5000,
  )
  const events = query.data?.items ?? []
  const meta = query.data?.meta
  const selected = events.find((e) => e.id === selectedId) ?? events[0] ?? null

  React.useEffect(() => {
    setPage(0)
  }, [status, severity, provenance, search])

  const act = async (label: string, fn: () => Promise<unknown>, success: string) => {
    setBusy(label)
    try {
      await fn()
      push({ title: success, tone: 'ok' })
      query.refresh()
    } catch (err) {
      push({ title: 'Action rejected', description: errorText(err), tone: 'crit' })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Events"
        description="Inspection events persisted in local SQLite — from real inference, manual entry or simulation"
        badges={
          <>
            <Badge tone="brand" dot>
              <Database className="size-3" /> persisted
            </Badge>
            <Badge tone="muted">{meta?.total ?? 0} events</Badge>
            <Badge tone="warn">{query.data?.items.filter((e) => e.status === 'open').length ?? 0} open on page</Badge>
          </>
        }
        actions={
          <>
            <Button size="sm" variant="outline" onClick={query.refresh} loading={query.loading}>
              <RefreshCw /> Refresh
            </Button>
            <Button size="sm" onClick={() => setManualOpen(true)}>
              <Plus /> Log finding
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Panel className="flex flex-col">
          <PanelHeader
            title="Register"
            subtitle="Filters are applied by the database"
            icon={<Flag />}
            actions={<Badge tone="muted">{meta ? `${meta.page}/${Math.max(meta.pages, 1)}` : '—'}</Badge>}
          />
          <div className="flex flex-wrap items-center gap-1.5 border-b border-line-soft px-3 py-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1.5 left-2 size-3.5 text-ink-600" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search…"
                className="h-7 w-44 pl-7 text-[12px]"
                aria-label="Search events"
              />
            </div>
            <Select
              value={status}
              onChange={(e) => setStatus(e.target.value as EventStatusName | 'all')}
              className="h-7 w-32 text-[12px]"
              aria-label="Filter by status"
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s === 'all' ? 'All statuses' : EVENT_STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
            <Select
              value={severity}
              onChange={(e) => setSeverity(e.target.value as EventSeverityName | 'all')}
              className="h-7 w-32 text-[12px]"
              aria-label="Filter by severity"
            >
              {SEVERITIES.map((s) => (
                <option key={s} value={s}>
                  {s === 'all' ? 'All severities' : SEVERITY_LABEL[s]}
                </option>
              ))}
            </Select>
            <Select
              value={provenance}
              onChange={(e) => setProvenance(e.target.value as BusinessProvenance | 'all')}
              className="h-7 w-40 text-[12px]"
              aria-label="Filter by provenance"
            >
              {PROVENANCES.map((p) => (
                <option key={p} value={p}>
                  {p === 'all' ? 'All sources' : PROVENANCE_LABEL[p]}
                </option>
              ))}
            </Select>
          </div>

          <div className="flex max-h-[30rem] flex-col divide-y divide-line-soft overflow-y-auto">
            {query.loading && events.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-12 text-[12.5px] text-ink-500">
                <Loader2 className="size-4 animate-spin" /> Loading events…
              </div>
            ) : query.error && events.length === 0 ? (
              <div className="p-3">
                <Callout tone="warn" title="Could not load events">
                  {query.error}
                  <div className="mt-2">
                    <Button size="sm" variant="outline" onClick={query.refresh}>
                      <RefreshCw /> Retry
                    </Button>
                  </div>
                </Callout>
              </div>
            ) : events.length === 0 ? (
              <p className="px-3 py-12 text-center text-[12.5px] text-ink-600">
                No events match these filters. Run an inspection task or log a manual finding.
              </p>
            ) : (
              events.map((event) => (
                <button
                  key={event.id}
                  type="button"
                  onClick={() => setSelectedId(event.id)}
                  className={cn(
                    'flex items-start gap-2.5 px-3 py-2 text-left',
                    selected?.id === event.id ? 'bg-teal-950/25' : 'hover:bg-graphite-850/60',
                  )}
                >
                  <Badge tone={severityTone(event.severity)}>{SEVERITY_LABEL[event.severity]}</Badge>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12.5px] text-ink-200">{event.description}</span>
                    <span className="block truncate font-mono text-[10.5px] text-ink-600">
                      {event.code} · {fmtDateTime(event.timestamp)} · {event.category}
                      {event.frameId !== null ? ` · frame ${event.frameId}` : ''}
                    </span>
                  </span>
                  <span className="flex flex-col items-end gap-1">
                    <Badge tone={eventStatusTone(event.status)}>{EVENT_STATUS_LABEL[event.status]}</Badge>
                    <Badge tone={provenanceTone(event.provenance)}>{PROVENANCE_LABEL[event.provenance]}</Badge>
                  </span>
                </button>
              ))
            )}
          </div>

          <div className="flex items-center justify-between gap-2 border-t border-line-soft px-3 py-2">
            <span className="font-mono text-[10.5px] text-ink-600">
              {meta ? `${meta.total} total · page ${meta.page} of ${Math.max(meta.pages, 1)}` : '—'}
            </span>
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant="outline"
                disabled={!meta || meta.page <= 1}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!meta || meta.page >= meta.pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </Panel>

        <div className="flex flex-col gap-3">
          <Panel>
            <PanelHeader
              title="Event detail"
              subtitle={selected ? selected.code : 'No event selected'}
              icon={<AlertTriangle />}
              actions={selected ? <Badge tone={eventStatusTone(selected.status)}>{EVENT_STATUS_LABEL[selected.status]}</Badge> : null}
            />
            <PanelBody className="flex flex-col gap-3">
              {selected ? (
                <>
                  <KeyValue
                    columns={1}
                    items={[
                      { label: 'Description', value: selected.description },
                      { label: 'Severity', value: SEVERITY_LABEL[selected.severity] },
                      { label: 'Category', value: selected.category },
                      { label: 'Confidence', value: measured(selected.confidence, 2) },
                      { label: 'Provenance', value: PROVENANCE_LABEL[selected.provenance] },
                      { label: 'Task', value: selected.taskId ?? '—', mono: true },
                      { label: 'Run', value: selected.runId ?? '—', mono: true },
                      { label: 'Frame', value: selected.frameId !== null ? String(selected.frameId) : '—', mono: true },
                      { label: 'Source', value: selected.sourceName ?? selected.sourceId ?? '—' },
                      { label: 'Detected at', value: fmtDateTime(selected.timestamp) },
                      { label: 'Acknowledged', value: selected.acknowledgedAt ? fmtDateTime(selected.acknowledgedAt) : '—' },
                      { label: 'Resolved', value: selected.resolvedAt ? fmtDateTime(selected.resolvedAt) : '—' },
                      { label: 'Note', value: selected.resolutionNote ?? '—' },
                    ]}
                  />
                  {selected.detections.length > 0 ? (
                    <div className="flex flex-col gap-1">
                      <p className="text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">Stored detections</p>
                      {selected.detections.slice(0, 4).map((det, i) => (
                        <div
                          key={`${det.label}-${i}`}
                          className="flex items-center justify-between rounded border border-line-soft bg-graphite-925 px-2 py-1 font-mono text-[11px]"
                        >
                          <span className="text-ink-300">{String(det.label ?? 'object')}</span>
                          <span className="text-ink-500">{measured(det.score as number, 2)}</span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <div className="flex flex-wrap gap-1.5">
                    {selected.status === 'open' ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy === 'ack'}
                        onClick={() =>
                          void act('ack', () => businessApi.acknowledgeEvent(selected.id), `${selected.code} acknowledged`)
                        }
                      >
                        <ShieldCheck /> Acknowledge
                      </Button>
                    ) : null}
                    {selected.status === 'open' || selected.status === 'acknowledged' ? (
                      <>
                        <Button
                          size="sm"
                          onClick={() => setDisposition({ event: selected, action: 'resolve' })}
                        >
                          <Check /> Resolve
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setDisposition({ event: selected, action: 'false_positive' })}
                        >
                          <CircleSlash /> False positive
                        </Button>
                      </>
                    ) : null}
                    {selected.status !== 'open' ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        loading={busy === 'reopen'}
                        onClick={() => void act('reopen', () => businessApi.reopenEvent(selected.id), `${selected.code} reopened`)}
                      >
                        <RotateCcw /> Reopen
                      </Button>
                    ) : null}
                  </div>
                </>
              ) : (
                <p className="py-6 text-center text-[12px] text-ink-600">Select an event to see its details.</p>
              )}
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Legend" icon={<Database />} />
            <PanelBody className="flex flex-col gap-1.5 text-[11.5px] text-ink-500">
              <p className="flex items-center gap-2">
                <Badge tone="ok">Model inference</Badge> produced by the real ONNX Runtime pipeline.
              </p>
              <p className="flex items-center gap-2">
                <Badge tone="brand">Manual entry</Badge> logged by an operator.
              </p>
              <p className="flex items-center gap-2">
                <Badge tone="warn">Simulation</Badge> demo/seeded data, never mixed with measurements.
              </p>
            </PanelBody>
          </Panel>
        </div>
      </div>

      <ManualFindingDialog open={manualOpen} onClose={() => setManualOpen(false)} onCreated={query.refresh} />
      <DispositionDialog
        event={disposition?.event ?? null}
        action={disposition?.action ?? null}
        onClose={() => setDisposition(null)}
        onDone={query.refresh}
      />
    </div>
  )
}
