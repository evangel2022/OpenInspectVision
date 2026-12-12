import type { DataProvenance } from './provenance'

/* ------------------------------------------------------------------ system */

export interface DeviceInfo {
  id: string
  hostname: string
  platform: string
  arch: string
  cpuModel: string
  cpuCores: number
  cpuThreads: number
  ramTotalMb: number
  gpu: { name: string; driver: string; vramTotalMb: number } | null
}

export interface RuntimeInfo {
  product: string
  version: string
  mode: 'development' | 'demo' | 'production'
  offline: boolean
  apiVersion: string
  startedAt: string
  uptimeSec: number
}

export interface ResourceSample {
  t: string
  cpuPct: number
  memPct: number
  gpuPct: number | null
  gpuMemMb: number | null
}

export interface PipelineStats {
  fps: number
  captureLatencyMs: number
  preprocessingLatencyMs: number
  inferenceLatencyMs: number
  postprocessingLatencyMs: number
  endToEndP95Ms: number
  queueAgeMs: number
  droppedFrames: number
  processedFrames: number
}

export interface OverviewSnapshot {
  runtime: RuntimeInfo
  device: DeviceInfo
  system: {
    state: 'operational' | 'degraded' | 'offline'
    activePipelines: number
    modelLoaded: string | null
    modelState: ModelState
    backend: InferenceBackend
  }
  inspection: {
    scheduled: number
    running: number
    completed: number
    failed: number
    completionRatePct: number
  }
  cameras: Camera[]
  events: {
    open: number
    acknowledged: number
    resolved: number
    critical: number
    last24h: number
  }
  realtime: PipelineStats
  resources: ResourceSample[]
  provenance: DataProvenance
}

export type CameraStatus = 'online' | 'offline' | 'degraded'
export type CameraSourceKind = 'file' | 'stream' | 'virtual' | 'image'

export interface Camera {
  id: string
  name: string
  zone: string
  kind: CameraSourceKind
  status: CameraStatus
  fps: number
  resolution: string
  lastFrameAt: string | null
  dropRatePct: number
  provenance: DataProvenance
}

/* ------------------------------------------------------------------ models */

export type InferenceBackend = 'cpu' | 'cuda' | 'tensorrt' | 'openvino' | 'dml'
export type ModelState = 'loaded' | 'unloaded' | 'loading' | 'error'

export interface ModelDescriptor {
  id: string
  name: string
  version: string
  task: string
  format: 'onnx' | 'engine' | 'xml' | 'other'
  sizeMb: number
  inputShape: string
  outputs: string
  classes: number
  license: string
  source: string
  state: ModelState
  backend: InferenceBackend
  device: string
  lastLoadMs: number | null
  avgInferenceMs: number | null
  p95InferenceMs: number | null
  provenance: DataProvenance
}

export interface BackendAvailability {
  backend: InferenceBackend
  label: string
  available: boolean
  detail: string
}

/* ------------------------------------------------------------------ vision */

export type SourceKind = 'image' | 'video' | 'virtual'

export interface DetectionBox {
  id: string
  classId: number
  label: string
  score: number
  /** Normalised [x1, y1, x2, y2] in 0..1 image space. */
  bbox: [number, number, number, number]
  trackId?: number
}

export interface DetectionFrame {
  frameId: number
  ts: string
  detections: DetectionBox[]
  inferenceMs: number
  endToEndMs: number
  provenance: DataProvenance
}

export interface VisionSource {
  id: string
  name: string
  kind: SourceKind
  width: number
  height: number
  fps: number
  durationSec: number | null
  provenance: DataProvenance
}

export interface LiveSession {
  id: string
  source: VisionSource
  modelId: string
  backend: InferenceBackend
  state: 'idle' | 'running' | 'paused' | 'error'
  startedAt: string | null
}

