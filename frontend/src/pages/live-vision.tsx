import * as React from 'react'
import {
  Activity,
  AlertTriangle,
  CircleStop,
  Eye,
  FileVideo,
  Gauge,
  Image as ImageIcon,
  Layers,
  Link2,
  Link2Off,
  Pause,
  Play,
  ScanSearch,
  Trash2,
  Upload,
  Zap,
} from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge, StatusDot } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Readout } from '@/components/ui/readout'
import { Callout } from '@/components/ui/callout'
import { ProvenanceBadge } from '@/components/ui/provenance-badge'
import { Progress } from '@/components/ui/progress'
import { Segmented } from '@/components/ui/segmented'
import { KeyValue } from '@/components/ui/data-table'
import { classColor } from '@/components/vision/detection-overlay'
import { useToasts } from '@/lib/runtime-store'
import { visionApi, VisionApiRequestError } from '@/lib/api'
import { useSessionPoll, useSources, useVisionSocket } from '@/lib/vision-hooks'
import type { ModelStateWire, VisionFrame } from '@/lib/vision-types'
import { cn, fmtBytes, fmtClock } from '@/lib/utils'
import { PageHeader } from './page-header'

type RenderMode = 'annotated' | 'raw'

function frameDataUrl(frame: VisionFrame | null): string | null {
  if (!frame?.frameJpeg) return null
  const mime = frame.frameMime || 'image/jpeg'
  return `data:${mime};base64,${frame.frameJpeg}`
}

function formatMs(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined || Number.isNaN(v) ? '—' : v.toFixed(digits)
}

/** Viewport: decoded frame with the server-rendered overlay, or a client HUD over it. */
function Viewport({
  frame,
  mode,
  paused,
  onPause,
  imgBroken,
  onImgBroken,
}: {
  frame: VisionFrame | null
  mode: RenderMode
  paused: boolean
  onPause: () => void
  imgBroken: boolean
  onImgBroken: () => void
}) {
  const src = imgBroken ? null : frameDataUrl(frame)
  const showBoxes = frame && (mode === 'raw' || imgBroken)
  return (
    <div className="relative aspect-video w-full overflow-hidden bg-graphite-950">
      {src ? (
        <img
          src={src}
          alt="Processed video frame with detections"
          className="absolute inset-0 size-full object-contain"
          draggable={false}
          onError={onImgBroken}
        />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-grid">
          <ScanSearch className="size-8 text-ink-600" />
          <p className="max-w-sm text-center text-[12.5px] text-ink-500">
            {frame
              ? 'Frame image unavailable — showing detection boxes only.'
              : 'No frames yet — import an image or video, then press Start.'}
          </p>
        </div>
      )}

      {showBoxes ? (
        <div className="pointer-events-none absolute inset-0">
          {frame.detections.map((d, i) => {
            const [x1, y1, x2, y2] = d.bbox
            const color = classColor(d.classId)
            return (
              <div
                key={`${d.label}-${i}`}
                className="absolute"
                style={{
                  left: `${x1 * 100}%`,
                  top: `${y1 * 100}%`,
                  width: `${(x2 - x1) * 100}%`,
                  height: `${(y2 - y1) * 100}%`,
                  outline: `1.5px solid ${color}`,
                }}
              >
                <span
                  className="absolute -top-[17px] left-0 px-1 font-mono text-[10px] leading-4 font-semibold whitespace-nowrap text-graphite-950"
                  style={{ background: color }}
                >
                  {d.label} {d.score.toFixed(2)}
                </span>
              </div>
            )
          })}
        </div>
      ) : null}

      <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-wrap items-center justify-between gap-2 bg-gradient-to-t from-graphite-950/95 to-transparent p-2.5 font-mono text-[10px] text-ink-300">
        <span className="flex items-center gap-2">
          <span
            className={cn(
              'rounded px-1.5 py-0.5 ring-1',
              paused ? 'bg-warn-950/80 text-warn-300 ring-warn-500/40' : 'bg-graphite-950/85 ring-white/10',
            )}
          >
            {paused ? 'PAUSED' : frame ? 'LIVE' : 'IDLE'}
          </span>
          {frame ? (
            <>
              <span>frame #{frame.frameId}</span>
              <span>{frame.sourceFrameIndex}</span>
              <span>{frame.provenance === 'model_inference' ? 'model inference' : frame.provenance}</span>
            </>
          ) : null}
        </span>
        <span className="flex items-center gap-2">
          <span>detections {frame?.detections.length ?? 0}</span>
          <span>inference {formatMs(frame?.inferenceLatencyMs)} ms</span>
          <span>e2e {formatMs(frame?.endToEndLatencyMs)} ms</span>
        </span>
      </div>
      {paused ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-graphite-950/45">
          <div className="flex items-center gap-2 rounded-md border border-warn-500/40 bg-graphite-950/85 px-3 py-2 text-warn-300">
            <Pause className="size-4" /> <span className="text-[12px] font-medium">Processing paused</span>
          </div>
        </div>
      ) : null}
      <button
        type="button"
        aria-label={paused ? 'Resume processing' : 'Pause processing'}
        onClick={onPause}
        className="absolute top-2 right-2 rounded bg-graphite-950/80 p-1.5 text-ink-300 ring-1 ring-white/10 hover:text-ink-100"
      >
        {paused ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}
      </button>
    </div>
  )
}

