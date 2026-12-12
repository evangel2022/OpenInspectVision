import type { Detector, VisionSessionState } from '../types'

/**
 * The product ships with ZERO detectors in Phase 1: the vision engine is
 * Phase 2 work. The Live Vision page therefore starts in an honest
 * "no model / no detector" state and can only render real overlays once
 * /api/v1/vision/session reports an active detector.
 */
export function fixtureDetectors(): Detector[] {
  return []
}

export function fixtureVisionSession(): VisionSessionState {
  return {
    id: null,
    state: null,
    source: null,
    detector: null,
    backend: null,
    fps: null,
    endToEndP95Ms: null,
    framesProcessed: 0,
    startedAt: null,
  }
}
