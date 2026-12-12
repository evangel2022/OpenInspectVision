import * as React from 'react'
import { Activity, Cpu, Database, Radio, ShieldCheck, Waypoints } from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge, StatusDot } from '@/components/ui/badge'
import { ProvenanceBadge } from '@/components/ui/provenance-badge'
import { Progress } from '@/components/ui/progress'
import { DemoScene } from '@/components/vision/demo-scene'
import { useApiData } from '@/lib/use-api'
import { api } from '@/lib/api'
import { useAppSelector } from '@/lib/runtime-store'
import { demoBusiness } from '@/lib/demo-business'
import { PRODUCT } from '@/lib/product'
import { useApiResource } from '@/lib/business-hooks'
import { BUILD } from '@/lib/build-info'
import { Callout } from '@/components/ui/callout'
import { businessErrorMessage } from '@/lib/business-hooks'
import type { DiagnosticsWire } from '@/lib/business-types'
import { businessApi } from '@/lib/api'
import { fmtBytes, fmtNum } from '@/lib/utils'
import { PageHeader } from './page-header'

function StatCard({
  label,
  value,
  hint,
  tone = 'neutral',
}: {
  label: string
  value: string | number
  hint?: string
  tone?: 'neutral' | 'ok' | 'warn' | 'crit' | 'brand'
}) {
  const color = {
    neutral: 'text-ink-100',
    ok: 'text-ok-400',
    warn: 'text-warn-400',
    crit: 'text-crit-400',
    brand: 'text-teal-300',
  }[tone]
  return (
    <div className="min-w-0 rounded-lg border border-line bg-graphite-900/70 p-3">
      <p className="text-[10px] font-medium tracking-[0.1em] text-ink-600 uppercase">{label}</p>
      <p className={['mt-1 truncate font-mono text-[22px] leading-7 font-semibold tabular', color].join(' ')}>{value}</p>
      {hint ? <p className="mt-1 truncate text-[10.5px] text-ink-600">{hint}</p> : null}
    </div>
  )
}

/**
 * Overview (Phase 1).
 *
 * System identity, runtime and transport come from the real edge service when
 * running (/api/v1/system/*). Inspection/event KPIs are simulation fixtures and
 * are labelled; live performance readouts stay "—" until the Phase 2 monitor.
 */
