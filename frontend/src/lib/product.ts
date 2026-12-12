export const PRODUCT = {
  name: 'OpenInspect Vision',
  version: '0.1.0',
  codename: 'Industrial Intelligence Workstation',
  positioning: 'Edge-First Robotics Vision Platform',
  apiVersion: 'v1',
  /** Which implementation phase produced the running build. */
  phase: 'Phase 4 · Edge runtime & release hardening',
  phaseLabel: 'RELEASE CANDIDATE',
} as const

export type ProductInfo = typeof PRODUCT
