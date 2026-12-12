import * as React from 'react'
import {
  Activity,
  Check,
  CircleStop,
  ClipboardCheck,
  Database,
  History,
  Info,
  Loader2,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  TriangleAlert,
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
import { businessErrorMessage, useRuns, useTasks } from '@/lib/business-hooks'
import {
  RUN_STATUS_LABEL,
  TASK_STATUS_LABEL,
  measured,
  provenanceTone,
  runStatusTone,
  taskStatusTone,
} from '@/lib/business-format'
import type { RunWire, TaskStatusName, TaskWire } from '@/lib/business-types'
import type { VisionSourceWire } from '@/lib/vision-types'
import { cn, fmtDateTime, fmtDuration } from '@/lib/utils'

const STATUS_FILTERS: (TaskStatusName | 'all')[] = [
  'all',
  'scheduled',
  'running',
  'paused',
  'completed',
  'interrupted',
  'cancelled',
]

function errorText(error: unknown): string {
  return error instanceof VisionApiRequestError
    ? `${error.info.code}: ${error.info.message}`
    : businessErrorMessage(error)
}

function TaskStatusTag({ status }: { status: TaskStatusName }) {
  return (
    <Badge tone={taskStatusTone(status)} dot>
      {TASK_STATUS_LABEL[status]}
    </Badge>
  )
}

function CreateTaskDialog({
  open,
  onClose,
  sources,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  sources: VisionSourceWire[]
  onCreated: (task: TaskWire) => void
}) {
  const { push } = useToasts()
  const [name, setName] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [sourceId, setSourceId] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (open) {
      setName('')
      setDescription('')
      setSourceId(sources[0]?.id ?? '')
      setError(null)
    }
  }, [open, sources])

  const submit = async () => {
    setSaving(true)
    setError(null)
    try {
      const task = await businessApi.createTask({
        name: name.trim(),
        description: description.trim(),
        sourceId: sourceId || null,
        configuration: { createdFrom: 'inspection-page' },
      })
      push({ title: 'Task created', description: `${task.code} · ${task.name}`, tone: 'ok' })
      onCreated(task)
      onClose()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="New inspection task" subtitle="Persisted to the local SQLite store">
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="task-name">Name</Label>
          <Input
            id="task-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Nightly dock walkthrough"
            maxLength={120}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="task-desc">Description</Label>
          <Input
            id="task-desc"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional context for the operator"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="task-source">Input source</Label>
          <Select id="task-source" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
            <option value="">— none (select later) —</option>
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.kind})
              </option>
            ))}
          </Select>
          {sources.length === 0 ? (
            <p className="text-[11px] text-ink-600">
              No sources imported yet — import an image or video on the Live Vision page first.
            </p>
          ) : null}
        </div>
        {error ? <Callout tone="warn" title="Could not create the task">{error}</Callout> : null}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => void submit()} disabled={!name.trim() || saving} loading={saving}>
            <Check /> Create task
          </Button>
        </div>
      </div>
    </Modal>
  )
}

function LoadState({
  loading,
  error,
  empty,
  emptyMessage,
  onRetry,
}: {
  loading: boolean
  error: string | null
  empty: boolean
  emptyMessage: string
  onRetry: () => void
}) {
  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-12 text-[12.5px] text-ink-500">
        <Loader2 className="size-4 animate-spin" /> Loading persisted records…
      </div>
    )
  }
  if (error) {
    return (
      <div className="p-3">
        <Callout tone="warn" title="The persistence service could not be reached">
          {error}
          <div className="mt-2">
            <Button size="sm" variant="outline" onClick={onRetry}>
              <RefreshCw /> Retry
            </Button>
          </div>
        </Callout>
      </div>
    )
  }
  if (empty) {
    return <p className="px-3 py-12 text-center text-[12.5px] text-ink-600">{emptyMessage}</p>
  }
  return null
}

