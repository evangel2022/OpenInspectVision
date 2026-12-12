import type { Camera } from '../types'
import { ago } from './time'

export function fixtureCameras(): Camera[] {
  return [
    {
      id: 'cam-01',
      name: 'Corridor A — Entry',
      zone: 'Zone A · Corridor',
      kind: 'virtual',
      status: 'online',
      fps: 25,
      resolution: '1280×720',
      lastFrameAt: ago(0.2),
      dropRatePct: 0.4,
      provenance: 'simulation',
    },
    {
      id: 'cam-02',
      name: 'Pump Room P-2',
      zone: 'Zone B · Utility',
      kind: 'virtual',
      status: 'online',
      fps: 25,
      resolution: '1280×720',
      lastFrameAt: ago(0.1),
      dropRatePct: 0,
      provenance: 'simulation',
    },
    {
      id: 'cam-03',
      name: 'Storage Rack West',
      zone: 'Zone C · Storage',
      kind: 'file',
      status: 'offline',
      fps: 0,
      resolution: '—',
      lastFrameAt: ago(3720),
      dropRatePct: 0,
      provenance: 'simulation',
    },
  ]
}