function DetectionList({ frame }: { frame: VisionFrame | null }) {
  const detections = frame?.detections ?? []
  return (
    <div className="flex max-h-64 flex-col gap-1 overflow-y-auto">
      {detections.length === 0 ? (
        <p className="px-1 py-6 text-center text-[12px] text-ink-600">
          {frame ? 'No objects above the confidence threshold in this frame.' : 'Waiting for the first frame…'}
        </p>
      ) : (
        detections.map((d, i) => (
          <div
            key={`${d.label}-${i}`}
            className="flex items-center gap-2 rounded border border-line-soft bg-graphite-925 px-2 py-1"
          >
            <span className="size-2 shrink-0 rounded-sm" style={{ background: classColor(d.classId) }} />
            <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-ink-200">{d.label}</span>
            <div className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-graphite-800">
              <div className="h-full rounded-full bg-teal-400" style={{ width: `${Math.round(d.score * 100)}%` }} />
            </div>
            <span className="w-9 shrink-0 text-right font-mono text-[11px] text-ink-400">{d.score.toFixed(2)}</span>
          </div>
        ))
      )}
    </div>
  )
}

function Timeline({ frames }: { frames: VisionFrame[] }) {
  const recent = frames.slice(-60)
  const maxE2e = Math.max(1, ...recent.map((f) => f.endToEndLatencyMs))
  return (
    <div className="flex h-16 items-end gap-[2px]">
      {recent.length === 0 ? (
        <p className="w-full self-center text-center font-mono text-[11px] text-ink-600">no frames</p>
      ) : (
        recent.map((f) => {
          const h = Math.max(3, (f.endToEndLatencyMs / maxE2e) * 100)
          return (
            <div
              key={f.frameId}
              title={`#${f.frameId} · ${f.detections.length} det · e2e ${formatMs(f.endToEndLatencyMs)} ms`}
              className={cn('min-w-[2px] flex-1 rounded-t-sm', f.detections.length ? 'bg-teal-400' : 'bg-graphite-600')}
              style={{ height: `${h}%` }}
            />
          )
        })
      )}
    </div>
  )
}

