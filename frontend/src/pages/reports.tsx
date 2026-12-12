import * as React from 'react'
import {
  BarChart3,
  Database,
  Download,
  FileJson,
  FileSpreadsheet,
  Loader2,
  RefreshCw,
  TriangleAlert,
} from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Callout } from '@/components/ui/callout'
import { KeyValue } from '@/components/ui/data-table'
import { PageHeader } from './page-header'
import { useToasts } from '@/lib/runtime-store'
import { businessApi, downloadReport, reportExportUrl, summaryExportUrl, VisionApiRequestError } from '@/lib/api'
import { businessErrorMessage, useRuns, useSummary } from '@/lib/business-hooks'
import {
  PROVENANCE_LABEL,
  RUN_STATUS_LABEL,
  SEVERITY_LABEL,
  measured,
  provenanceTone,
  runStatusTone,
} from '@/lib/business-format'
import type { RunReportWire, RunWire } from '@/lib/business-types'
import { cn, fmtBytes, fmtDateTime, fmtDuration } from '@/lib/utils'

function errorText(error: unknown): string {
  return error instanceof VisionApiRequestError
    ? `${error.info.code}: ${error.info.message}`
    : businessErrorMessage(error)
}

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-md border border-line-soft bg-graphite-925 px-2.5 py-2">
      <p className="text-[10px] tracking-[0.08em] text-ink-600 uppercase">{label}</p>
      <p className="font-mono text-[16px] leading-6 font-semibold text-ink-100">{value}</p>
      {hint ? <p className="text-[10px] text-ink-600">{hint}</p> : null}
    </div>
  )
}

