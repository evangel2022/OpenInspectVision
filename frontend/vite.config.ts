import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import { execSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import pkg from './package.json'

/**
 * OpenInspect Vision — frontend build configuration.
 *
 * In development the Vite server proxies /api and /ws to the local FastAPI
 * edge service so the product runs as a single origin (offline-friendly).
 *
 * Phase 4: the build stamps its identity (version, phase, commit, build time,
 * ONNX Runtime version) into the bundle so the UI can show what is running.
 */

function gitCommit(): string {
  // Never fails the build: a source archive has no .git directory.
  try {
    return execSync('git rev-parse --short HEAD', { stdio: ['ignore', 'pipe', 'ignore'] })
      .toString()
      .trim()
  } catch {
    return process.env.OIV_BUILD_COMMIT ?? 'archive'
  }
}

function onnxRuntimeVersion(): string {
  // Read the version from the installed package metadata instead of spawning
  // Python: no shell quoting issues and it works even when the venv is absent.
  try {
    const venv = path.resolve(__dirname, '..', 'backend', '.venv', 'Lib', 'site-packages')
    const dirs = readdirSync(venv).filter((name) => name.startsWith('onnxruntime-') && name.endsWith('.dist-info'))
    if (dirs.length > 0) {
      const match = /^onnxruntime-(.+)\.dist-info$/.exec(dirs[0])
      if (match) return match[1]
    }
  } catch {
    // fall through to the interpreter probe
  }
  try {
    const python = path.resolve(__dirname, '..', 'backend', '.venv', 'Scripts', 'python.exe')
    return execSync(`"${python}" -c "import onnxruntime;print(onnxruntime.__version__)"`, {
      stdio: ['ignore', 'pipe', 'ignore'],
      cwd: path.resolve(__dirname, '..'),
    })
      .toString()
      .trim()
  } catch {
    return 'unknown'
  }
}

export default defineConfig(({ command }) => ({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  define: {
    'import.meta.env.VITE_APP_VERSION': JSON.stringify(pkg.version),
    'import.meta.env.VITE_BUILD_PHASE': JSON.stringify('Phase 4'),
    'import.meta.env.VITE_BUILD_COMMIT': JSON.stringify(gitCommit()),
    'import.meta.env.VITE_BUILD_TIME': JSON.stringify(new Date().toISOString()),
    'import.meta.env.VITE_ONNX_RUNTIME': JSON.stringify(command === 'build' ? onnxRuntimeVersion() : 'dev'),
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1200,
  },
}))
