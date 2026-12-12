import type {
  ApiEnvelope,
  BackendAvailability,
  Camera,
  Detector,
  DeviceInfo,
  InspectionEvent,
  InspectionRoute,
  InspectionTask,
  ModelDescriptor,
  OverviewSnapshot,
  ReportRecord,
  RobotState,
  RuntimeSnapshot,
  VisionSessionState,
  VisionSource,
} from './types'
import type {
  BenchmarkWire,
  BackendWire,
  DetectorWire,
  ModelStateWire,
  ModelWire,
  VisionApiError,
  VisionSessionWire,
  VisionSourceWire,
} from './vision-types'
import type {
  DbHealthWire,
  EventDetailWire,
  EventFilters,
  EventSeverityName,
  EventWire,
  BusinessOverviewWire,
  Paged,
  RunDetailWire,
  RunReportWire,
  RunStatusName,
  RunWire,
  SummaryWire,
  DiagnosticsWire,
  ModelRegistryWire,
  BackupEntryWire,
  RestoreResultWire,
  TaskDetailWire,
  TaskFilters,
  TaskWire,
} from './business-types'
import { PRODUCT } from './product'

/**
 * Typed API client — the ONLY data entry point for the UI.
 *
 * Contract with the backend: every response body is
 * ApiEnvelope<T> = { data, transport, generatedAt }.
 *
 * Phase 1: the FastAPI edge service only implements /api/v1/system/*. Domains
 * that are not implemented yet fall back to demo fixtures
 * (transport = 'demo-fixture'), which the UI labels. As Phase 2/3 land the
 * endpoints, the same call starts returning transport = 'local-api'.
 *
 * Design rule: pages never import fixtures directly.
 */

const API_BASE = '/api/v1'

export class ApiUnavailableError extends Error {
  constructor(path: string, cause?: unknown) {
    super(`Local API unavailable for ${path}`)
    this.name = 'ApiUnavailableError'
    this.cause = cause
  }
}

/** Structured error returned by the vision API (no silent fallbacks for these). */
export class VisionApiRequestError extends Error {
  readonly status: number
  readonly info: VisionApiError

  constructor(status: number, info: VisionApiError) {
    super(info.message)
    this.name = 'VisionApiRequestError'
    this.status = status
    this.info = info
  }
}

function parseVisionError(status: number, body: unknown): VisionApiRequestError {
  const detail = (body as { detail?: unknown })?.detail
  if (detail && typeof detail === 'object' && 'code' in detail && 'message' in detail) {
    return new VisionApiRequestError(status, detail as VisionApiError)
  }
  if (typeof detail === 'string') return new VisionApiRequestError(status, { code: 'error', message: detail })
  return new VisionApiRequestError(status, { code: 'error', message: `request failed (${status})` })
}

async function requestJson<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  body?: unknown,
  timeoutMs = 30000,
): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    })
    const text = await res.text()
    const parsed = text ? JSON.parse(text) : null
    if (!res.ok) throw parseVisionError(res.status, parsed)
    return (parsed as ApiEnvelope<T>).data
  } finally {
    clearTimeout(timer)
  }
}

async function getVisionJson<T>(path: string, timeoutMs = 4000): Promise<ApiEnvelope<T>> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(`${API_BASE}${path}`, { headers: { Accept: 'application/json' }, signal: ctrl.signal })
    if (!res.ok) throw parseVisionError(res.status, await res.json().catch(() => ({})))
    return (await res.json()) as ApiEnvelope<T>
  } finally {
    clearTimeout(timer)
  }
}

async function getJson<T>(path: string, timeoutMs = 1500): Promise<ApiEnvelope<T>> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: { Accept: 'application/json' },
      signal: ctrl.signal,
    })
    if (!res.ok) throw new ApiUnavailableError(path, `HTTP ${res.status}`)
    return (await res.json()) as ApiEnvelope<T>
  } finally {
    clearTimeout(timer)
  }
}

export function fixture<T>(data: T): ApiEnvelope<T> {
  return { data, transport: 'demo-fixture', generatedAt: new Date().toISOString() }
}

async function withFallback<T>(
  path: string,
  loader: () => Promise<ApiEnvelope<T>> | ApiEnvelope<T>,
): Promise<ApiEnvelope<T>> {
  try {
    return await getJson<T>(path)
  } catch {
    return loader()
  }
}

