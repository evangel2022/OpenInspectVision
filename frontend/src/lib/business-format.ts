/**
 * Display helpers for the persisted business records (Phase 3 UI).
 */

import type { BadgeTone } from '@/components/ui/badge'
import type { BusinessProvenance, EventSeverityName, EventStatusName, RunStatusName, TaskStatusName } from './business-types'

type StatusTone = BadgeTone

export const TASK_STATUS_LABEL: Record<TaskStatusName, string> = {
  scheduled: 'Scheduled',
  running: 'Running',
  paused: 'Paused',
  completed: 'Completed',
  interrupted: 'Interrupted',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

export const RUN_STATUS_LABEL: Record<RunStatusName, string> = {
  running: 'Running',
  paused: 'Paused',
  completed: 'Completed',
  stopped: 'Stopped',
  interrupted: 'Interrupted',
  failed: 'Failed',
}

export const EVENT_STATUS_LABEL: Record<EventStatusName, string> = {
  open: 'Open',
  acknowledged: 'Acknowledged',
  resolved: 'Resolved',
  false_positive: 'False positive',
}

export const SEVERITY_LABEL: Record<EventSeverityName, string> = {
  critical: 'Critical',
  major: 'Major',
  minor: 'Minor',
  info: 'Info',
}

export const PROVENANCE_LABEL: Record<BusinessProvenance, string> = {
  model_inference: 'Model inference',
  manual: 'Manual entry',
  simulation: 'Simulation',
}

export function taskStatusTone(status: TaskStatusName): StatusTone {
  switch (status) {
    case 'running':
      return 'ok'
    case 'paused':
      return 'warn'
    case 'completed':
      return 'brand'
    case 'interrupted':
    case 'failed':
      return 'crit'
    case 'cancelled':
      return 'muted'
    default:
      return 'muted'
  }
}

export function runStatusTone(status: RunStatusName): StatusTone {
  switch (status) {
    case 'running':
      return 'ok'
    case 'paused':
      return 'warn'
    case 'completed':
      return 'brand'
    case 'interrupted':
    case 'failed':
      return 'crit'
    default:
      return 'muted'
  }
}

export function eventStatusTone(status: EventStatusName): StatusTone {
  switch (status) {
    case 'open':
      return 'warn'
    case 'acknowledged':
      return 'brand'
    case 'resolved':
      return 'ok'
    default:
      return 'muted'
  }
}

export function severityTone(severity: EventSeverityName): StatusTone {
  switch (severity) {
    case 'critical':
      return 'crit'
    case 'major':
      return 'warn'
    case 'minor':
      return 'brand'
    default:
      return 'muted'
  }
}

/** Provenance badge tone for a business record. */
export function provenanceTone(provenance: BusinessProvenance): StatusTone {
  switch (provenance) {
    case 'model_inference':
      return 'ok'
    case 'manual':
      return 'brand'
    default:
      return 'warn'
  }
}

/** Format an optional measured number; never fabricates a value. */
export function measured(value: number | null | undefined, digits = 1, unit = ''): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const text = value.toFixed(digits)
  return unit ? `${text} ${unit}` : text
}
