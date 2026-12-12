import type { LiveSession, VisionSource } from '../types'

export function fixtureSources(): VisionSource[] {
  return [
    {
      id: 'src-virtual-a',
      name: 'Virtual camera · Corridor A',
      kind: 'virtual',
      width: 1280,
      height: 720,
      fps: 25,
      durationSec: null,
      provenance: 'simulation',
    },
    {
      id: 'src-virtual-b',
      name: 'Virtual camera · Pump Room P-2',
      kind: 'virtual',
      width: 1280,
      height: 720,
      fps: 25,
      durationSec: null,
      provenance: 'simulation',
    },
  ]
}

export function fixtureSession(): LiveSession {
  return {
    id: 'sess-demo',
    source: fixtureSources()[0],
    modelId: 'mdl-placeholder',
    backend: 'cpu',
    state: 'idle',
    startedAt: null,
  }
}