export function ReportsPage() {
  const { push } = useToasts()
  const [days, setDays] = React.useState(7)
  const [selectedRunId, setSelectedRunId] = React.useState<string | null>(null)
  const [report, setReport] = React.useState<RunReportWire | null>(null)
  const [reportError, setReportError] = React.useState<string | null>(null)
  const [loadingReport, setLoadingReport] = React.useState(false)
  const [exporting, setExporting] = React.useState<string | null>(null)

  const summaryQuery = useSummary(days, 10000)
  const runsQuery = useRuns({ limit: 50 }, 10000)
  const runs = runsQuery.data?.items ?? []
  const summary = summaryQuery.data
  const selectedRun = runs.find((r) => r.id === selectedRunId) ?? runs[0] ?? null

  const loadReport = React.useCallback(async (runId: string) => {
    setLoadingReport(true)
    setReportError(null)
    try {
      setReport(await businessApi.runReport(runId))
    } catch (err) {
      setReportError(errorText(err))
      setReport(null)
    } finally {
      setLoadingReport(false)
    }
  }, [])

  React.useEffect(() => {
    if (selectedRun) void loadReport(selectedRun.id)
  }, [selectedRun, loadReport])

  const exportRun = async (format: 'csv' | 'json') => {
    if (!selectedRun) return
    setExporting(format)
    try {
      await downloadReport(
        reportExportUrl(selectedRun.id, format),
        `openinspect-run-${selectedRun.id}.${format}`,
      )
      push({ title: `Exported ${format.toUpperCase()}`, description: `Run ${selectedRun.id}`, tone: 'ok' })
    } catch (err) {
      push({ title: 'Export failed', description: errorText(err), tone: 'crit' })
    } finally {
      setExporting(null)
    }
  }

  const exportSummary = async (format: 'csv' | 'json') => {
    setExporting(`summary-${format}`)
    try {
      await downloadReport(summaryExportUrl(format), `openinspect-summary.${format}`)
      push({ title: `Exported ${format.toUpperCase()} summary`, tone: 'ok' })
    } catch (err) {
      push({ title: 'Export failed', description: errorText(err), tone: 'crit' })
    } finally {
      setExporting(null)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Reports"
        description="Persisted inspection runs with measured statistics, event summaries and CSV/JSON export"
        badges={
          <>
            <Badge tone="brand" dot>
              <Database className="size-3" /> persisted
            </Badge>
            <Badge tone="muted">{summary?.runs.total ?? 0} runs</Badge>
            {summary ? (
              <span className="font-mono text-[10.5px] text-ink-600">
                {fmtBytes(summaryQuery.data ? 0 : 0) === '0 B' ? '' : ''}
              </span>
            ) : null}
          </>
        }
        actions={
          <>
            <select
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="h-7 rounded border border-line bg-graphite-900 px-2 text-[12px] text-ink-300"
              aria-label="Summary window"
            >
              <option value={1}>Last 24 h</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={365}>Last year</option>
            </select>
            <Button size="sm" variant="outline" onClick={summaryQuery.refresh} loading={summaryQuery.loading}>
              <RefreshCw /> Refresh
            </Button>
            <Button size="sm" variant="outline" onClick={() => void exportSummary('csv')} loading={exporting === 'summary-csv'}>
              <FileSpreadsheet /> Summary CSV
            </Button>
            <Button size="sm" variant="outline" onClick={() => void exportSummary('json')} loading={exporting === 'summary-json'}>
              <FileJson /> Summary JSON
            </Button>
          </>
        }
      />

      {summaryQuery.error ? (
        <Callout tone="warn" title="Could not load the report summary">
          {summaryQuery.error}
        </Callout>
      ) : null}

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Metric label="Tasks" value={String(summary?.tasks.total ?? 0)} hint={`${summary?.tasks.completionRatePct ?? 0}% completed`} />
        <Metric
          label="Events"
          value={String(summary?.events.total ?? 0)}
          hint={`${summary?.events.last24h ?? 0} in last 24 h`}
        />
        <Metric label="Runs logged" value={String(summary?.runs.total ?? 0)} hint={`${summary?.runs.overall.frames ?? 0} frames measured`} />
        <Metric
          label="Avg FPS"
          value={measured(summary?.runs.overall.avgFps ?? null, 2)}
          hint="measured across stored runs"
        />
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[320px_minmax(0,1fr)]">
        <Panel className="flex flex-col">
          <PanelHeader title="Runs" subtitle="Every completed / stopped inspection" icon={<BarChart3 />} actions={<Badge tone="muted">{runs.length}</Badge>} />
          <div className="flex max-h-[34rem] flex-col divide-y divide-line-soft overflow-y-auto">
            {runsQuery.loading && runs.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-12 text-[12.5px] text-ink-500">
                <Loader2 className="size-4 animate-spin" /> Loading runs…
              </div>
            ) : runsQuery.error && runs.length === 0 ? (
              <div className="p-3">
                <Callout tone="warn" title="Could not load runs">
                  {runsQuery.error}
                </Callout>
              </div>
            ) : runs.length === 0 ? (
              <p className="px-3 py-12 text-center text-[12px] text-ink-600">
                No runs stored yet. Start an inspection task on the Inspection page.
              </p>
            ) : (
              runs.map((run: RunWire) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => setSelectedRunId(run.id)}
                  className={cn(
                    'flex flex-col gap-1 px-3 py-2 text-left',
                    selectedRun?.id === run.id ? 'bg-teal-950/25' : 'hover:bg-graphite-850/60',
                  )}
                >
                  <div className="flex items-center gap-2">
                    <Badge tone={runStatusTone(run.status)} dot>
                      {RUN_STATUS_LABEL[run.status]}
                    </Badge>
                    <span className="ml-auto font-mono text-[10.5px] text-ink-500">{fmtDuration(run.elapsedSeconds ?? 0)}</span>
                  </div>
                  <span className="truncate font-mono text-[10.5px] text-ink-600">
                    {run.id} · {fmtDateTime(run.startTime)}
                  </span>
                  <span className="flex flex-wrap gap-x-3 font-mono text-[10.5px] text-ink-500">
                    <span>{run.processedFrames} frames</span>
                    <span>{measured(run.averageFps, 1)} fps</span>
                    <span>{run.eventsTotal} events</span>
                  </span>
                </button>
              ))
            )}
          </div>
        </Panel>

        <Panel className="flex flex-col">
          <PanelHeader
            title="Run report"
            subtitle={selectedRun ? selectedRun.id : 'No run selected'}
            icon={<FileSpreadsheet />}
            actions={
              selectedRun ? (
                <>
                  <Button size="sm" variant="outline" onClick={() => void exportRun('csv')} loading={exporting === 'csv'}>
                    <Download /> CSV
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => void exportRun('json')} loading={exporting === 'json'}>
                    <Download /> JSON
                  </Button>
                </>
              ) : null
            }
          />
          <PanelBody className="flex flex-col gap-3">
            {loadingReport ? (
              <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-ink-500">
                <Loader2 className="size-4 animate-spin" /> Building report…
              </div>
            ) : reportError ? (
              <Callout tone="warn" title="Could not build the report">
                {reportError}
                {selectedRun ? (
                  <div className="mt-2">
                    <Button size="sm" variant="outline" onClick={() => void loadReport(selectedRun.id)}>
                      Retry
                    </Button>
                  </div>
                ) : null}
              </Callout>
            ) : !report ? (
              <p className="py-10 text-center text-[12px] text-ink-600">Select a run to view its report.</p>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={runStatusTone(report.run.status)}>{RUN_STATUS_LABEL[report.run.status]}</Badge>
                  <Badge tone={provenanceTone(report.provenance.events)}>{PROVENANCE_LABEL[report.provenance.events]}</Badge>
                  <Badge tone="muted">metrics: {report.provenance.metrics}</Badge>
                  <span className="ml-auto font-mono text-[10.5px] text-ink-600">
                    generated {fmtDateTime(report.generatedAt)}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
                  <Metric label="Processed" value={String(report.statistics.processedFrames)} hint={`${report.statistics.droppedFrames} dropped`} />
                  <Metric label="Avg FPS" value={measured(report.statistics.averageFps, 2)} />
                  <Metric label="P95 inference" value={`${measured(report.statistics.p95LatencyMs)} ms`} />
                  <Metric label="P95 end-to-end" value={`${measured(report.statistics.p95EndToEndMs)} ms`} />
                </div>

                {report.statistics.unavailable.length > 0 ? (
                  <p className="flex gap-1.5 rounded border border-warn-500/30 bg-warn-950/30 p-2 text-[11px] text-warn-300">
                    <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                    <span>
                      Not measured for this run: {report.statistics.unavailable.join(', ')}. These stay empty rather
                      than being estimated.
                    </span>
                  </p>
                ) : null}

                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  <div>
                    <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">Task & run</p>
                    <KeyValue
                      columns={1}
                      items={[
                        { label: 'Task', value: report.task ? `${report.task.code} · ${report.task.name}` : '—' },
                        { label: 'Source', value: report.source ?? '—' },
                        { label: 'Model', value: report.model ?? '—' },
                        { label: 'Backend', value: (report.backend ?? '—').toUpperCase() },
                        { label: 'Started', value: fmtDateTime(report.run.startTime) },
                        { label: 'Ended', value: report.run.endTime ? fmtDateTime(report.run.endTime) : '—' },
                        { label: 'Duration', value: fmtDuration(report.run.elapsedSeconds ?? 0) },
                        { label: 'Model load', value: report.statistics.modelLoadMs ? `${report.statistics.modelLoadMs.toFixed(0)} ms` : '—' },
                      ]}
                    />
                  </div>
                  <div>
                    <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">Events</p>
                    <div className="flex flex-col gap-1">
                      <div className="flex items-center justify-between rounded border border-line-soft bg-graphite-925 px-2 py-1 text-[11.5px]">
                        <span className="text-ink-400">Total</span>
                        <span className="font-mono text-ink-200">{report.events.total}</span>
                      </div>
                      {Object.entries(report.events.bySeverity).map(([severity, count]) => (
                        <div
                          key={severity}
                          className="flex items-center justify-between rounded border border-line-soft bg-graphite-925 px-2 py-1 text-[11.5px]"
                        >
                          <span className="text-ink-400">
                            {SEVERITY_LABEL[severity as keyof typeof SEVERITY_LABEL] ?? severity}
                          </span>
                          <span className="font-mono text-ink-200">{count}</span>
                        </div>
                      ))}
                      {report.events.total === 0 ? (
                        <p className="rounded border border-line-soft bg-graphite-925 px-2 py-2 text-[11.5px] text-ink-600">
                          No inspection events were raised during this run.
                        </p>
                      ) : null}
                    </div>
                  </div>
                </div>

                {report.events.items.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-[11.5px]">
                      <thead>
                        <tr className="border-b border-line-soft text-left text-[10px] tracking-[0.08em] text-ink-600 uppercase">
                          <th className="py-1 pr-2">Code</th>
                          <th className="py-1 pr-2">Time</th>
                          <th className="py-1 pr-2">Severity</th>
                          <th className="py-1 pr-2">Status</th>
                          <th className="py-1 pr-2">Conf.</th>
                          <th className="py-1">Description</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.events.items.slice(0, 25).map((event) => (
                          <tr key={event.id} className="border-b border-line-soft/60">
                            <td className="py-1 pr-2 font-mono text-ink-400">{event.code}</td>
                            <td className="py-1 pr-2 font-mono text-ink-500">{fmtDateTime(event.timestamp)}</td>
                            <td className="py-1 pr-2 text-ink-300">{SEVERITY_LABEL[event.severity]}</td>
                            <td className="py-1 pr-2 text-ink-300">{event.status}</td>
                            <td className="py-1 pr-2 font-mono text-ink-400">{measured(event.confidence, 2)}</td>
                            <td className="py-1 text-ink-300">{event.description}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </>
            )}
          </PanelBody>
        </Panel>
      </div>
    </div>
  )
}
