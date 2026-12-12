import { useCallback, useEffect, useRef, useState } from 'react'
import type { ApiEnvelope } from './types'
import { useAppSelector } from './runtime-store'

/**
 * Data hook: loads an ApiEnvelope and re-loads when the store revision bumps
 * (after a real action) or when the transport flips between
 * local-api and demo-fixture.
 */
export function useApiData<T>(
  loader: () => Promise<ApiEnvelope<T>>,
  deps: unknown[] = [],
): {
  data: T | null
  transport: ApiEnvelope<T>['transport'] | null
  loading: boolean
  error: string | null
  reload: () => void
} {
  const revision = useAppSelector((s) => s.revision)
  const runtimeTransport = useAppSelector((s) => s.runtime.transport)
  const [env, setEnv] = useState<ApiEnvelope<T> | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  const depsKey = JSON.stringify(deps)

  useEffect(() => {
    let alive = true
    setLoading(true)
    loaderRef
      .current()
      .then((e) => {
        if (!alive) return
        setEnv(e)
        setError(null)
      })
      .catch((err: unknown) => {
        if (!alive) return
        setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [revision, runtimeTransport, tick, depsKey])

  const reload = useCallback(() => setTick((t) => t + 1), [])

  return { data: env?.data ?? null, transport: env?.transport ?? null, loading, error, reload }
}
