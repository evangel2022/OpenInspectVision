import type { DeviceInfo } from '../types'

/**
 * Placeholder device descriptor used only when the edge service is unreachable.
 * Numeric hardware facts are intentionally "pending": the UI must not invent
 * hardware readings. Real values arrive from /api/v1/system/device.
 */
export function fixtureDevice(): DeviceInfo {
  return {
    id: 'edge-node-unresolved',
    hostname: 'local-edge',
    platform: 'unknown',
    arch: 'unknown',
    cpuModel: 'Unavailable — edge service offline',
    cpuCores: 0,
    cpuThreads: 0,
    ramTotalMb: 0,
    gpu: null,
  }
}