export const api = {
  /** Direct probe used by the runtime badge (no fallback). */
  async probeRuntime(): Promise<Partial<RuntimeSnapshot>> {
    const started = performance.now()
    try {
      const env = await getJson<{ hostname: string; version: string }>('/system/health', 1200)
      return {
        online: true,
        transport: 'local-api',
        hostname: env.data.hostname,
        version: env.data.version,
        probeLatencyMs: performance.now() - started,
        lastProbeAt: new Date().toISOString(),
        reason: null,
      }
    } catch (e) {
      return {
        online: false,
        transport: 'demo-fixture',
        hostname: 'local-edge',
        version: PRODUCT.version,
        probeLatencyMs: null,
        lastProbeAt: new Date().toISOString(),
        reason: e instanceof ApiUnavailableError ? 'edge service not running' : 'network error',
      }
    }
  },

  async overview() {
    const f = await import('./fixtures/overview')
    return withFallback<OverviewSnapshot>('/system/overview', () => fixture(f.fixtureOverview()))
  },

  async cameras() {
    const f = await import('./fixtures/cameras')
    return withFallback<Camera[]>('/cameras', () => fixture(f.fixtureCameras()))
  },

  async device() {
    const f = await import('./fixtures/device')
    return withFallback<DeviceInfo>('/system/device', () => fixture(f.fixtureDevice()))
  },

  async backendMatrix() {
    const f = await import('./fixtures/inspection')
    return withFallback<BackendAvailability[]>('/models/backends', () => fixture(f.fixtureBackends()))
  },

  async models() {
    const f = await import('./fixtures/models')
    return withFallback<ModelDescriptor[]>('/models', () => fixture(f.fixtureModels()))
  },

  async sources() {
    const f = await import('./fixtures/live')
    return withFallback<VisionSource[]>('/vision/sources', () => fixture(f.fixtureLiveSources()))
  },

  async detectors() {
    const f = await import('./fixtures/vision-session')
    return withFallback<Detector[]>('/vision/detectors', () => fixture(f.fixtureDetectors()))
  },

  async visionSession() {
    const f = await import('./fixtures/vision-session')
    return withFallback<VisionSessionState>('/vision/session', () => fixture(f.fixtureVisionSession()))
  },

  /** Live engine session straight from the edge service (no fixture fallback). */
  session: () => getVisionJson<VisionSessionWire>('/vision/session'),

  async routes() {
    const f = await import('./fixtures/inspection')
    return withFallback<InspectionRoute[]>('/inspection/routes', () => fixture(f.fixtureRoutes()))
  },

  async tasks() {
    const f = await import('./fixtures/inspection')
    return withFallback<InspectionTask[]>('/inspection/tasks', () => fixture(f.fixtureTasks()))
  },

  async robot() {
    const f = await import('./fixtures/inspection')
    return withFallback<RobotState>('/inspection/robot', () => fixture(f.fixtureRobot()))
  },

  async events() {
    const f = await import('./fixtures/events')
    return withFallback<InspectionEvent[]>('/events', () => fixture(f.fixtureEvents()))
  },

  async reports() {
    const f = await import('./fixtures/reports')
    return withFallback<ReportRecord[]>('/reports', () => fixture(f.fixtureReports()))
  },
}

/**
 * Vision engine API (Phase 2) — always talks to the real edge service.
 * Errors are surfaced to the operator, never replaced with simulated output.
 */
export const visionApi = {
  session: () => getVisionJson<VisionSessionWire>('/vision/session'),
  sources: () => getVisionJson<VisionSourceWire[]>('/vision/sources'),
  models: () => getVisionJson<ModelWire[]>('/models'),
  modelState: () => getVisionJson<ModelStateWire>('/models/state'),
  detectors: () => getVisionJson<DetectorWire[]>('/models/detectors'),
  backends: () => getVisionJson<BackendWire[]>('/models/backends'),

  async uploadSource(file: File): Promise<VisionSourceWire> {
    const form = new FormData()
    form.append('file', file, file.name)
    const ctrl = new AbortController()
    const timer = setTimeout(() => ctrl.abort(), 120000)
    try {
      const res = await fetch(`${API_BASE}/vision/sources`, { method: 'POST', body: form })
      const parsed = await res.json()
      if (!res.ok) throw parseVisionError(res.status, parsed)
      return (parsed as ApiEnvelope<VisionSourceWire>).data
    } finally {
      clearTimeout(timer)
    }
  },

  deleteSource: (id: string) => requestJson<{ id: string; deleted: boolean }>('DELETE', `/vision/sources/${id}`),
  start: (payload: { sourceId: string; modelId?: string; backend?: string; targetFps?: number; queueCapacity?: number }) =>
    requestJson<VisionSessionWire>('POST', '/vision/session/start', payload),
  pause: () => requestJson<VisionSessionWire>('POST', '/vision/session/pause'),
  resume: () => requestJson<VisionSessionWire>('POST', '/vision/session/resume'),
  stop: () => requestJson<VisionSessionWire>('POST', '/vision/session/stop'),
  loadModel: (modelId?: string, backend = 'auto') => requestJson<ModelStateWire>('POST', '/models/load', { modelId, backend }),
  unloadModel: () => requestJson<ModelStateWire>('POST', '/models/unload'),
  switchModel: (modelId: string, backend = 'auto') =>
    requestJson<ModelStateWire & { previousModelId: string | null; sessionStopped: boolean }>('POST', '/models/switch', {
      modelId,
      backend,
    }),
  benchmark: (iterations = 30, backend?: string) =>
    requestJson<BenchmarkWire>('POST', '/models/benchmark', { iterations, backend }, 180000),
}

