import { useSyncExternalStore } from 'react'
import type { RuntimeSnapshot } from './types'
import type { ToastItem } from '@/components/ui/toast'

/**
 * Application store: React Context + useSyncExternalStore.
 * No state-management dependency is needed for a single-shared-state console.
 */

export interface AppState {
  runtime: RuntimeSnapshot
  sidebarOpen: boolean
  toasts: ToastItem[]
  /** Incremented when a real action mutates data, so listeners refetch. */
  revision: number
}

const initialRuntime: RuntimeSnapshot = {
  online: false,
  transport: 'demo-fixture',
  hostname: 'local-edge',
  version: '0.1.0',
  probeLatencyMs: null,
  lastProbeAt: null,
  reason: 'Awaiting first probe',
}

export const initialState: AppState = {
  runtime: initialRuntime,
  sidebarOpen: true,
  toasts: [],
  revision: 0,
}

type Listener = () => void

export class AppStore {
  private state: AppState = initialState
  private listeners = new Set<Listener>()
  private toastSeq = 1
  private toastTimers = new Map<number, ReturnType<typeof setTimeout>>()

  getState = (): AppState => this.state

  subscribe = (l: Listener): (() => void) => {
    this.listeners.add(l)
    return () => {
      this.listeners.delete(l)
    }
  }

  private set(patch: Partial<AppState>) {
    this.state = { ...this.state, ...patch }
    for (const l of this.listeners) l()
  }

  setRuntime(runtime: Partial<RuntimeSnapshot>) {
    this.set({ runtime: { ...this.state.runtime, ...runtime } })
  }

  toggleSidebar() {
    this.set({ sidebarOpen: !this.state.sidebarOpen })
  }

  setSidebar(open: boolean) {
    this.set({ sidebarOpen: open })
  }

  toast(input: Omit<ToastItem, 'id'>) {
    const id = this.toastSeq++
    this.set({ toasts: [...this.state.toasts.slice(-3), { ...input, id }] })
    const timer = setTimeout(() => this.dismissToast(id), 4200)
    this.toastTimers.set(id, timer)
  }

  dismissToast(id: number) {
    const t = this.toastTimers.get(id)
    if (t) clearTimeout(t)
    this.toastTimers.delete(id)
    this.set({ toasts: this.state.toasts.filter((x) => x.id !== id) })
  }

  bump() {
    this.set({ revision: this.state.revision + 1 })
  }
}

export const store = new AppStore()

/** Subscribe to a slice of the app store. */
export function useAppSelector<T>(selector: (s: AppState) => T): T {
  return useSyncExternalStore(
    store.subscribe,
    () => selector(store.getState()),
    () => selector(initialState),
  )
}

export function useRuntime() {
  return useAppSelector((s) => s.runtime)
}

export function useSystemRuntime() {
  return { runtime: useRuntime(), transport: useAppSelector((s) => s.runtime.transport) }
}

export function useSidebar() {
  return {
    open: useAppSelector((s) => s.sidebarOpen),
    toggle: () => store.toggleSidebar(),
  }
}

export function useToasts() {
  return {
    toasts: useAppSelector((s) => s.toasts),
    push: (t: Omit<ToastItem, 'id'>) => store.toast(t),
    dismiss: (id: number) => store.dismissToast(id),
  }
}
