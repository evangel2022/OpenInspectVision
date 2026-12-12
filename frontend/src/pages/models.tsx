import * as React from 'react'
import {
  Activity,
  Boxes,
  Cpu,
  Download,
  Gauge,
  Layers,
  Play,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
  Unplug,
} from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DataTable, KeyValue, type Column } from '@/components/ui/data-table'
import { Drawer } from '@/components/ui/overlay'
import { ProvenanceBadge } from '@/components/ui/provenance-badge'
import { Callout } from '@/components/ui/callout'
import { Readout } from '@/components/ui/readout'
import { Progress } from '@/components/ui/progress'
import { PageHeader } from './page-header'
import { BackupPanel, ModelIntegrityPanel } from '@/components/operations/ops-panels'
import { useApiData } from '@/lib/use-api'
import { api, visionApi, VisionApiRequestError } from '@/lib/api'
import { useToasts } from '@/lib/runtime-store'
import { fmtBytes, fmtNum } from '@/lib/utils'
import type { BenchmarkWire, BackendWire, ModelStateWire, ModelWire } from '@/lib/vision-types'

const MODEL_STATE_TONE = {
  loaded: 'ok',
  unloaded: 'muted',
  missing: 'crit',
  error: 'crit',
} as const

function requestMessage(e: unknown): string {
  if (e instanceof VisionApiRequestError) return `${e.info.code}: ${e.info.message}`
  return e instanceof Error ? e.message : String(e)
}

