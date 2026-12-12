/**
 * Vision engine contract (Phase 2) — mirrors backend/openinspect/schemas/vision.py
 * and the FrameOut payload pushed over /ws/vision.
 */

import type { DataProvenance } from './provenance'

export interface DetectedBox {
  classId: number
  label: string
  score: number
  /** Normalised [x1, y1, x2, y2] in 0..1 image space. */
  bbox: [number, number, number, number]
}

export interface FrameMetricsWire {
  captureLatencyMs: number
  preprocessingLatencyMs: number
  inferenceLatencyMs: number
  postprocessingLatencyMs: number
  endToEndLatencyMs: number
  queueAgeMs: number
}

export type InferenceStatus = 'ok' | 'no_detections' | 'error' | 'skipped'

export interface VisionFrame {
  type: 'frame'
  frameId: number
  sourceId: string
  sourceFrameIndex: number
  timestamp: string
  inferenceStatus: InferenceStatus
  detections: DetectedBox[]
  inferenceLatencyMs: number
  endToEndLatencyMs: number
  metrics: FrameMetricsWire
  fps: number
  provenance: DataProvenance
  droppedFrames: number
  queueDepth: number
  queueCapacity: number
  modelId: string | null
  backend: string | null
  error?: string
  /** Annotated frame (H.264 access unit or JPEG, base64) rendered server-side. */
  frameJpeg?: string | null
  /** MIME type of frameJpeg: "image/jpeg" or "video/mp4; codecs=avc1". */
  frameMime?: string | null
  /** True when the frame was replayed on (re)connect. */
  replay?: boolean
  /** True when the server dropped the image to stay under the transport budget. */
  imageDropped?: boolean
}

export type SessionStateName = 'idle' | 'running' | 'paused' | 'stopped' | 'completed' | 'error'

export interface LatencySummary {
  avg: number | null
  p95: number | null
  max: number | null
  last: number | null
}

export interface PipelineStatsWire {
  sessionId: string
  state: SessionStateName
  fps: number
  framesProcessed: number
  framesDropped: number
  framesFailed: number
  queueDepth: number
  queueCapacity: number
  queueMaxDepth: number
  lastFrameId: number
  startedAt: string | null
  sourceId: string | null
  modelId: string | null
  backend: string | null
  detectionCount: number
  firstFrameAt: string | null
  updatedAt: string | null
  inferenceLatencyMs: LatencySummary
  endToEndLatencyMs: LatencySummary
  queueAgeMs: LatencySummary
}

export interface VisionSessionWire {
  sessionId: string | null
  state: SessionStateName
  sourceId: string | null
  modelId: string | null
  backend: string | null
  stats: PipelineStatsWire | null
  error: string | null
  hub?: { clients: number; framesSent: number; framesDroppedForSlowClients: number }
}

export interface VisionSourceWire {
  id: string
  name: string
  kind: 'image' | 'video' | 'virtual'
  width: number
  height: number
  fps: number
  durationSec: number | null
  frameCount: number | null
  fileName: string
  sizeBytes: number
  importedAt: string
  provenance: DataProvenance
}

export interface DetectorWire {
  id: string
  name: string
  kind: 'model_inference' | 'classical_cv'
  modelId: string | null
  backend: string
  inputSize: string
  classes: string[]
}

export interface ModelWire {
  id: string
  name: string
  version: string
  task: string
  format: string
  fileName: string
  classes: number
  license: string
  licenseUrl: string
  source: string
  description: string
  present: boolean
  state: 'loaded' | 'unloaded' | 'missing' | 'error'
  backend: string | null
  device: string | null
  sizeMb: number
  inputShape: unknown[] | null
  sha256: string | null
  avgInferenceMs: number | null
  p95InferenceMs: number | null
  provenance: string
}

export interface ModelStateWire {
  state: 'loaded' | 'unloaded' | 'error'
  modelId: string | null
  model: {
    id: string
    name: string
    inputs: { name: string; shape: (number | string | null)[]; dtype: string }[]
    outputs: { name: string; shape: (number | string | null)[]; dtype: string }[]
    producer: string
    inputWidth: number
    inputHeight: number
    preprocessing: { layout: string; scale: number; mean: number[]; std: number[]; resize: string; dtype: string }
    description: string
    sha256: string
    sizeBytes: number
  } | null
  backend: string | null
  providers: string[]
  warnings: string[]
  error: string | null
  loadedAt: string | null
  loadMs: number | null
  metrics: {
    count: number
    avgMs: number | null
    minMs: number | null
    maxMs: number | null
    lastMs: number | null
    p50Ms: number | null
    p95Ms: number | null
    p99Ms: number | null
    stdMs: number | null
  }
  detector: DetectorWire | null
  available: boolean
}

export interface BenchmarkWire {
  modelId: string
  backend: string | null
  iterations: number
  coldStartMs: number
  avgMs: number
  minMs: number
  p50Ms: number
  p95Ms: number
  maxMs: number
  fpsEquivalent: number
  generatedAt: string
}

export interface BackendWire {
  backend: string
  label: string
  provider: string
  available: boolean
  detail: string
}

export interface VisionApiError {
  code: string
  message: string
}

/** Messages pushed over /ws/vision. */
export type VisionMessage =
  | VisionFrame
  | { type: 'hello'; hub: { clients: number; framesSent: number }; session: VisionSessionWire }
  | { type: 'snapshot'; session: VisionSessionWire; hub: { clients: number; framesSent: number } }
  | { type: 'state'; session: VisionSessionWire }
  | { type: 'error'; code: string; message: string }
  | { type: 'pong' }
