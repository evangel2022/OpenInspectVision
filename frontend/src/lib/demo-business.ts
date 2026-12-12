import type {
  Camera,
  Evidence,
  InspectionEvent,
  InspectionRoute,
  InspectionTask,
  RobotState,
  TaskStatus,
} from './types'
import { fixtureCameras } from './fixtures/cameras'
import { fixtureRobot, fixtureRoutes, fixtureTasks } from './fixtures/inspection'

/**
 * Coherent demo dataset for the Phase-1 inspection business flow.
 *
 * This is the ONE place where mutable demo inspection data lives. Every record
 * is provenance='simulation' and the UI surfaces that with the SIMULATION
 * badge. State is in-memory (lost on reload); Phase 3 replaces it with the
 * SQLite-backed FastAPI service behind the same interfaces.
 */

export interface TaskTemplate {
  id: string
  label: string
  routeId: string
  robotId: string
  note: string
}

export const TASK_TEMPLATES: TaskTemplate[] = [
  {
    id: 'leak',
    label: 'Leak / spill inspection',
    routeId: 'route-a',
    robotId: 'AMR-07',
    note: 'Floor-level imagery, 2 frames per waypoint',
  },
  {
    id: 'safety',
    label: 'Safety & egress check',
    routeId: 'route-b',
    robotId: 'AMR-02',
    note: 'Wide-angle sweep of aisles and exits',
  },
  {
    id: 'asset',
    label: 'Asset integrity check',
    routeId: 'route-c',
    robotId: 'AMR-04',
    note: 'Close-up inspection of pumps and panels',
  },
]

export const ROBOT_FLEET = [
  { id: 'AMR-07', label: 'AMR-07 · Inspect', state: 'patrolling' },
  { id: 'AMR-02', label: 'AMR-02 · Inspect', state: 'idle' },
  { id: 'AMR-04', label: 'AMR-04 · Inspect', state: 'charging' },
]

export interface EventDraft {
  title: string
  severity: InspectionEvent['severity']
  category: string
  zone: string
  cameraId: string
  taskId: string | null
  description: string
}

export class DemoBusinessStore {
  routes: InspectionRoute[]
  tasks: InspectionTask[]
  events: InspectionEvent[]
  evidence: Evidence[]
  robot: RobotState
  cameras: Camera[]
  private seq = 1043

  constructor() {
    this.routes = fixtureRoutes()
    this.tasks = fixtureTasks()
    this.robot = fixtureRobot()
    this.cameras = fixtureCameras()
    this.events = buildSeedEvents()
    this.evidence = buildEvidence(this.events)
  }

  createTask(input: { name: string; routeId: string; robotId: string }): InspectionTask {
    const route = this.routes.find((r) => r.id === input.routeId) ?? this.routes[0]
    const task: InspectionTask = {
      id: `task-${101000 + this.seq}`,
      code: `INS-${this.seq++}`,
      name: input.name.trim() || 'Untitled inspection',
      routeId: route.id,
      routeName: route.name,
      robotId: input.robotId,
      status: 'scheduled',
      progressPct: 0,
      waypointsDone: 0,
      waypointsTotal: route.waypoints.length,
      eventsFound: 0,
      startedAt: null,
      finishedAt: null,
      etaSec: route.estimatedMin * 60,
      operator: 'demo.operator',
      provenance: 'simulation',
    }
    this.tasks = [task, ...this.tasks]
    return task
  }

  startTask(id: string): InspectionTask | null {
    const task = this.tasks.find((t) => t.id === id)
    if (!task) return null
    this.tasks = this.tasks.map((t) =>
      t.id === id
        ? { ...t, status: 'running' as TaskStatus, startedAt: t.startedAt ?? new Date().toISOString() }
        : t,
    )
    const route = this.routes.find((r) => r.id === task.routeId)
    this.robot = {
      ...this.robot,
      status: 'patrolling',
      currentWaypoint: route?.waypoints[0]?.name ?? null,
    }
    return this.tasks.find((t) => t.id === id) ?? null
  }

  pauseTask(id: string): void {
    this.tasks = this.tasks.map((t) => (t.id === id ? { ...t, status: 'paused' as TaskStatus } : t))
  }

  resumeTask(id: string): void {
    this.tasks = this.tasks.map((t) => (t.id === id ? { ...t, status: 'running' as TaskStatus } : t))
  }

  /** Advances progress for running tasks — the simulation step, driven by the UI. */
  tick(): boolean {
    const running = this.tasks.filter((t) => t.status === 'running')
    if (running.length === 0) return false
    this.tasks = this.tasks.map((t) => {
      if (t.status !== 'running') return t
      const next = Math.min(100, t.progressPct + 4)
      const done = Math.min(t.waypointsTotal, Math.ceil((next / 100) * t.waypointsTotal))
      const completed = next >= 100
      return {
        ...t,
        progressPct: next,
        waypointsDone: done,
        status: completed ? ('completed' as TaskStatus) : t.status,
        finishedAt: completed ? new Date().toISOString() : null,
        etaSec: completed ? 0 : Math.max(0, Math.round((t.etaSec ?? 0) * 0.96)),
      }
    })
    return true
  }

  setEventStatus(id: string, status: InspectionEvent['status']): InspectionEvent | null {
    let updated: InspectionEvent | null = null
    this.events = this.events.map((e) => {
      if (e.id !== id) return e
      updated = {
        ...e,
        status,
        updatedAt: new Date().toISOString(),
        acknowledgedBy: status === 'open' ? null : (e.acknowledgedBy ?? 'demo.operator'),
        resolvedBy: status === 'resolved' || status === 'false_positive' ? 'demo.operator' : null,
      }
      return updated
    })
    return updated
  }

