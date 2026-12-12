/**
 * Phase 3 wire types — the persisted inspection workflow (SQLite-backed).
 *
 * These mirror `backend/openinspect/schemas/business.py` exactly. Every record
 * carries a `provenance` value so the UI can never mix real inference with
 * simulated or manually entered data.
 */

export type TaskStatusName =
  | 'scheduled'
  | 'running'
  | 'paused'
  | 'completed'
  | 'interrupted'
  | 'failed'
  | 'cancelled'

export type RunStatusName = 'running' | 'paused' | 'completed' | 'stopped' | 'interrupted' | 'failed'
export type EventStatusName = 'open' | 'acknowledged' | 'resolved' | 'false_positive'
export type EventSeverityName = 'critical' | 'major' | 'minor' | 'info'
export type BusinessProvenance = 'model_inference' | 'manual' | 'simulation'

export interface PageMeta {
  total: number
  limit: number
  offset: number
  page: number
  pages: number
}

export interface Paged<T> {
  items: T[]
  meta: PageMeta
}

export interface TaskWire {
  id: string
  code: string
  name: string
  description: string
  sourceId: string | null
  modelId: string | null
  status: TaskStatusName
  configuration: Record<string, unknown>
  createdAt: string
  updatedAt: string
  startedAt: string | null
  completedAt: string | null
  currentRunId: string | null
  operator: string
  provenance: BusinessProvenance
}

export interface TaskDetailWire extends TaskWire {
  latestRun: RunWire | null
  eventCount: number
}

export interface RunWire {
  id: string
  taskId: string
  sessionId: string | null
  sourceId: string | null
  sourceName: string | null
  modelId: string | null
  backend: string | null
  status: RunStatusName
  startTime: string
  endTime: string | null
  elapsedSeconds: number | null
  processedFrames: number
  droppedFrames: number
  failedFrames: number
  averageFps: number | null
  p50LatencyMs: number | null
  p95LatencyMs: number | null
  p95E2eMs: number | null
  modelLoadMs: number | null
  eventsTotal: number
  eventsOpen: number
  eventsBySeverity: Record<string, number>
  resultSummary: Record<string, unknown>
  errorSummary: string | null
  provenance: BusinessProvenance
}

export interface RunDetailWire extends RunWire {
  task: TaskWire | null
  events: EventWire[]
  eventTotal: number
}

export interface EventDetectionWire {
  label?: string
  score?: number
  bbox?: number[]
  [key: string]: unknown
}

export interface EventWire {
  id: string
  code: string
  taskId: string | null
  runId: string | null
  eventType: string
  severity: EventSeverityName
  category: string
  confidence: number | null
  description: string
  sourceId: string | null
  sourceName: string | null
  frameId: number | null
  timestamp: string
  provenance: BusinessProvenance
  status: EventStatusName
  dedupeKey: string | null
  acknowledgedAt: string | null
  acknowledgedBy: string | null
  resolvedAt: string | null
  resolvedBy: string | null
  resolutionNote: string | null
  operator: string | null
  detections: EventDetectionWire[]
  createdAt: string
}

export interface EventDetailWire extends EventWire {
  evidence: { id: string; kind: string; mime: string; url: string; caption: string }[]
}

export interface RunReportWire {
  reportType: 'inspection-run'
  generatedAt: string
  provenance: { events: BusinessProvenance; metrics: string; note: string }
  task: TaskWire | null
  run: RunWire
  statistics: {
    processedFrames: number
    droppedFrames: number
    failedFrames: number
    averageFps: number | null
    p50LatencyMs: number | null
    p95LatencyMs: number | null
    p95EndToEndMs: number | null
    elapsedSeconds: number | null
    modelLoadMs: number | null
    unavailable: string[]
  }
  events: {
    total: number
    bySeverity: Record<string, number>
    byStatus: Record<string, number>
    items: EventWire[]
  }
  source: string | null
  model: string | null
  backend: string | null
}

export interface SummaryWire {
  generatedAt: string
  windowDays: number
  tasks: { total: number; byStatus: Record<string, number>; completionRatePct: number }
  events: {
    total: number
    byStatus: Record<string, number>
    bySeverity: Record<string, number>
    last24h: number
    windowCount: number
  }
  runs: {
    total: number
    byStatus: Record<string, number>
    window: RunAggregateWire
    overall: RunAggregateWire
  }
  recentRuns: RunWire[]
  recentEvents: EventWire[]
  categories: string[]
  provenance: { modelInference: number; manual: number; simulation: number }
}

export interface RunAggregateWire {
  runs: number
  frames: number
  dropped: number
  events: number
  seconds: number
  avgFps: number | null
}

export interface BusinessOverviewWire {
  tasks: {
    total: number
    byStatus: Record<string, number>
    activeTaskId: string | null
    activeTaskCode: string | null
  }
  events: {
    total: number
    byStatus: Record<string, number>
    bySeverity: Record<string, number>
    open: number
    critical: number
  }
  runs: { total: number; latest: RunWire[]; aggregate: RunAggregateWire }
  generatedAt: string
}

export interface DbHealthWire {
  database: {
    ok: boolean
    path: string
    journalMode: string
    schemaVersion: number
    tables: string[]
    quickCheck: string
    sizeBytes: number
  }
  counts: { tasks: number; events: number; runs: number; models: number }
}

export interface BusinessApiError {
  code: string
  message: string
}

/** Filters accepted by the events and tasks endpoints. */
export interface TaskFilters {
  status?: TaskStatusName
  sourceId?: string
  q?: string
  limit?: number
  offset?: number
}

export interface EventFilters {
  status?: EventStatusName
  severity?: EventSeverityName
  category?: string
  taskId?: string
  runId?: string
  provenance?: BusinessProvenance
  since?: string
  until?: string
  q?: string
  sort?: 'asc' | 'desc'
  limit?: number
  offset?: number
}

/* ------------------------------------------------------- Phase 4 operations */

export interface HealthCheckWire {
  name: string
  status: 'ok' | 'warn' | 'fail'
  detail: string
  code: string | null
  data: Record<string, unknown>
}

export interface LogStatusWire {
  directory: string
  files: { name: string; sizeBytes: number }[]
  totalBytes: number
  maxTotalBytes: number
  freeBytes: number | null
  diskGuardBytes: number
  ok: boolean
}

export interface ModelProblemWire {
  id: string
  status: string
  error: string | null
  license?: string
  licenseOk?: boolean
}

export interface RegistryModelWire {
  id: string
  name: string
  version: string
  status: string
  integrityOk: boolean
  licenseOk: boolean
  usable: boolean
  license: string
  sha256: string
  modelPath: string
  sizeBytes: number | null
  lastVerifiedAt: string | null
  lastLoadedAt: string | null
  lastError: string | null
  verification: Record<string, unknown>
}

export interface ModelRegistryWire {
  models: RegistryModelWire[]
  usable: string[]
  problems: ModelProblemWire[]
  engine?: Record<string, unknown>
}

export interface BackupEntryWire {
  path: string
  fileName: string
  sizeBytes: number
  createdAt: string
  schemaVersion: number
  integrity: string
}

export interface RestoreResultWire {
  restoredFrom: string
  safetyCopy: string | null
  schemaVersion: number
  integrity: string
  restartRequired: boolean
  message: string
}

export interface DiagnosticsWire {
  status: 'ok' | 'warn' | 'fail'
  checks: HealthCheckWire[]
  logs: LogStatusWire
  models: ModelRegistryWire | null
  backups: BackupEntryWire[]
  version: string
}
