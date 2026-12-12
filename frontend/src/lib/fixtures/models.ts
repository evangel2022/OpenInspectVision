import type { ModelDescriptor } from '../types'

export function fixtureModels(): ModelDescriptor[] {
  return [
    {
      id: 'mdl-placeholder',
      name: 'No model installed',
      version: '—',
      task: 'object-detection',
      format: 'onnx',
      sizeMb: 0,
      inputShape: '—',
      outputs: '—',
      classes: 0,
      license: '—',
      source: 'Landing in Phase 2 · license-verified ONNX weights',
      state: 'unloaded',
      backend: 'cpu',
      device: 'CPU',
      lastLoadMs: null,
      avgInferenceMs: null,
      p95InferenceMs: null,
      provenance: 'fixture',
    },
  ]
}
