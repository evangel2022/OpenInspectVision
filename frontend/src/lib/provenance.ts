export type DataProvenance =
  | 'model_inference'
  | 'classical_cv'
  | 'replay'
  | 'simulation'
  | 'fixture'

export const PROVENANCE_LABELS: Record<DataProvenance, string> = {
  model_inference: 'MODEL INFERENCE',
  classical_cv: 'CLASSICAL CV',
  replay: 'REPLAY',
  simulation: 'SIMULATION',
  fixture: 'DEMO FIXTURE',
}

export const PROVENANCE_DESCRIPTIONS: Record<DataProvenance, string> = {
  model_inference: 'Real neural-network inference executed locally on this device.',
  classical_cv: 'OpenCV classical / rule-based vision. Not a trained model.',
  replay: 'Recorded inference session being replayed. No live compute is running.',
  simulation: 'Produced by the virtual robot / virtual camera simulation layer.',
  fixture: 'Static demo data shipped to show UI states. Not a live measurement.',
}

export function isRealInference(p: DataProvenance): boolean {
  return p === 'model_inference'
}
