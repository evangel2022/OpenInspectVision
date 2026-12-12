import type { BackendAvailability, InspectionRoute, InspectionTask, RobotState } from '../types'
import { ago } from './time'

export function fixtureRoutes(): InspectionRoute[] {
  return [
    {
      id: 'route-a',
      name: 'Zone A · North Loop',
      area: 'Warehouse North',
      estimatedMin: 6,
      waypoints: [
        { id: 'a-1', name: 'Dock 1', x: 8, y: 18, kind: 'dock', status: 'done', dwellSec: 0 },
        { id: 'a-2', name: 'Corridor A-12', x: 26, y: 22, kind: 'checkpoint', status: 'done', dwellSec: 8 },
        { id: 'a-3', name: 'Valve V-204', x: 44, y: 40, kind: 'inspection', status: 'current', dwellSec: 12 },
        { id: 'a-4', name: 'Pump P-2', x: 62, y: 30, kind: 'inspection', status: 'pending', dwellSec: 10 },
        { id: 'a-5', name: 'Hazard Zone H-1', x: 74, y: 58, kind: 'hazard', status: 'pending', dwellSec: 6 },
        { id: 'a-6', name: 'Loading Bay', x: 52, y: 74, kind: 'inspection', status: 'pending', dwellSec: 10 },
        { id: 'a-7', name: 'Dock 1 (return)', x: 8, y: 18, kind: 'dock', status: 'pending', dwellSec: 0 },
      ],
    },
    {
      id: 'route-b',
      name: 'Zone C · Storage Sweep',
      area: 'Rack Hall C',
      estimatedMin: 9,
      waypoints: [
        { id: 'b-1', name: 'Aisle C-1', x: 12, y: 24, kind: 'checkpoint', status: 'done', dwellSec: 5 },
        { id: 'b-2', name: 'Aisle C-2', x: 30, y: 48, kind: 'checkpoint', status: 'done', dwellSec: 5 },
        { id: 'b-3', name: 'Aisle C-3', x: 48, y: 70, kind: 'checkpoint', status: 'done', dwellSec: 5 },
        { id: 'b-4', name: 'Fire Exit F-3', x: 70, y: 66, kind: 'hazard', status: 'done', dwellSec: 8 },
        { id: 'b-5', name: 'Charging Bay', x: 22, y: 14, kind: 'dock', status: 'done', dwellSec: 0 },
      ],
    },
    {
      id: 'route-c',
      name: 'Utility Ring',
      area: 'Pump & Electrical',
      estimatedMin: 12,
      waypoints: [
        { id: 'c-1', name: 'Pump P-1', x: 16, y: 22, kind: 'inspection', status: 'done', dwellSec: 10 },
        { id: 'c-2', name: 'Pump P-2', x: 38, y: 36, kind: 'inspection', status: 'done', dwellSec: 10 },
        { id: 'c-3', name: 'Electrical Panel E-7', x: 60, y: 58, kind: 'hazard', status: 'pending', dwellSec: 8 },
        { id: 'c-4', name: 'Drain Grate D-4', x: 80, y: 74, kind: 'inspection', status: 'pending', dwellSec: 6 },
        { id: 'c-5', name: 'Dock 1', x: 8, y: 18, kind: 'dock', status: 'pending', dwellSec: 0 },
      ],
    },
  ]
}

export function fixtureTasks(): InspectionTask[] {
  return [
    {
      id: 'task-2401',
      code: 'INS-2401',
      name: 'Nightly leak inspection',
      routeId: 'route-a',
      routeName: 'Zone A · North Loop',
      robotId: 'AMR-07',
      status: 'running',
      progressPct: 34,
      waypointsDone: 2,
      waypointsTotal: 7,
      eventsFound: 2,
      startedAt: ago(420),
      finishedAt: null,
      etaSec: 260,
      operator: 'demo.operator',
      provenance: 'simulation',
    },
    {
      id: 'task-2400',
      code: 'INS-2400',
      name: 'Storage rack sweep',
      routeId: 'route-b',
      routeName: 'Zone C · Storage Sweep',
      robotId: 'AMR-02',
      status: 'completed',
      progressPct: 100,
      waypointsDone: 5,
      waypointsTotal: 5,
      eventsFound: 3,
      startedAt: ago(5400),
      finishedAt: ago(4200),
      etaSec: 0,
      operator: 'demo.operator',
      provenance: 'simulation',
    },
    {
      id: 'task-2399',
      code: 'INS-2399',
      name: 'Utility ring — pump seal check',
      routeId: 'route-c',
      routeName: 'Utility Ring',
      robotId: 'AMR-04',
      status: 'scheduled',
      progressPct: 0,
      waypointsDone: 0,
      waypointsTotal: 5,
      eventsFound: 0,
      startedAt: null,
      finishedAt: null,
      etaSec: 720,
      operator: 'demo.operator',
      provenance: 'simulation',
    },
    {
      id: 'task-2398',
      code: 'INS-2398',
      name: 'Nightly leak inspection',
      routeId: 'route-a',
      routeName: 'Zone A · North Loop',
      robotId: 'AMR-07',
      status: 'completed',
      progressPct: 100,
      waypointsDone: 7,
      waypointsTotal: 7,
      eventsFound: 1,
      startedAt: ago(90000),
      finishedAt: ago(88800),
      etaSec: 0,
      operator: 'demo.operator',
      provenance: 'simulation',
    },
  ]
}

export function fixtureRobot(): RobotState {
  return {
    id: 'AMR-07',
    name: 'Inspect AMR-07',
    status: 'patrolling',
    batteryPct: 68,
    x: 44,
    y: 40,
    headingDeg: 62,
    speedMps: 0.4,
    currentWaypoint: 'Valve V-204',
    poseAgeMs: 42,
    provenance: 'simulation',
  }
}

export function fixtureBackends(): BackendAvailability[] {
  return [
    { backend: 'cpu', label: 'CPU (ONNX Runtime)', available: false, detail: 'Probed by edge service' },
    { backend: 'cuda', label: 'NVIDIA CUDA', available: false, detail: 'Probed by edge service' },
    { backend: 'tensorrt', label: 'NVIDIA TensorRT', available: false, detail: 'Not in 0.1.0 scope' },
    { backend: 'openvino', label: 'Intel OpenVINO', available: false, detail: 'Not in 0.1.0 scope' },
  ]
}
