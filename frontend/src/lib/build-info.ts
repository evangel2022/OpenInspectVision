/**
 * Build / version identity shown in the UI (Phase 4, OIV-004 §七).
 *
 * `VITE_BUILD_*` values are injected by Vite at build time (`vite.config.ts`);
 * they fall back to sensible defaults when the variables are absent (e.g. the
 * Vite dev server started without them).
 */

const env = import.meta.env as Record<string, string | undefined>

export const BUILD = {
  version: env.VITE_APP_VERSION ?? '0.1.0',
  phase: env.VITE_BUILD_PHASE ?? 'Phase 4',
  commit: env.VITE_BUILD_COMMIT ?? 'dev',
  builtAt: env.VITE_BUILD_TIME ?? 'dev',
  mode: env.MODE ?? 'development',
  onnxRuntime: env.VITE_ONNX_RUNTIME ?? 'unknown',
} as const

/** Short one-line identity, e.g. `v0.1.0 · Phase 4 · 2026-12-12`. */
export function buildLabel(): string {
  const date = BUILD.builtAt.length >= 10 ? BUILD.builtAt.slice(0, 10) : BUILD.builtAt
  return `v${BUILD.version} · ${BUILD.phase} · ${date}`
}