/** WebSocket URL for the live frame stream (same origin). */
export function visionSocketUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/ws/vision`
}

/* -------------------------------------------------------------------------- */
/* Phase 3 — persisted inspection workflow                                    */
/* -------------------------------------------------------------------------- */

/**
 * Business API client. Unlike the Phase 1 domain getters these never fall back
 * to fixtures: a business page must show a real load/empty/error state instead
 * of silently rendering demo data.
 */
function query(params: Record<string, unknown> | object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params as Record<string, unknown>)) {
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const businessApi = {
  // tasks
  tasks: (filters: TaskFilters = {}) => requestJson<Paged<TaskWire>>('GET', `/tasks${query(filters)}`),
  task: (id: string) => requestJson<TaskDetailWire>('GET', `/tasks/${id}`),
  createTask: (body: {
    name: string
    description?: string
    sourceId?: string | null
    modelId?: string | null
    configuration?: Record<string, unknown>
    operator?: string
  }) => requestJson<TaskWire>('POST', '/tasks', body, 15000),
  updateTask: (id: string, body: Partial<{ name: string; description: string; sourceId: string | null; modelId: string | null }>) =>
    requestJson<TaskWire>('PATCH', `/tasks/${id}`, body),
  deleteTask: (id: string) => requestJson<{ id: string; deleted: boolean }>('DELETE', `/tasks/${id}`),
  startTask: (id: string, body: { sourceId?: string; targetFps?: number; queueCapacity?: number; loop?: boolean } = {}) =>
    requestJson<{ task: TaskWire; run: RunWire; engine: unknown }>('POST', `/tasks/${id}/start`, body, 60000),
  pauseTask: (id: string) => requestJson<{ task: TaskWire }>('POST', `/tasks/${id}/pause`),
  resumeTask: (id: string) => requestJson<{ task: TaskWire }>('POST', `/tasks/${id}/resume`),
  stopTask: (id: string, status: 'completed' | 'cancelled' | 'interrupted' = 'completed') =>
    requestJson<{ task: TaskWire; run: RunWire | null }>('POST', `/tasks/${id}/stop`, { status }, 30000),
  cancelTask: (id: string) => requestJson<{ task: TaskWire }>('POST', `/tasks/${id}/cancel`),

  // events
  events: (filters: EventFilters = {}) => requestJson<Paged<EventWire>>('GET', `/events${query(filters)}`),
  event: (id: string) => requestJson<EventDetailWire>('GET', `/events/${id}`),
  createManualEvent: (body: {
    severity: EventSeverityName
    description: string
    category?: string
    taskId?: string | null
    operator?: string
  }) => requestJson<EventWire>('POST', '/events', body, 15000),
  acknowledgeEvent: (id: string, operator = 'local') =>
    requestJson<EventWire>('POST', `/events/${id}/acknowledge`, { operator }),
  resolveEvent: (id: string, note: string, operator = 'local') =>
    requestJson<EventWire>('POST', `/events/${id}/resolve`, { operator, note }),
  markFalsePositive: (id: string, note: string, operator = 'local') =>
    requestJson<EventWire>('POST', `/events/${id}/false-positive`, { operator, note }),
  reopenEvent: (id: string, operator = 'local') => requestJson<EventWire>('POST', `/events/${id}/reopen`, { operator }),

  // runs
  runs: (filters: { taskId?: string; status?: RunStatusName; limit?: number; offset?: number } = {}) =>
    requestJson<Paged<RunWire>>('GET', `/runs${query(filters)}`),
  run: (id: string) => requestJson<RunDetailWire>('GET', `/runs/${id}`),

  // reports
  summary: (days = 7) => requestJson<SummaryWire>('GET', `/reports/summary?days=${days}`),
  runReport: (id: string) => requestJson<RunReportWire>('GET', `/reports/runs/${id}`),
  overview: () => requestJson<BusinessOverviewWire>('GET', '/reports/overview'),
  dbHealth: () => requestJson<DbHealthWire>('GET', '/db/health'),
  diagnostics: () => requestJson<DiagnosticsWire>('GET', '/system/diagnostics', undefined, 15000),
  modelRegistry: () => requestJson<ModelRegistryWire>('GET', '/models/registry'),
  verifyModels: () => requestJson<ModelRegistryWire>('POST', '/models/registry/verify', undefined, 60000),
  backups: () => requestJson<{ backups: BackupEntryWire[]; directory: string }>('GET', '/backups'),
  createBackup: () => requestJson<BackupEntryWire>('POST', '/backups', undefined, 120000),
  restoreBackup: (fileName: string, confirm: boolean) =>
    requestJson<RestoreResultWire>('POST', '/backups/restore', { fileName, confirm }, 120000),
}

/** Direct download URL for a generated report export. */
export function reportExportUrl(runId: string, format: 'csv' | 'json'): string {
  return `${API_BASE}/reports/runs/${runId}/export?format=${format}`
}

export function summaryExportUrl(format: 'csv' | 'json'): string {
  return `${API_BASE}/reports/summary/export?format=${format}`
}

/** Fetch an export as a Blob so failures surface as errors instead of a blank tab. */
export async function downloadReport(url: string, filename: string): Promise<void> {
  const res = await fetch(url, { headers: { Accept: '*/*' } })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw parseVisionError(res.status, body)
  }
  const blob = await res.blob()
  const href = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = href
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(href), 2000)
}
