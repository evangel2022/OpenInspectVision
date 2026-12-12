import type { OverviewSnapshot, ResourceSample } from '../types'
import { fixtureCameras } from './cameras'
import { fixtureBackends } from './inspection'

export function fixtureResources(): ResourceSample[] {
  const start = new Date('2026-12-11T10:14:00+08:00').getTime()
  return Array.from({ length: 60 }, (_, i) => {
    const w = i / 60
    return {
      t: new Date(start + i * 10_000).toISOString(),
      cpuPct: 18 + 12 * Math.sin(w * 7) + 6 * Math.sin(w * 23) + (i % 5),
      memPct: 41 + 3.5 * Math.sin(w * 3),
      gpuPct: null,
      gpuMemMb: null,
    }
  })
}

/**
 * Phase-1 overview fixture: conservative, all capabilities "off" so that the
 * page never shows fabricated activity when the edge service is unreachable.
 */
export function fixtureOverview(): OverviewSnapshot {
  const backends = fixtureBackends()
  return {
    runtime: {
      product: 'OpenInspect Vision',
      version: '0.1.0',
      mode: 'demo',
      offline: true,
      apiVersion: 'v1',
      startedAt: new Date(Date.now() - 3600_000).toISOString(),
      uptimeSec: 3600,
    },
    device: {
      id: 'edge-node-unresolved',
      hostname: 'local-edge',
      platform: 'unknown',
      arch: 'unknown',
      cpuModel: 'Edge service offline',
      cpuCores: 0,
      cpuThreads: 0,
      ramTotalMb: 0,
      gpu: null,
    },
    system: {
      state: backends.some((b) => b.available) ? 'degraded' : 'offline',
      activePipelines: 0,
      modelLoaded: null,
      modelState: 'unloaded',
      backend: 'cpu',
    },
    inspection: { scheduled: 0, running: 0, completed: 0, failed: 0, completionRatePct: 0 },
    cameras: fixtureCameras(),
    events: { open: 0, acknowledged: 0, resolved: 0, critical: 0, last24h: 0 },
    realtime: {
      fps: 0,
      captureLatencyMs: 0,
      preprocessingLatencyMs: 0,
      inferenceLatencyMs: 0,
      postprocessingLatencyMs: 0,
      endToEndP95Ms: 0,
      queueAgeMs: 0,
      droppedFrames: 0,
      processedFrames: 0,
    },
    resources: fixtureResources(),
    provenance: 'fixture',
  }
}