export function LiveVisionPage() {
  const { push } = useToasts()
  const [refreshKey, setRefreshKey] = React.useState(0)
  const [selectedSource, setSelectedSource] = React.useState<string | null>(null)
  const [renderMode, setRenderMode] = React.useState<RenderMode>('annotated')
  const [busy, setBusy] = React.useState<string | null>(null)
  const [uploading, setUploading] = React.useState<string | null>(null)
  const [models, setModels] = React.useState<ModelStateWire | null>(null)
  const [imgBroken, setImgBroken] = React.useState(false)
  const [engineError, setEngineError] = React.useState<string | null>(null)
  const fileRef = React.useRef<HTMLInputElement>(null)

  const live = useVisionSocket(true)
  const sessionState = live.session?.state ?? 'idle'
  const active = sessionState === 'running' || sessionState === 'paused'
  const { session, refresh: refreshSession } = useSessionPoll(true, active ? 1000 : 2500)
  const { sources } = useSources(refreshKey, sessionState === 'completed')

  React.useEffect(() => {
    let alive = true
    visionApi
      .modelState()
      .then((env) => {
        if (!alive) return
        setModels(env.data)
        setEngineError(null)
      })
      .catch((e: unknown) => alive && setEngineError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [refreshKey])

  React.useEffect(() => {
    if (!selectedSource && sources.length > 0) setSelectedSource(sources[0].id)
  }, [sources, selectedSource])

  const currentSession = session ?? live.session
  const paused = currentSession?.state === 'paused'
  const frame = live.frame
  // Some browsers cannot decode standalone H.264 access units; fall back to HUD boxes.
  React.useEffect(() => {
    if (live.connection === 'open' && live.reconnects > 0) setImgBroken(false)
  }, [live.connection, live.reconnects])
  const stats = currentSession?.stats ?? null
  const modelLoaded = models?.available ?? false
  const selected = sources.find((s) => s.id === selectedSource)

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label)
    try {
      await fn()
    } catch (e) {
      const msg =
        e instanceof VisionApiRequestError ? `${e.info.code}: ${e.info.message}` : e instanceof Error ? e.message : String(e)
      push({ title: 'Operation failed', description: msg, tone: 'crit' })
    } finally {
      setBusy(null)
      void refreshSession()
    }
  }

  const onUpload = async (file: File | undefined) => {
    if (!file) return
    setUploading(file.name)
    try {
      const src = await visionApi.uploadSource(file)
      push({ title: 'Source imported', description: `${src.name} · ${src.width}×${src.height}`, tone: 'ok' })
      setSelectedSource(src.id)
      setRefreshKey((k) => k + 1)
    } catch (e) {
      const msg =
        e instanceof VisionApiRequestError ? `${e.info.code}: ${e.info.message}` : e instanceof Error ? e.message : String(e)
      push({ title: 'Import rejected', description: msg, tone: 'crit' })
    } finally {
      setUploading(null)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const start = () =>
    run('start', async () => {
      if (!selectedSource) throw new Error('Select a source first')
      await visionApi.start({ sourceId: selectedSource, backend: 'auto', targetFps: 0, queueCapacity: 3 })
      push({ title: 'Processing started', description: 'Real ONNX inference on the edge service', tone: 'ok' })
    })

  const pauseResume = () =>
    run(paused ? 'resume' : 'pause', async () => {
      if (paused) await visionApi.resume()
      else await visionApi.pause()
    })

  const stop = () =>
    run('stop', async () => {
      await visionApi.stop()
      push({ title: 'Processing stopped', tone: 'info' })
    })

  const removeSource = (id: string) =>
    run('delete', async () => {
      await visionApi.deleteSource(id)
      if (selectedSource === id) setSelectedSource(null)
      setRefreshKey((k) => k + 1)
    })

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Live Vision"
        description="Real ONNX Runtime inference on the edge node — image / video sources, bounded pipeline, WebSocket stream"
        badges={
          <>
            <ProvenanceBadge source="model_inference" />
            <Badge tone={live.connection === 'open' ? 'ok' : live.connection === 'connecting' ? 'warn' : 'crit'} dot>
              ws {live.connection}
            </Badge>
            <Badge tone={modelLoaded ? 'brand' : 'muted'} dot>
              {models?.modelId ?? 'no model'}
            </Badge>
          </>
        }
        actions={
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff,.mp4,.mov,.avi,.mkv,.m4v,.webm"
              className="hidden"
              onChange={(e) => void onUpload(e.target.files?.[0])}
              data-testid="source-file-input"
            />
            <Button size="sm" variant="outline" onClick={() => fileRef.current?.click()} loading={!!uploading}>
              <Upload /> Import image / video
            </Button>
            {active ? (
              <>
                <Button size="sm" variant="secondary" onClick={pauseResume} loading={busy === 'pause' || busy === 'resume'}>
                  {paused ? <Play /> : <Pause />} {paused ? 'Resume' : 'Pause'}
                </Button>
                <Button size="sm" variant="destructive" onClick={stop} loading={busy === 'stop'}>
                  <CircleStop /> Stop
                </Button>
              </>
            ) : (
              <Button size="sm" onClick={start} disabled={!selectedSource || !modelLoaded} loading={busy === 'start'}>
                <Play /> Start processing
              </Button>
            )}
          </>
        }
      />

      {live.serverError ? (
        <Callout tone="warn" title={`Engine reported: ${live.serverError.code}`}>
          {live.serverError.message}{' '}
          <button type="button" className="underline" onClick={live.clearError}>
            dismiss
          </button>
        </Callout>
      ) : null}
      {engineError ? (
        <Callout tone="warn" title="Edge service unreachable">
          {engineError} — start the service with <code className="font-mono">scripts\start.ps1</code>.
        </Callout>
      ) : null}
      {!modelLoaded && !engineError ? (
        <Callout tone="warn" title="No model loaded">
          The detector is not loaded. Run <code className="font-mono">python scripts/fetch_models.py</code> to install the
          license-reviewed SSD MobileNet model, then reload this page.
        </Callout>
      ) : null}

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Panel className="overflow-hidden">
          <PanelHeader
            dense
            title="Viewport"
            subtitle={selected?.name ?? 'No source selected'}
            icon={<Layers />}
            actions={
              <>
                <Segmented
                  size="sm"
                  ariaLabel="Render mode"
                  value={renderMode}
                  onChange={setRenderMode}
                  options={[
                    { value: 'annotated', label: 'Annotated' },
                    { value: 'raw', label: 'HUD overlay' },
                  ]}
                />
                <Badge tone="muted" mono>
                  {selected ? `${selected.width}×${selected.height}` : '—'}
                </Badge>
              </>
            }
          />
          <Viewport
            frame={frame}
            mode={renderMode}
            paused={paused}
            onPause={pauseResume}
            imgBroken={imgBroken}
            onImgBroken={() => setImgBroken(true)}
          />
          <div className="flex flex-wrap items-center gap-2 border-t border-line-soft px-3 py-2">
            <span className="flex items-center gap-1.5 text-[10.5px] tracking-[0.08em] text-ink-500 uppercase">
              <StatusDot
                tone={
                  sessionState === 'running'
                    ? 'ok'
                    : sessionState === 'paused'
                      ? 'warn'
                      : sessionState === 'error'
                        ? 'crit'
                        : 'muted'
                }
                pulse={sessionState === 'running'}
              />
              {sessionState}
            </span>
            <span className="font-mono text-[10.5px] text-ink-600">
              queue {stats?.queueDepth ?? frame?.queueDepth ?? 0}/{stats?.queueCapacity ?? frame?.queueCapacity ?? 3} ·
              dropped {stats?.framesDropped ?? frame?.droppedFrames ?? 0} · processed {stats?.framesProcessed ?? 0}
            </span>
            <span className="ml-auto flex items-center gap-1.5 font-mono text-[10.5px] text-ink-500">
              {live.connection === 'open' ? (
                <Link2 className="size-3 text-ok-400" />
              ) : (
                <Link2Off className="size-3 text-crit-400" />
              )}
              ws · reconnects {live.reconnects}
              {live.lastMessageAt ? ` · ${fmtClock(new Date(live.lastMessageAt).toISOString())}` : ''}
            </span>
          </div>
        </Panel>

        <div className="flex flex-col gap-3">
          <Panel>
            <PanelHeader
              title="Pipeline"
              icon={<Gauge />}
              actions={<Badge tone="muted">{models?.backend?.toUpperCase() ?? '—'}</Badge>}
            />
            <PanelBody className="grid grid-cols-2 gap-3">
              <Readout
                label="Processing FPS"
                value={formatMs(stats?.fps ?? frame?.fps, 1)}
                target={15}
                hint="OIV-002 target ≥ 15 fps"
                tone={(stats?.fps ?? frame?.fps ?? 0) >= 15 ? 'ok' : 'warn'}
              />
              <Readout
                label="e2e P95"
                value={formatMs(stats?.endToEndLatencyMs.p95 ?? frame?.endToEndLatencyMs)}
                unit="ms"
                target={100}
                direction="lower"
                hint="OIV-002 target ≤ 100 ms"
                tone={(stats?.endToEndLatencyMs.p95 ?? 999) <= 100 ? 'ok' : 'warn'}
              />
              <Readout
                label="Inference avg"
                value={formatMs(stats?.inferenceLatencyMs.avg ?? frame?.inferenceLatencyMs)}
                unit="ms"
              />
              <Readout label="Queue age" value={formatMs(stats?.queueAgeMs.last ?? frame?.metrics.queueAgeMs)} unit="ms" />
            </PanelBody>
          </Panel>

          <Panel className="flex flex-col">
            <PanelHeader
              title="Detections"
              subtitle={`${frame?.detections.length ?? 0} in this frame`}
              icon={<ScanSearch />}
              actions={<Badge tone="muted">{stats?.detectionCount ?? 0}</Badge>}
            />
            <PanelBody className="pt-2">
              <DetectionList frame={frame} />
            </PanelBody>
          </Panel>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <Panel>
          <PanelHeader title="Stage timing" subtitle="Measured per frame by the pipeline" icon={<Activity />} />
          <PanelBody className="flex flex-col gap-2">
            {[
              ['Capture (decode)', frame?.metrics.captureLatencyMs],
              ['Preprocessing', frame?.metrics.preprocessingLatencyMs],
              ['Inference (ORT)', frame?.metrics.inferenceLatencyMs],
              ['Postprocessing', frame?.metrics.postprocessingLatencyMs],
              ['End to end', frame?.metrics.endToEndLatencyMs],
            ].map(([label, value]) => {
              const max = Math.max(1, frame?.metrics.endToEndLatencyMs ?? 1)
              return (
                <div key={label as string} className="flex items-center gap-2">
                  <span className="w-32 shrink-0 text-[11.5px] text-ink-500">{label}</span>
                  <Progress value={((value as number) / max) * 100} height={5} tone="brand" />
                  <span className="w-16 text-right font-mono text-[11px] text-ink-300">{formatMs(value as number)} ms</span>
                </div>
              )
            })}
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader title="Session" subtitle="Edge control plane" icon={<Zap />} />
          <PanelBody>
            <KeyValue
              items={[
                { label: 'Session', value: currentSession?.sessionId ?? '—', mono: true },
                { label: 'Source', value: currentSession?.sourceId ?? '—', mono: true },
                { label: 'Model', value: currentSession?.modelId ?? '—' },
                { label: 'Backend', value: currentSession?.backend?.toUpperCase() ?? '—' },
                { label: 'Frames', value: String(stats?.framesProcessed ?? 0), mono: true },
                { label: 'Dropped', value: String(stats?.framesDropped ?? 0), mono: true },
                { label: 'Queue max', value: `${stats?.queueMaxDepth ?? 0}/${stats?.queueCapacity ?? 3}`, mono: true },
                { label: 'Started', value: stats?.startedAt ? fmtClock(stats.startedAt) : '—', mono: true },
              ]}
            />
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader title="Latency timeline" subtitle="End-to-end latency · last 60 frames" icon={<Activity />} />
          <PanelBody className="flex flex-col gap-2">
            <Timeline frames={live.frames} />
            <p className="font-mono text-[10.5px] text-ink-600">
              p95 {formatMs(stats?.endToEndLatencyMs.p95)} ms · max {formatMs(stats?.endToEndLatencyMs.max)} ms · avg{' '}
              {formatMs(stats?.endToEndLatencyMs.avg)} ms
            </p>
          </PanelBody>
        </Panel>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Panel className="flex flex-col">
          <PanelHeader
            title="Sources"
            subtitle="Validated local files (images and MP4 / MOV / AVI / MKV / WebM)"
            icon={<FileVideo />}
            actions={<Badge tone="muted">{sources.length} imported</Badge>}
          />
          <div className="flex max-h-72 flex-col divide-y divide-line-soft overflow-y-auto">
            {sources.length === 0 ? (
              <p className="px-3 py-8 text-center text-[12px] text-ink-600">
                No sources yet. Use “Import image / video” to add a local file.
              </p>
            ) : (
              sources.map((s) => (
                <div
                  key={s.id}
                  className={cn(
                    'flex items-center gap-2.5 px-3 py-2',
                    selectedSource === s.id ? 'bg-teal-950/30' : 'hover:bg-graphite-850/60',
                  )}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedSource(s.id)}
                    className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                  >
                    {s.kind === 'image' ? (
                      <ImageIcon className="size-4 shrink-0 text-ink-500" />
                    ) : (
                      <FileVideo className="size-4 shrink-0 text-ink-500" />
                    )}
                    <span className="min-w-0">
                      <span className="block truncate text-[12.5px] text-ink-200">{s.name}</span>
                      <span className="block truncate font-mono text-[10.5px] text-ink-600">
                        {s.kind} · {s.width}×{s.height}
                        {s.kind === 'video' ? ` · ${s.frameCount ?? '?'} frames · ${s.durationSec?.toFixed(1) ?? '?'} s` : ''}{' '}
                        · {fmtBytes(s.sizeBytes)}
                      </span>
                    </span>
                  </button>
                  <Badge tone="muted">{fmtClock(s.importedAt)}</Badge>
                  <button
                    type="button"
                    aria-label={`Delete ${s.name}`}
                    onClick={() => void removeSource(s.id)}
                    className="rounded p-1 text-ink-600 hover:bg-graphite-800 hover:text-crit-400"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </Panel>

        <Panel>
          <PanelHeader title="Model" subtitle="Active detector" icon={<Eye />} />
          <PanelBody className="flex flex-col gap-2">
            {models?.available ? (
              <>
                <KeyValue
                  columns={1}
                  items={[
                    { label: 'Model', value: models.modelId ?? '—' },
                    { label: 'Backend', value: (models.backend ?? '—').toUpperCase() },
                    { label: 'Input', value: models.model ? `${models.model.inputWidth}×${models.model.inputHeight}` : '—' },
                    { label: 'Providers', value: models.providers.join(', ') || '—', mono: true },
                    { label: 'Load time', value: models.loadMs ? `${models.loadMs.toFixed(0)} ms` : '—' },
                  ]}
                />
                {models.warnings.length > 0 ? (
                  <p className="flex gap-1.5 rounded border border-warn-500/30 bg-warn-950/30 p-2 text-[11px] text-warn-300">
                    <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
                    <span>{models.warnings.join(' ')}</span>
                  </p>
                ) : null}
              </>
            ) : (
              <p className="text-[12px] text-ink-500">No detector loaded.</p>
            )}
            <a href="/models" className="mt-1 inline-flex items-center gap-1 text-[11.5px] text-teal-300 hover:underline">
              Manage models & backends →
            </a>
          </PanelBody>
        </Panel>
      </div>
    </div>
  )
}