export function ModelsDevicesPage() {
  const { push } = useToasts()
  const [refreshKey, setRefreshKey] = React.useState(0)
  const [busy, setBusy] = React.useState<string | null>(null)
  const [selected, setSelected] = React.useState<ModelWire | null>(null)
  const [benchmark, setBenchmark] = React.useState<BenchmarkWire | null>(null)
  const [modelState, setModelState] = React.useState<ModelStateWire | null>(null)
  const [backends, setBackends] = React.useState<BackendWire[]>([])
  const [models, setModels] = React.useState<ModelWire[]>([])
  const [engineError, setEngineError] = React.useState<string | null>(null)

  const device = useApiData(api.device)
  const gpu = device.data?.gpu ?? null

  const refresh = React.useCallback(() => {
    setRefreshKey((k) => k + 1)
  }, [])

  React.useEffect(() => {
    let alive = true
    Promise.all([visionApi.models(), visionApi.modelState(), visionApi.backends()])
      .then(([m, s, b]) => {
        if (!alive) return
        setModels(m.data)
        setModelState(s.data)
        setBackends(b.data)
        setEngineError(null)
      })
      .catch((e: unknown) => alive && setEngineError(requestMessage(e)))
    return () => {
      alive = false
    }
  }, [refreshKey])

  const activeModel = modelState?.available ? modelState : null
  const installed = models.filter((m) => m.present)

  const action = async (label: string, fn: () => Promise<unknown>, success: string, tone: 'ok' | 'warn' | 'info' = 'ok') => {
    setBusy(label)
    try {
      await fn()
      push({ title: success, tone })
      refresh()
    } catch (e) {
      push({ title: 'Operation failed', description: requestMessage(e), tone: 'crit' })
    } finally {
      setBusy(null)
    }
  }

  const columns: Column<ModelWire>[] = [
    {
      key: 'name',
      header: 'Model',
      render: (r) => (
        <div className="min-w-0">
          <p className="truncate text-[12.5px] text-ink-200">{r.name}</p>
          <p className="truncate text-[10.5px] text-ink-600">{r.license} · {r.fileName}</p>
        </div>
      ),
      sortValue: (r) => r.name,
    },
    { key: 'task', header: 'Task', width: '140px', render: (r) => <span className="text-ink-400">{r.task}</span> },
    {
      key: 'size',
      header: 'Size',
      width: '80px',
      align: 'right',
      render: (r) => <span className="font-mono text-[11.5px] text-ink-400">{r.sizeMb ? `${r.sizeMb} MB` : '—'}</span>,
      sortValue: (r) => r.sizeMb,
    },
    {
      key: 'state',
      header: 'State',
      width: '100px',
      render: (r) => (
        <Badge tone={MODEL_STATE_TONE[r.state]} dot>
          {r.state}
        </Badge>
      ),
      sortValue: (r) => r.state,
    },
    {
      key: 'backend',
      header: 'Backend',
      width: '100px',
      render: (r) => <Badge tone="muted">{r.backend?.toUpperCase() ?? '—'}</Badge>,
    },
    {
      key: 'lat',
      header: 'Avg / P95',
      width: '120px',
      align: 'right',
      render: (r) => (
        <span className="font-mono text-[11.5px] text-ink-400">
          {r.avgInferenceMs !== null ? `${r.avgInferenceMs.toFixed(1)} / ${r.p95InferenceMs?.toFixed(1)} ms` : '—'}
        </span>
      ),
    },
  ]

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Models & Devices"
        description="Real ONNX Runtime models, execution providers and edge hardware"
        badges={
          <>
            <ProvenanceBadge source="model_inference" />
            <Badge tone={activeModel ? 'ok' : 'warn'} dot>
              {activeModel ? `${activeModel.modelId} · ${activeModel.backend}` : 'no model loaded'}
            </Badge>
          </>
        }
        actions={
          <>
            <Button size="sm" variant="ghost" onClick={refresh} loading={busy === 'refresh'}>
              <RefreshCw /> Refresh
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!activeModel}
              loading={busy === 'benchmark'}
              onClick={() =>
                action(
                  'benchmark',
                  async () => {
                    const env = await visionApi.benchmark(30)
                    setBenchmark(env)
                  },
                  'Benchmark complete',
                )
              }
            >
              <Gauge /> Run benchmark
            </Button>
          </>
        }
      />

      {engineError ? (
        <Callout tone="warn" title="Edge service unreachable">
          {engineError}
        </Callout>
      ) : null}

      {models.length > 0 && installed.length === 0 ? (
        <Callout tone="warn" title="Model weights are not installed">
          Run <code className="font-mono">python scripts/fetch_models.py</code> from the project root. Only weights whose
          license has been reviewed are fetched (see <code className="font-mono">MODEL_LICENSES.md</code>).
        </Callout>
      ) : null}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-lg border border-line bg-graphite-900/70 p-3">
          <Readout label="Available backends" value={backends.filter((b) => b.available).length} unit={`/ ${backends.length}`} />
        </div>
        <div className="rounded-lg border border-line bg-graphite-900/70 p-3">
          <Readout label="Active model" value={activeModel?.modelId ?? 'NONE'} tone={activeModel ? 'ok' : 'warn'} />
        </div>
        <div className="rounded-lg border border-line bg-graphite-900/70 p-3">
          <Readout
            label="Mean inference"
            value={activeModel?.metrics.avgMs !== null && activeModel ? activeModel.metrics.avgMs?.toFixed(1) ?? '—' : '—'}
            unit="ms"
            hint={activeModel ? `p95 ${activeModel.metrics.p95Ms?.toFixed(1) ?? '—'} ms · n=${activeModel.metrics.count}` : undefined}
          />
        </div>
        <div className="rounded-lg border border-line bg-graphite-900/70 p-3">
          <Readout
            label="GPU"
            value={gpu ? 'detected' : 'n/a'}
            tone={gpu ? 'brand' : 'neutral'}
            hint={gpu ? `${gpu.name} · ${fmtNum(gpu.vramTotalMb)} MB` : 'not reported'}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Panel className="flex flex-col">
          <PanelHeader
            title="Model registry"
            subtitle="Model-agnostic: any supported SSD/SSDLite ONNX export can be registered"
            icon={<Boxes />}
            actions={<Badge tone="muted">{installed.length} installed</Badge>}
          />
          <DataTable
            columns={columns}
            rows={models}
            rowKey={(r) => r.id}
            onRowClick={(r) => setSelected(r)}
            selectedKey={selected?.id ?? null}
            empty="No models registered"
          />
          <div className="flex flex-wrap items-center gap-2 border-t border-line-soft px-3 py-2">
            <Button
              size="sm"
              disabled={!selected?.present || selected?.state === 'loaded' || !!busy}
              loading={busy === 'load'}
              onClick={() =>
                selected &&
                action('load', () => visionApi.loadModel(selected.id, 'auto'), `Loaded ${selected.name}`)
              }
            >
              <Play /> Load
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!activeModel || !!busy}
              loading={busy === 'unload'}
              onClick={() => action('unload', () => visionApi.unloadModel(), 'Model unloaded', 'warn')}
            >
              <Unplug /> Unload
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!selected?.present || selected?.state === 'loaded' || !!busy}
              loading={busy === 'switch'}
              onClick={() =>
                selected &&
                action('switch', () => visionApi.switchModel(selected.id, 'auto'), `Switched to ${selected.name}`, 'warn')
              }
            >
              <RefreshCw /> Activate (hot-swap)
            </Button>
            <span className="ml-auto text-[10.5px] text-ink-600">
              {selected ? `selected: ${selected.name}` : 'select a model row'}
            </span>
          </div>
        </Panel>

        <div className="flex flex-col gap-3">
          <Panel>
            <PanelHeader title="Execution providers" subtitle="Reported by the installed ONNX Runtime" icon={<Layers />} />
            <PanelBody className="flex flex-col gap-2">
              {backends.map((b) => (
                <div key={b.backend} className="flex items-center gap-2.5 rounded-md border border-line bg-graphite-925 px-2.5 py-2">
                  <Badge tone={b.available ? 'ok' : 'muted'} dot>
                    {b.backend}
                  </Badge>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[12px] text-ink-200">{b.label}</p>
                    <p className="truncate text-[10.5px] text-ink-600" title={b.detail}>
                      {b.detail}
                    </p>
                  </div>
                  <span className="font-mono text-[10.5px] text-ink-500">{b.available ? 'yes' : 'no'}</span>
                </div>
              ))}
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Device" subtitle="Edge node inventory" icon={<Cpu />} />
            <PanelBody>
              <KeyValue
                items={[
                  { label: 'Host', value: device.data?.hostname ?? '—', mono: true },
                  { label: 'Platform', value: `${device.data?.platform ?? '—'} / ${device.data?.arch ?? '—'}` },
                  { label: 'CPU', value: device.data?.cpuModel ?? '—' },
                  { label: 'Cores / threads', value: `${device.data?.cpuCores || '—'} / ${device.data?.cpuThreads || '—'}` },
                  { label: 'RAM', value: device.data?.ramTotalMb ? fmtBytes(device.data.ramTotalMb * 1024 * 1024) : '—' },
                  { label: 'GPU', value: gpu?.name ?? '—' },
                  { label: 'Driver', value: gpu?.driver ?? '—', mono: true },
                  { label: 'VRAM', value: gpu ? `${fmtNum(gpu.vramTotalMb)} MB` : '—' },
                ]}
              />
            </PanelBody>
          </Panel>
        </div>
      </div>

      {benchmark ? (
        <Panel>
          <PanelHeader
            title="Benchmark result"
            subtitle={`${benchmark.modelId} · ${benchmark.backend?.toUpperCase()} · ${benchmark.iterations} iterations · ${benchmark.generatedAt}`}
            icon={<Activity />}
            actions={<Badge tone="ok">{benchmark.fpsEquivalent.toFixed(1)} fps equivalent</Badge>}
          />
          <PanelBody className="grid grid-cols-2 gap-3 md:grid-cols-6">
            <Readout label="Cold start" value={benchmark.coldStartMs.toFixed(1)} unit="ms" hint="first run incl. lazy init" />
            <Readout label="Avg" value={benchmark.avgMs.toFixed(1)} unit="ms" />
            <Readout label="P50" value={benchmark.p50Ms.toFixed(1)} unit="ms" />
            <Readout label="P95" value={benchmark.p95Ms.toFixed(1)} unit="ms" />
            <Readout label="Min / Max" value={`${benchmark.minMs.toFixed(0)}/${benchmark.maxMs.toFixed(0)}`} unit="ms" />
            <div className="flex flex-col gap-1">
              <span className="text-[10px] font-medium tracking-[0.1em] text-ink-600 uppercase">Warm-up effect</span>
              <Progress value={Math.min(100, (benchmark.avgMs / Math.max(benchmark.coldStartMs, 0.1)) * 100)} tone="brand" />
              <span className="text-[10.5px] text-ink-500">
                avg is {((benchmark.avgMs / Math.max(benchmark.coldStartMs, 0.1)) * 100).toFixed(0)}% of cold start
              </span>
            </div>
          </PanelBody>
        </Panel>
      ) : null}

      <Callout tone="info" title="Model license policy">
        Weights ship only after a review of code, weights, training data and dependencies (<code>MODEL_LICENSES.md</code>).
        YOLO / Ultralytics weights are AGPL-3.0 and are explicitly rejected for this MIT-licensed product.
      </Callout>

      <Drawer
        open={!!selected}
        onClose={() => setSelected(null)}
        title={selected?.name ?? ''}
        subtitle={selected ? `${selected.task} · ${selected.format.toUpperCase()}` : undefined}
        badge={selected ? <ProvenanceBadge source="model_inference" /> : null}
      >
        {selected ? (
          <div className="flex flex-col gap-4">
            <KeyValue
              items={[
                { label: 'Model id', value: selected.id, mono: true },
                { label: 'File', value: selected.fileName, mono: true },
                { label: 'Classes', value: String(selected.classes) },
                { label: 'Size', value: `${selected.sizeMb} MB`, mono: true },
                { label: 'License', value: selected.license },
                { label: 'State', value: selected.state },
                { label: 'Input shape', value: selected.inputShape ? JSON.stringify(selected.inputShape) : '—', mono: true },
                { label: 'Backend', value: selected.backend?.toUpperCase() ?? '—' },
              ]}
            />
            <div>
              <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">SHA-256 (integrity checked on load)</p>
              <code className="block break-all rounded bg-graphite-950 p-2 font-mono text-[10.5px] text-ink-400">
                {selected.sha256 ?? '—'}
              </code>
            </div>
            <div>
              <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">Source & license</p>
              <p className="text-[12px] text-ink-300">{selected.description}</p>
              <div className="mt-1 flex flex-wrap gap-3 text-[11.5px]">
                {selected.source ? (
                  <a href={selected.source} target="_blank" rel="noreferrer" className="text-teal-300 hover:underline">
                    {selected.source}
                  </a>
                ) : null}
                {selected.licenseUrl ? (
                  <a href={selected.licenseUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-teal-300 hover:underline">
                    <ShieldCheck className="size-3" /> {selected.license}
                  </a>
                ) : null}
              </div>
            </div>
            {activeModel?.modelId === selected.id && activeModel.model ? (
              <div>
                <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">ONNX signature</p>
                <KeyValue
                  columns={1}
                  items={[
                    { label: 'Inputs', value: activeModel.model.inputs.map((i) => `${i.name} ${i.dtype} ${JSON.stringify(i.shape)}`).join(' · '), mono: true },
                    {
                      label: 'Outputs',
                      value: activeModel.model.outputs.map((o) => JSON.stringify(o.shape)).join(' · '),
                      mono: true,
                    },
                    { label: 'Preprocess', value: JSON.stringify(activeModel.model.preprocessing), mono: true },
                    { label: 'SHA-256', value: activeModel.model.sha256.slice(0, 24) + '…', mono: true },
                  ]}
                />
              </div>
            ) : null}
            {activeModel?.modelId === selected.id ? (
              <div>
                <p className="mb-1 text-[10.5px] tracking-[0.08em] text-ink-600 uppercase">Latency (live session)</p>
                <KeyValue
                  items={[
                    { label: 'Samples', value: String(activeModel.metrics.count), mono: true },
                    { label: 'Avg', value: `${activeModel.metrics.avgMs?.toFixed(2) ?? '—'} ms`, mono: true },
                    { label: 'P95', value: `${activeModel.metrics.p95Ms?.toFixed(2) ?? '—'} ms`, mono: true },
                    { label: 'Max', value: `${activeModel.metrics.maxMs?.toFixed(2) ?? '—'} ms`, mono: true },
                  ]}
                />
              </div>
            ) : null}
          </div>
        ) : null}
      </Drawer>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        <ModelIntegrityPanel />
        <BackupPanel />
      </div>

      <p className="flex items-center justify-center gap-1.5 text-center font-mono text-[10px] text-ink-700">
        <ScanSearch className="size-3" /> inference runs locally on the edge node; no data leaves this machine
      </p>
    </div>
  )
}

export { Download }

