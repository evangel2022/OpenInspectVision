import { useCallback, useEffect, useRef, useState } from 'react'
import { visionApi, visionSocketUrl } from './api'
import type { VisionFrame, VisionMessage, VisionSessionWire, VisionSourceWire } from './vision-types'

const MAX_TIMELINE = 60

export type SocketStatus = 'connecting' | 'open' | 'closed' | 'error'

export interface VisionLiveState {
  connection: SocketStatus
  reconnects: number
  lastMessageAt: number | null
  frame: VisionFrame | null
  frames: VisionFrame[] // rolling timeline (newest last)
  session: VisionSessionWire | null
  serverError: { code: string; message: string } | null
  hub: { clients: number; framesSent: number } | null
}

/**
 * Subscribes to /ws/vision with automatic reconnection.
 * Frames are never buffered client-side: only the latest frame and a short
 * rolling timeline are kept, so a slow renderer cannot grow memory.
 */
export function useVisionSocket(enabled = true) {
  const [state, setState] = useState<VisionLiveState>({
    connection: 'connecting',
    reconnects: 0,
    lastMessageAt: null,
    frame: null,
    frames: [],
    session: null,
    serverError: null,
    hub: null,
  })
  const socketRef = useRef<WebSocket | null>(null)
  const retryRef = useRef<number>(0)
  const closedByUs = useRef(false)

  const connect = useCallback(() => {
    if (closedByUs.current) return
    setState((s) => ({ ...s, connection: s.reconnects > 0 ? 'connecting' : 'connecting' }))
    let socket: WebSocket
    try {
      socket = new WebSocket(visionSocketUrl())
    } catch {
      setState((s) => ({ ...s, connection: 'error' }))
      return
    }
    socketRef.current = socket

    socket.onopen = () => {
      retryRef.current = 0
      setState((s) => ({ ...s, connection: 'open' }))
    }

    socket.onmessage = (event) => {
      let message: VisionMessage
      try {
        message = JSON.parse(event.data) as VisionMessage
      } catch {
        return
      }
      setState((prev) => {
        const now = Date.now()
        switch (message.type) {
          case 'frame':
            return {
              ...prev,
              frame: message,
              frames: [...prev.frames, message].slice(-MAX_TIMELINE),
              lastMessageAt: now,
              serverError: message.error ? { code: 'frame_error', message: message.error } : prev.serverError,
            }
          case 'hello':
            return { ...prev, session: message.session, hub: message.hub, lastMessageAt: now }
          case 'snapshot':
          case 'state':
            return { ...prev, session: message.session, lastMessageAt: now, hub: 'hub' in message ? message.hub : prev.hub }
          case 'error':
            return { ...prev, serverError: { code: message.code, message: message.message }, lastMessageAt: now }
          default:
            return prev
        }
      })
    }

    socket.onclose = () => {
      socketRef.current = null
      if (closedByUs.current) {
        setState((s) => ({ ...s, connection: 'closed' }))
        return
      }
      setState((s) => ({ ...s, connection: 'closed', reconnects: s.reconnects + 1 }))
      // Exponential backoff capped at 5 s so the UI recovers when the service returns.
      const delay = Math.min(5000, 500 * 2 ** Math.min(retryRef.current, 4))
      retryRef.current += 1
      window.setTimeout(connect, delay)
    }

    socket.onerror = () => {
      setState((s) => ({ ...s, connection: 'error' }))
    }
  }, [])

  useEffect(() => {
    if (!enabled) return
    closedByUs.current = false
    connect()
    return () => {
      closedByUs.current = true
      socketRef.current?.close()
      socketRef.current = null
    }
  }, [enabled, connect])

  const clearError = useCallback(() => setState((s) => ({ ...s, serverError: null })), [])

  return { ...state, clearError }
}

/** Polls the REST session state (used as a safety net beside the socket). */
export function useSessionPoll(active: boolean, intervalMs = 1000) {
  const [session, setSession] = useState<VisionSessionWire | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const env = await visionApi.session()
      setSession(env.data)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void refresh()
    if (!active) return
    const id = window.setInterval(() => void refresh(), intervalMs)
    return () => window.clearInterval(id)
  }, [active, intervalMs, refresh])

  return { session, error, refresh }
}

export function useSources(refreshKey: number, autoRefresh = false) {
  const [sources, setSources] = useState<VisionSourceWire[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const env = await visionApi.sources()
      setSources(env.data)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh, refreshKey])

  // Keep the source list in sync with engine-driven changes (e.g. a job finishing).
  useEffect(() => {
    if (!autoRefresh) return
    const id = window.setInterval(() => void refresh(), 3000)
    return () => window.clearInterval(id)
  }, [autoRefresh, refresh])

  return { sources, error, loading, refresh }
}
