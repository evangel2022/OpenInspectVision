/**
 * Data hooks for the persisted business API (Phase 3).
 *
 * Pattern: every hook returns `{ data, loading, error, refresh }`. There is no
 * fixture fallback — a business page renders an explicit loading / empty /
 * error state instead of inventing records.
 */

import * as React from 'react'
import { businessApi } from './api'
import type {
  BusinessOverviewWire,
  EventFilters,
  EventWire,
  Paged,
  RunWire,
  SummaryWire,
  TaskFilters,
  TaskWire,
} from './business-types'

export interface AsyncState<T> {
  data: T | null
  loading: boolean
  error: string | null
  refresh: () => void
  /** Epoch ms of the last successful load (drives the "updated" caption). */
  updatedAt: number | null
}

function messageOf(error: unknown): string {
  if (error && typeof error === 'object' && 'info' in error) {
    const info = (error as { info?: { code?: string; message?: string } }).info
    if (info?.message) return info.code ? `${info.code}: ${info.message}` : info.message
  }
  return error instanceof Error ? error.message : String(error)
}

/** Generic polling loader with a stable refresh function. */
export function useApiResource<T>(
  loader: () => Promise<T>,
  deps: React.DependencyList,
  options: { intervalMs?: number; enabled?: boolean } = {},
): AsyncState<T> {
  const { intervalMs, enabled = true } = options
  const [data, setData] = React.useState<T | null>(null)
  const [loading, setLoading] = React.useState(enabled)
  const [error, setError] = React.useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = React.useState<number | null>(null)
  const [nonce, setNonce] = React.useState(0)
  const loaderRef = React.useRef(loader)
  loaderRef.current = loader
  const alive = React.useRef(true)

  React.useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const load = React.useCallback(async () => {
    if (!enabled) return
    try {
      const result = await loaderRef.current()
      if (!alive.current) return
      setData(result)
      setError(null)
      setUpdatedAt(Date.now())
    } catch (err) {
      if (!alive.current) return
      setError(messageOf(err))
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [enabled])

  React.useEffect(() => {
    if (!enabled) {
      setLoading(false)
      return
    }
    setLoading(true)
    void load()
    if (!intervalMs) return
    const id = window.setInterval(() => void load(), intervalMs)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, intervalMs, nonce, ...deps])

  const refresh = React.useCallback(() => setNonce((n) => n + 1), [])
  return { data, loading, error, refresh, updatedAt }
}

export function useTasks(filters: TaskFilters = {}, intervalMs?: number) {
  const params = JSON.stringify(filters)
  return useApiResource<Paged<TaskWire>>(() => businessApi.tasks(JSON.parse(params)), [params], { intervalMs })
}

export function useEvents(filters: EventFilters = {}, intervalMs?: number) {
  const params = JSON.stringify(filters)
  return useApiResource<Paged<EventWire>>(() => businessApi.events(JSON.parse(params)), [params], { intervalMs })
}

export function useRuns(filters: { taskId?: string; limit?: number } = {}, intervalMs?: number) {
  const params = JSON.stringify(filters)
  return useApiResource<Paged<RunWire>>(() => businessApi.runs(JSON.parse(params)), [params], { intervalMs })
}

export function useSummary(days = 7, intervalMs?: number) {
  return useApiResource<SummaryWire>(() => businessApi.summary(days), [days], { intervalMs })
}

export function useBusinessOverview(intervalMs?: number) {
  return useApiResource<BusinessOverviewWire>(() => businessApi.overview(), [], { intervalMs })
}

export { messageOf as businessErrorMessage }