export function OverviewPage() {
  const { transport } = useAppSelector((s) => s.runtime)
  const overview = useApiData(api.overview)
  // Phase 4: the model finishes loading a few seconds after startup, so refresh
  // the system snapshot until it reports a loaded model (then stop polling).
  const [overviewTick, setOverviewTick] = React.useState(0)
  const modelReady = overview.data?.system.modelLoaded !== undefined && overview.data.system.modelLoaded !== 'NONE'
  React.useEffect(() => {
    if (modelReady) return
    const id = window.setInterval(() => setOverviewTick((n) => n + 1), 2000)
    return () => window.clearInterval(id)
  }, [modelReady])
  React.useEffect(() => {
    if (overviewTick > 0) overview.reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [overviewTick])
  const device = useApiData(api.device)
  const backends = useApiData(api.backendMatrix)
  const businessQuery = useApiResource(() => businessApi.overview(), [], { intervalMs: 5000 })
  const business = businessQuery.data
  const totalTasks = business?.tasks.total ?? 0
  const completionRatePct = totalTasks
    ? Math.round(((business?.tasks.byStatus.completed ?? 0) / totalTasks) * 100)
    : 0
  const runtimeOk = transport === 'local-api'
  const gpu = device.data?.gpu ?? null
  /**
   * Cameras are simulation-layer entities and remain available offline; when
   * the edge service is down the online snapshot is a fixture, so fall back to
   * the camera catalogue instead of rendering an empty panel.
   */
  const cameras = overview.data?.cameras?.length ? overview.data.cameras : demoBusiness.cameras

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Overview"
        description={`${PRODUCT.name} ${PRODUCT.version} · ${PRODUCT.positioning}`}
        badges={
          <>
            <Badge tone={runtimeOk ? 'ok' : 'warn'} dot>
              {runtimeOk ? 'Edge service online' : 'Edge service offline · demo transport'}
            </Badge>
            <Badge tone="brand">{PRODUCT.phaseLabel}</Badge>
          </>
        }
        actions={
          <>
            <Badge tone="muted" mono>
              {device.data?.hostname ?? 'local-edge'}
            </Badge>
            <Badge tone="muted" mono>
              api v{PRODUCT.apiVersion}
            </Badge>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatCard
          label="Edge service"
          value={runtimeOk ? 'ONLINE' : 'OFFLINE'}
          tone={runtimeOk ? 'ok' : 'warn'}
          hint={runtimeOk ? 'local FastAPI · loopback' : 'UI running on demo fixtures'}
        />
        <StatCard label="Active pipelines" value={overview.data?.system.activePipelines ?? 0} hint="vision engine: Phase 2" />
        <StatCard
          label="Loaded model"
          value={overview.data?.system.modelLoaded ?? 'NONE'}
          hint={`state: ${overview.data?.system.modelState ?? 'unloaded'}`}
        />
        <StatCard
          label="Available backends"
          value={backends.data?.filter((b) => b.available).length ?? 0}
          hint={`of ${backends.data?.length ?? 0} probed`}
        />
        <StatCard
          label="GPU"
          value={gpu ? 'DETECTED' : 'N/A'}
          tone={gpu ? 'brand' : 'neutral'}
          hint={gpu ? `${gpu.name} · ${fmtNum(gpu.vramTotalMb)} MB` : 'not reported by edge service'}
        />
        <StatCard
          label="Open events"
          value={business?.events.open ?? (businessQuery.error ? '—' : 0)}
          tone={(business?.events.open ?? 0) > 0 ? 'warn' : 'ok'}
          hint={businessQuery.error ? 'persistence unavailable' : 'persisted · local SQLite'}
        />
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-3">
        <Panel className="xl:col-span-2">
          <PanelHeader
            title="Camera sources"
            subtitle="Virtual cameras belong to the simulation layer"
            icon={<Radio />}
            actions={<ProvenanceBadge source="simulation" />}
          />
          <PanelBody className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {(cameras ?? []).map((cam) => (
              <article key={cam.id} className="overflow-hidden rounded-md border border-line bg-graphite-925">
                <div className="relative">
                  <DemoScene seed={cam.id.length * 11} zone={cam.zone} tag="SIM" scanline={false} />
                  <div className="absolute top-2 right-2">
                    <Badge tone={cam.status === 'online' ? 'ok' : 'crit'} dot>
                      {cam.status}
                    </Badge>
                  </div>
                </div>
                <div className="flex items-center justify-between gap-2 px-2.5 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-[12px] font-medium text-ink-200">{cam.name}</p>
                    <p className="truncate font-mono text-[10.5px] text-ink-600">
                      {cam.resolution} · {cam.fps} fps
                    </p>
                  </div>
                  <StatusDot tone={cam.status === 'online' ? 'ok' : 'crit'} pulse={cam.status === 'online'} />
                </div>
              </article>
            ))}
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader
            title="Device"
            subtitle="Reported by edge service"
            icon={<Cpu />}
            actions={<Badge tone="muted">{runtimeOk ? 'live' : 'unavailable'}</Badge>}
          />
          <PanelBody className="flex flex-col gap-3">
            {device.data ? (
              <dl className="grid grid-cols-1 gap-2 text-[12px]">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-500">CPU</dt>
                  <dd className="truncate text-right text-ink-200">{device.data.cpuModel}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-500">Threads</dt>
                  <dd className="font-mono text-ink-200">
                    {device.data.cpuThreads || '—'} / {device.data.cpuCores || '—'}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-500">RAM</dt>
                  <dd className="font-mono text-ink-200">
                    {device.data.ramTotalMb ? fmtBytes(device.data.ramTotalMb * 1024 * 1024) : '—'}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-500">GPU</dt>
                  <dd className="truncate text-right text-ink-200">{gpu?.name ?? '—'}</dd>
                </div>
              </dl>
            ) : (
              <p className="text-[12px] text-ink-500">Device descriptor unavailable.</p>
            )}
            <div className="rounded-md border border-line-soft bg-graphite-925 p-2.5">
              <p className="text-[10px] font-medium tracking-[0.1em] text-ink-600 uppercase">Performance monitor</p>
              <div className="mt-2 grid grid-cols-3 gap-2 font-mono text-[11px] text-ink-400">
                <span>fps —</span>
                <span>p95 —</span>
                <span>queue —</span>
              </div>
              <p className="mt-1.5 text-[10.5px] text-ink-600">Available in Phase 2</p>
            </div>
          </PanelBody>
        </Panel>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-3">
        <Panel>
          <PanelHeader
            title="Inspection tasks"
            subtitle="Persisted inspection tasks"
            icon={<Waypoints />}
            actions={<Badge tone="brand">SQLite</Badge>}
          />
          <PanelBody className="flex flex-col gap-2.5">
            {(
              [
                ['Scheduled', business?.tasks.byStatus.scheduled ?? 0, 'neutral'],
                ['Running', business?.tasks.byStatus.running ?? 0, 'brand'],
                ['Completed', business?.tasks.byStatus.completed ?? 0, 'ok'],
                ['Interrupted', business?.tasks.byStatus.interrupted ?? 0, 'crit'],
              ] as const
            ).map(([label, value, tone]) => (
              <div key={label} className="flex items-center gap-3">
                <span className="w-20 text-[12px] text-ink-500">{label}</span>
                <Progress value={value * 20} tone={tone} height={6} />
                <span className="w-6 text-right font-mono text-[12px] text-ink-200">{value}</span>
              </div>
            ))}
            <div className="mt-1 flex items-center justify-between border-t border-line-soft pt-2 text-[11.5px]">
              <span className="text-ink-500">Completion rate</span>
              <span className="font-mono text-ink-200">{completionRatePct}%</span>
            </div>
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader
            title="Event summary"
            subtitle="Persisted inspection events"
            icon={<ShieldCheck />}
            actions={<Badge tone="brand">SQLite</Badge>}
          />
          <PanelBody className="flex flex-col gap-2">
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="rounded-md border border-crit-500/40 bg-crit-950/40 p-2">
                <p className="font-mono text-[18px] leading-6 font-semibold text-crit-400">{business?.events.critical ?? 0}</p>
                <p className="text-[10px] tracking-[0.08em] text-ink-500 uppercase">Critical</p>
              </div>
              <div className="rounded-md border border-warn-500/35 bg-warn-950/35 p-2">
                <p className="font-mono text-[18px] leading-6 font-semibold text-warn-400">{business?.events.open ?? 0}</p>
                <p className="text-[10px] tracking-[0.08em] text-ink-500 uppercase">Open</p>
              </div>
              <div className="rounded-md border border-ok-500/35 bg-ok-950/35 p-2">
                <p className="font-mono text-[18px] leading-6 font-semibold text-ok-400">{business?.events.byStatus.resolved ?? 0}</p>
                <p className="text-[10px] tracking-[0.08em] text-ink-500 uppercase">Resolved</p>
              </div>
            </div>
            <p className="mt-1 text-[11.5px] text-ink-500">
              {business?.events.total ?? 0} events persisted · {business?.events.byStatus.acknowledged ?? 0} acknowledged
            </p>
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader title="Runtime & offline posture" icon={<Database />} />
          <PanelBody className="flex flex-col gap-2 text-[12px]">
            <div className="flex justify-between">
              <span className="text-ink-500">Build</span>
              <span className="font-mono text-ink-200">{BUILD.version}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Phase</span>
              <span className="text-ink-200">{BUILD.phase}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Built</span>
              <span className="font-mono text-ink-200">{BUILD.builtAt.slice(0, 16).replace('T', ' ')}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Commit</span>
              <span className="font-mono text-ink-200">{BUILD.commit}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">ONNX Runtime</span>
              <span className="font-mono text-ink-200">{BUILD.onnxRuntime}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Transport</span>
              <span className={runtimeOk ? 'text-ok-400' : 'text-warn-400'}>{transport}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Network required</span>
              <span className="text-ink-200">No (loopback only)</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-500">Telemetry</span>
              <span className="text-ink-200">Disabled</span>
            </div>
            <div className="mt-1 flex items-center gap-1.5 border-t border-line-soft pt-2 text-[11px] text-ink-500">
              <Activity className="size-3.5 text-teal-400" />
              No external calls beyond the local API
            </div>
          </PanelBody>
        </Panel>
      </div>

      <SystemHealthPanel />
    </div>
  )
}

/** Phase 4: live operational health (diagnostics endpoint). */
function SystemHealthPanel() {
  const [state, setState] = React.useState<{
    loading: boolean
    error: string | null
    data: DiagnosticsWire | null
  }>({ loading: true, error: null, data: null })

  React.useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const payload = await businessApi.diagnostics()
        if (!alive) return
        setState({ loading: false, error: null, data: payload })
      } catch (err) {
        if (!alive) return
        setState({ loading: false, error: businessErrorMessage(err), data: null })
      }
    }
    void load()
    const id = window.setInterval(() => void load(), 15000)
    return () => {
      alive = false
      window.clearInterval(id)
    }
  }, [])

  const data = state.data
  const tone = data ? (data.status === 'ok' ? 'ok' : data.status === 'warn' ? 'warn' : 'crit') : 'muted'
  return (
    <Panel>
      <PanelHeader
        title="System health"
        subtitle="Startup checks, model integrity and storage"
        icon={<ShieldCheck />}
        actions={
          <Badge tone={tone} dot>
            {state.loading ? 'checking…' : data ? data.status.toUpperCase() : 'unavailable'}
          </Badge>
        }
      />
      <PanelBody className="flex flex-col gap-3">
        {state.error ? (
          <Callout tone="warn" title="Health check unavailable">
            {state.error} — is the edge service running on <code className="font-mono">127.0.0.1:8000</code>?
          </Callout>
        ) : null}
        {data ? (
          <>
            <div className="grid grid-cols-1 gap-1.5 md:grid-cols-2 xl:grid-cols-4">
              {data.checks.map((check) => (
                <div
                  key={check.name}
                  className="flex items-center gap-2 rounded border border-line-soft bg-graphite-925 px-2 py-1.5"
                >
                  <StatusDot
                    tone={check.status === 'ok' ? 'ok' : check.status === 'warn' ? 'warn' : 'crit'}
                    pulse={check.status !== 'ok'}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[11.5px] text-ink-300">{check.name}</span>
                    <span className="block truncate font-mono text-[10px] text-ink-600" title={check.detail}>
                      {check.detail}
                    </span>
                  </span>
                </div>
              ))}
            </div>
            {data.models && data.models.problems.length > 0 ? (
              <Callout tone="warn" title="Model availability">
                {data.models.problems.map((p) => `${p.id}: ${p.status}`).join(' · ')} —{' '}
                {data.models.usable.length > 0
                  ? `using ${data.models.usable.join(', ')}`
                  : 'inference is unavailable until a verified model is installed'}
              </Callout>
            ) : null}
            <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10.5px] text-ink-600">
              <span>logs {Math.round(data.logs.totalBytes / 1024)} KB / {Math.round(data.logs.maxTotalBytes / 1024 / 1024)} MB</span>
              <span>disk free {Math.round((data.logs.freeBytes ?? 0) / 1024 / 1024 / 1024)} GB</span>
              <span>backups {data.backups.length}</span>
              <span>version {data.version}</span>
            </div>
          </>
        ) : state.loading ? (
          <p className="py-4 text-center text-[12px] text-ink-600">Running startup checks…</p>
        ) : null}
      </PanelBody>
    </Panel>
  )
}
