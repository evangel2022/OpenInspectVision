import { api } from './api'
import { store } from './runtime-store'

/**
 * Boots the transport probe: determines whether the local FastAPI edge service
 * is reachable (local-api transport) or whether the UI must run on demo
 * fixtures (demo-fixture transport). Re-probes periodically so the status bar
 * reflects a backend that comes up (or goes down) while the UI is open.
 */
let started = false

export function startRuntimeProbe(intervalMs = 8000) {
  if (started || typeof window === 'undefined') return
  started = true

  const probe = async () => {
    const snap = await api.probeRuntime()
    store.setRuntime(snap)
  }

  void probe()
  window.setInterval(() => void probe(), intervalMs)

  // Re-probe immediately when the tab becomes visible again.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void probe()
  })
}