  addEvent(draft: EventDraft): InspectionEvent {
    const n = this.seq++
    const id = `evt-${n}`
    const evt: InspectionEvent = {
      id,
      code: `EVT-${n}`,
      title: draft.title.trim() || 'Manual finding',
      description: draft.description.trim(),
      severity: draft.severity,
      status: 'open',
      category: draft.category,
      taskId: draft.taskId,
      cameraId: draft.cameraId,
      zone: draft.zone,
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
      acknowledgedBy: null,
      resolvedBy: null,
      confidence: 0,
      evidenceIds: [],
      provenance: 'simulation',
    }
    this.events = [evt, ...this.events]
    return evt
  }

  eventsForTask(taskId: string): InspectionEvent[] {
    return this.events.filter((e) => e.taskId === taskId)
  }

  evidenceFor(eventId: string): Evidence[] {
    return this.evidence.filter((e) => e.eventId === eventId)
  }

  stats() {
    const open = this.events.filter((e) => e.status === 'open').length
    const ack = this.events.filter((e) => e.status === 'acknowledged').length
    const res = this.events.filter((e) => e.status === 'resolved').length
    const crit = this.events.filter((e) => e.severity === 'critical' && e.status !== 'resolved').length
    const completed = this.tasks.filter((t) => t.status === 'completed').length
    const all = this.tasks.length || 1
    return {
      events: { open, acknowledged: ack, resolved: res, critical: crit, last24h: this.events.length },
      inspection: {
        scheduled: this.tasks.filter((t) => t.status === 'scheduled').length,
        running: this.tasks.filter((t) => t.status === 'running' || t.status === 'paused').length,
        completed,
        failed: this.tasks.filter((t) => t.status === 'failed').length,
        completionRatePct: Math.round((completed / all) * 100),
      },
    }
  }
}

function buildSeedEvents(): InspectionEvent[] {
  const scenes = [
    {
      n: 1042,
      title: 'Liquid spill detected',
      description:
        'Simulated puddle footprint near Valve V-204 exceeds the 0.40 m² threshold on two consecutive frames.',
      severity: 'critical',
      status: 'open',
      category: 'spill / leak',
      taskId: 'task-2401',
      cameraId: 'cam-01',
      zone: 'Zone A · Corridor',
      createdAt: -95,
      confidence: 0.91,
    },
    {
      n: 1041,
      title: 'Person without PPE in hazard zone',
      description: 'Simulated pedestrian track entered H-1 without a high-visibility vest.',
      severity: 'major',
      status: 'acknowledged',
      category: 'safety / PPE',
      taskId: 'task-2401',
      cameraId: 'cam-02',
      zone: 'Zone B · Utility',
      createdAt: -610,
      confidence: 0.87,
    },
    {
      n: 1040,
      title: 'Blocked fire exit',
      description: 'Simulated pallet stack overlaps the F-3 egress corridor by 0.9 m.',
      severity: 'major',
      status: 'resolved',
      category: 'safety / egress',
      taskId: 'task-2400',
      cameraId: 'cam-03',
      zone: 'Zone C · Storage',
      createdAt: -4600,
      confidence: 0.83,
    },
    {
      n: 1039,
      title: 'Loose cable on walkway',
      description: 'Simulated cable segment crossing the marked pedestrian path. Reviewed and dismissed.',
      severity: 'minor',
      status: 'false_positive',
      category: 'housekeeping',
      taskId: 'task-2400',
      cameraId: 'cam-01',
      zone: 'Zone A · Corridor',
      createdAt: -5200,
      confidence: 0.52,
    },
    {
      n: 1038,
      title: 'Corrosion on pump housing',
      description: 'Simulated surface discoloration on pump P-2 housing exceeds the reference swatch.',
      severity: 'minor',
      status: 'open',
      category: 'asset integrity',
      taskId: 'task-2398',
      cameraId: 'cam-02',
      zone: 'Zone B · Utility',
      createdAt: -88000,
      confidence: 0.64,
    },
    {
      n: 1037,
      title: 'Forklift speeding in aisle',
      description: 'Simulated vehicle pass timed above the aisle speed-limit threshold.',
      severity: 'info',
      status: 'resolved',
      category: 'traffic',
      taskId: 'task-2400',
      cameraId: 'cam-03',
      zone: 'Zone C · Storage',
      createdAt: -120000,
      confidence: 0.78,
    },
  ] as const

  const now = Date.now()
  return scenes.map((s) => ({
    id: `evt-${s.n}`,
    code: `EVT-${s.n}`,
    title: s.title,
    description: s.description,
    severity: s.severity,
    status: s.status,
    category: s.category,
    taskId: s.taskId,
    cameraId: s.cameraId,
    zone: s.zone,
    createdAt: new Date(now + s.createdAt * 1000).toISOString(),
    updatedAt: new Date(now + (s.createdAt + 60) * 1000).toISOString(),
    acknowledgedBy: s.status === 'open' ? null : 'demo.operator',
    resolvedBy: s.status === 'resolved' || s.status === 'false_positive' ? 'demo.operator' : null,
    confidence: s.confidence,
    evidenceIds: [`evd-${s.n}-1`],
    provenance: 'simulation',
  }))
}

function buildEvidence(events: InspectionEvent[]): Evidence[] {
  return events.map((e, i) => ({
    id: `evd-${e.code.split('-')[1]}-1`,
    eventId: e.id,
    kind: 'image',
    caption: `${e.title} — simulated evidence frame`,
    createdAt: e.createdAt,
    width: 1280,
    height: 720,
    bytes: 0,
    url: '',
    detections: [],
    seed: 1000 + i * 7,
  }))
}

/** Process-wide demo dataset instance. */
export const demoBusiness = new DemoBusinessStore()