export function InspectionPage() {
  const { push } = useToasts()
  const [statusFilter, setStatusFilter] = React.useState<TaskStatusName | 'all'>('all')
  const [search, setSearch] = React.useState('')
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [createOpen, setCreateOpen] = React.useState(false)
  const [busy, setBusy] = React.useState<string | null>(null)
  const [sources, setSources] = React.useState<VisionSourceWire[]>([])

  const tasksQuery = useTasks(
    {
      status: statusFilter === 'all' ? undefined : statusFilter,
      q: search.trim() || undefined,
      limit: 100,
    },
    5000,
  )
  const tasks = tasksQuery.data?.items ?? []
  const selected = tasks.find((t) => t.id === selectedId) ?? tasks[0] ?? null
  const runsQuery = useRuns({ taskId: selected?.id, limit: 20 }, 5000)
  const runs = runsQuery.data?.items ?? []

  React.useEffect(() => {
    let alive = true
    void (async () => {
      try {
        const { visionApi: api } = await import('@/lib/api')
        const list = await api.sources()
        if (alive) setSources(list.data)
      } catch {
        if (alive) setSources([])
      }
    })()
    return () => {
      alive = false
    }
  }, [tasksQuery.updatedAt])

  React.useEffect(() => {
    if (!selectedId && tasks.length > 0) setSelectedId(tasks[0].id)
  }, [tasks, selectedId])

  const run = async (label: string, fn: () => Promise<unknown>, success: string) => {
    setBusy(label)
    try {
      await fn()
      push({ title: success, tone: 'ok' })
      tasksQuery.refresh()
      runsQuery.refresh()
    } catch (err) {
      push({ title: 'Action rejected', description: errorText(err), tone: 'crit' })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Inspection"
        description="Persisted inspection tasks and their measured run history (local SQLite)"
        badges={
          <>
            <Badge tone="brand" dot>
              <Database className="size-3" /> persisted
            </Badge>
            <Badge tone="muted">{tasksQuery.data?.meta.total ?? 0} tasks</Badge>
            {tasks.some((t) => t.status === 'running') ? (
              <Badge tone="ok" dot>
                live run
              </Badge>
            ) : null}
          </>
        }
        actions={
          <>
            <Button size="sm" variant="outline" onClick={tasksQuery.refresh} loading={tasksQuery.loading}>
              <RefreshCw /> Refresh
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus /> New task
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_400px]">
        <Panel className="flex flex-col">
          <PanelHeader
            title="Tasks"
            subtitle="Created here, executed by the real vision engine"
            icon={<ClipboardCheck />}
            actions={<Badge tone="muted">{tasksQuery.data?.meta.total ?? 0}</Badge>}
          />
          <div className="flex flex-wrap items-center gap-1.5 border-b border-line-soft px-3 py-2">
            {STATUS_FILTERS.map((value) => (
              <button
                key={value}
                type="button"
                onClick={() => setStatusFilter(value)}
                className={cn(
                  'rounded border px-2 py-0.5 text-[11px] transition-colors',
                  statusFilter === value
                    ? 'border-teal-600/50 bg-teal-950/60 text-teal-300'
                    : 'border-line-soft text-ink-500 hover:text-ink-300',
                )}
              >
                {value === 'all' ? 'All' : TASK_STATUS_LABEL[value]}
              </button>
            ))}
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name or code…"
              className="ml-auto h-7 w-48 text-[12px]"
              aria-label="Search tasks"
            />
          </div>

          <div className="flex max-h-[26rem] flex-col divide-y divide-line-soft overflow-y-auto">
            {tasks.length === 0 ? (
              <LoadState
                loading={tasksQuery.loading}
                error={tasksQuery.error}
                empty
                emptyMessage="No inspection tasks yet — create one to start a persisted run."
                onRetry={tasksQuery.refresh}
              />
            ) : (
              tasks.map((task) => (
                <button
                  key={task.id}
                  type="button"
                  onClick={() => setSelectedId(task.id)}
                  className={cn(
                    'flex items-center gap-3 px-3 py-2.5 text-left',
                    selected?.id === task.id ? 'bg-teal-950/25' : 'hover:bg-graphite-850/60',
                  )}
                >
                  <TaskStatusTag status={task.status} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12.5px] text-ink-200">{task.name}</span>
                    <span className="block truncate font-mono text-[10.5px] text-ink-600">
                      {task.code} · created {fmtDateTime(task.createdAt)}
                      {task.sourceId ? '' : ' · no source'}
                    </span>
                  </span>
                  <Badge tone={provenanceTone(task.provenance)}>{task.provenance.replace('_', ' ')}</Badge>
                </button>
              ))
            )}
          </div>
          {tasksQuery.error && tasks.length > 0 ? (
            <Callout tone="warn" title="Last refresh failed">
              {tasksQuery.error}
            </Callout>
          ) : null}
        </Panel>

        <div className="flex flex-col gap-3">
          <Panel>
            <PanelHeader
              title="Selected task"
              subtitle={selected ? selected.code : 'No task selected'}
              icon={<Info />}
              actions={selected ? <TaskStatusTag status={selected.status} /> : null}
            />
            <PanelBody className="flex flex-col gap-3">
              {selected ? (
                <>
                  <KeyValue
                    columns={1}
                    items={[
                      { label: 'Name', value: selected.name },
                      { label: 'Description', value: selected.description || '—' },
                      { label: 'Source', value: selected.sourceId ?? '—', mono: true },
                      { label: 'Model', value: selected.modelId ?? 'engine default' },
                      { label: 'Created', value: fmtDateTime(selected.createdAt) },
                      { label: 'Started', value: selected.startedAt ? fmtDateTime(selected.startedAt) : '—' },
                      { label: 'Finished', value: selected.completedAt ? fmtDateTime(selected.completedAt) : '—' },
                      { label: 'Events', value: String(runs.reduce((n, r) => n + r.eventsTotal, 0)), mono: true },
                    ]}
                  />
                  <div className="flex flex-wrap gap-1.5">
                    {selected.status === 'scheduled' || selected.status === 'interrupted' ? (
                      <Button
                        size="sm"
                        loading={busy === 'start'}
                        onClick={() =>
                          void run(
                            'start',
                            () => businessApi.startTask(selected.id, { sourceId: selected.sourceId ?? undefined }),
                            `Task ${selected.code} started`,
                          )
                        }
                      >
                        <Play /> Start
                      </Button>
                    ) : null}
                    {selected.status === 'running' ? (
                      <>
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={busy === 'pause'}
                          onClick={() =>
                            void run('pause', () => businessApi.pauseTask(selected.id), `Task ${selected.code} paused`)
                          }
                        >
                          <Pause /> Pause
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          loading={busy === 'stop'}
                          onClick={() =>
                            void run(
                              'stop',
                              () => businessApi.stopTask(selected.id, 'completed'),
                              `Task ${selected.code} stopped`,
                            )
                          }
                        >
                          <CircleStop /> Stop
                        </Button>
                      </>
                    ) : null}
                    {selected.status === 'paused' ? (
                      <>
                        <Button
                          size="sm"
                          loading={busy === 'resume'}
                          onClick={() =>
                            void run('resume', () => businessApi.resumeTask(selected.id), `Task ${selected.code} resumed`)
                          }
                        >
                          <Play /> Resume
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          loading={busy === 'stop'}
                          onClick={() =>
                            void run(
                              'stop',
                              () => businessApi.stopTask(selected.id, 'cancelled'),
                              `Task ${selected.code} cancelled`,
                            )
                          }
                        >
                          <CircleStop /> Cancel
                        </Button>
                      </>
                    ) : null}
                    {['completed', 'cancelled', 'failed'].includes(selected.status) ? (
                      <Button
                        size="sm"
                        variant="outline"
                        loading={busy === 'delete'}
                        onClick={() =>
                          void run('delete', () => businessApi.deleteTask(selected.id), `Task ${selected.code} deleted`)
                        }
                      >
                        <Trash2 /> Delete
                      </Button>
                    ) : null}
                  </div>
                  {selected.status === 'interrupted' ? (
                    <p className="flex gap-1.5 rounded border border-warn-500/30 bg-warn-950/30 p-2 text-[11px] text-warn-300">
                      <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                      <span>
                        This task was interrupted (the service stopped while it was active). Restart it or cancel it —
                        it is never resumed automatically.
                      </span>
                    </p>
                  ) : null}
                </>
              ) : (
                <p className="py-6 text-center text-[12px] text-ink-600">Select a task to see its details.</p>
              )}
            </PanelBody>
          </Panel>

          <Panel className="flex flex-col">
            <PanelHeader
              title="Run history"
              subtitle="Measured values stored per run"
              icon={<History />}
              actions={<Badge tone="muted">{runs.length}</Badge>}
            />
            <div className="flex max-h-64 flex-col divide-y divide-line-soft overflow-y-auto">
              {runs.length === 0 ? (
                <p className="px-3 py-6 text-center text-[12px] text-ink-600">No runs recorded for this task yet.</p>
              ) : (
                runs.map((run: RunWire) => (
                  <div key={run.id} className="flex flex-col gap-1 px-3 py-2">
                    <div className="flex items-center gap-2">
                      <Badge tone={runStatusTone(run.status)} dot>
                        {RUN_STATUS_LABEL[run.status]}
                      </Badge>
                      <span className="font-mono text-[10.5px] text-ink-600">{run.id}</span>
                      <span className="ml-auto font-mono text-[10.5px] text-ink-500">
                        {fmtDuration(run.elapsedSeconds ?? 0)}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[10.5px] text-ink-500">
                      <span>frames {run.processedFrames}</span>
                      <span>dropped {run.droppedFrames}</span>
                      <span>fps {measured(run.averageFps, 2)}</span>
                      <span>p95 {measured(run.p95LatencyMs)} ms</span>
                      <span>events {run.eventsTotal}</span>
                    </div>
                    {run.errorSummary ? (
                      <p className="text-[10.5px] text-warn-400">{run.errorSummary}</p>
                    ) : null}
                  </div>
                ))
              )}
            </div>
          </Panel>
        </div>
      </div>

      <Panel>
        <PanelHeader title="How runs are recorded" icon={<Activity />} />
        <PanelBody className="text-[12px] leading-relaxed text-ink-400">
          <p>
            Starting a task launches the real ONNX Runtime pipeline on the imported source. Every processed frame is
            measured (capture, preprocessing, inference, post-processing, end-to-end latency, queue age). When the run
            stops — by completion, operator action, error or service restart — the measured statistics are written to
            the local SQLite database as an <span className="text-ink-200">InspectionRun</span>; detection events that
            pass the inspection policy are stored separately as{' '}
            <span className="text-ink-200">InspectionEvent</span> records with{' '}
            <span className="text-ink-200">provenance=model_inference</span>.
          </p>
          <p className="mt-1.5">
            Missing measurements stay <span className="font-mono">null</span> — they are never back-filled with
            estimated numbers.
          </p>
        </PanelBody>
      </Panel>

      <CreateTaskDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        sources={sources}
        onCreated={(task) => {
          setSelectedId(task.id)
          tasksQuery.refresh()
        }}
      />
    </div>
  )
}