/** A detector actually wired into the running engine (Phase 2+). */
export interface Detector {
  id: string
  name: string
  kind: 'model_inference' | 'classical_cv'
  modelId: string | null
  backend: InferenceBackend | 'opencv'
  inputSize: string
  classes: string[]
}

/**
 * Authoritative live-session state as reported by the edge service.
 * `null` means the capability does not exist in the running build
 * (Phase 1 ships no vision engine) and the UI must render an honest empty
 * state instead of inventing metrics.
 */
export interface VisionSessionState {
  id: string | null
  state: 'idle' | 'running' | 'paused' | 'error' | null
  source: VisionSource | null
  detector: Detector | null
  backend: InferenceBackend | null
  fps: number | null
  endToEndP95Ms: number | null
  framesProcessed: number
  startedAt: string | null
}

/* --------------------------------------------------------------- inspection */

export type TaskStatus = 'scheduled' | 'running' | 'paused' | 'completed' | 'failed' | 'cancelled'

export interface RouteWaypoint {
  id: string
  name: string
  x: number
  y: number
  kind: 'dock' | 'checkpoint' | 'hazard' | 'inspection'
  status: 'pending' | 'current' | 'done' | 'skipped'
  dwellSec: number
}

export interface InspectionTask {
  id: string
  code: string
  name: string
  routeId: string
  routeName: string
  robotId: string
  status: TaskStatus
  progressPct: number
  waypointsDone: number
  waypointsTotal: number
  eventsFound: number
  startedAt: string | null
  finishedAt: string | null
  etaSec: number | null
  operator: string
  provenance: DataProvenance
}

export interface InspectionRoute {
  id: string
  name: string
  area: string
  estimatedMin: number
  waypoints: RouteWaypoint[]
}

export interface RobotState {
  id: string
  name: string
  status: 'idle' | 'patrolling' | 'charging' | 'fault' | 'offline'
  batteryPct: number
  x: number
  y: number
  headingDeg: number
  speedMps: number
  currentWaypoint: string | null
  poseAgeMs: number
  provenance: DataProvenance
}

/* ------------------------------------------------------------------- events */

export type EventSeverity = 'critical' | 'major' | 'minor' | 'info'
export type EventStatus = 'open' | 'acknowledged' | 'resolved' | 'false_positive'

export interface InspectionEvent {
  id: string
  code: string
  title: string
  description: string
  severity: EventSeverity
  status: EventStatus
  category: string
  taskId: string | null
  cameraId: string
  zone: string
  createdAt: string
  updatedAt: string
  acknowledgedBy: string | null
  resolvedBy: string | null
  confidence: number
  evidenceIds: string[]
  provenance: DataProvenance
}

export interface Evidence {
  id: string
  eventId: string
  kind: 'image' | 'clip' | 'frame-sequence'
  caption: string
  createdAt: string
  width: number
  height: number
  bytes: number
  /** URL that serves the evidence asset (empty for synthetic demo frames). */
  url: string
  detections: DetectionBox[]
  /** Deterministic seed for the synthetic demo frame renderer. */
  seed?: number
}

/* ------------------------------------------------------------------ reports */

export interface ReportRecord {
  id: string
  title: string
  taskId: string
  taskCode: string
  routeName: string
  createdAt: string
  rangeStart: string
  rangeEnd: string
  events: number
  criticalEvents: number
  evidenceCount: number
  durationSec: number
  formats: ('html' | 'pdf')[]
  provenance: DataProvenance
}

/* --------------------------------------------------------------------- api */

export interface ApiEnvelope<T> {
  data: T
  /** Transport that produced the payload. Surfaced in the UI status bar. */
  transport: 'local-api' | 'demo-fixture'
  generatedAt: string
}

/** Live transport state consumed by the shell / status bar. */
export interface RuntimeSnapshot {
  online: boolean
  transport: 'local-api' | 'demo-fixture'
  hostname: string
  version: string
  probeLatencyMs: number | null
  lastProbeAt: string | null
  /** Why the local API is unreachable, if it is. */
  reason: string | null
}
