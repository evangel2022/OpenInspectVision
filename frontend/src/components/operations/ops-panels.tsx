import * as React from 'react'
import { Database, Download, HardDriveDownload, Loader2, RefreshCw, ShieldCheck, TriangleAlert, Upload } from 'lucide-react'
import { Panel, PanelHeader, PanelBody } from '@/components/ui/panel'
import { Badge, StatusDot } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Callout } from '@/components/ui/callout'
import { useToasts } from '@/lib/runtime-store'
import { businessApi, VisionApiRequestError } from '@/lib/api'
import { businessErrorMessage } from '@/lib/business-hooks'
import type { BackupEntryWire, ModelRegistryWire } from '@/lib/business-types'
import { fmtBytes, fmtDateTime } from '@/lib/utils'

function errorText(error: unknown): string {
  return error instanceof VisionApiRequestError
    ? `${error.info.code}: ${error.info.message}`
    : businessErrorMessage(error)
}

/** Model integrity panel: verification state persisted in SQLite (Phase 4 P0-3). */
export function ModelIntegrityPanel() {
  const { push } = useToasts()
  const [registry, setRegistry] = React.useState<ModelRegistryWire | null>(null)
  const [verifying, setVerifying] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      setRegistry(await businessApi.modelRegistry())
      setError(null)
    } catch (err) {
      setError(errorText(err))
    }
  }, [])

  React.useEffect(() => {
    void load()
  }, [load])

  const verify = async () => {
    setVerifying(true)
    try {
      setRegistry(await businessApi.verifyModels())
      push({ title: 'Models re-verified', description: 'SHA-256 and license checks completed', tone: 'ok' })
    } catch (err) {
      push({ title: 'Verification failed', description: errorText(err), tone: 'crit' })
    } finally {
      setVerifying(false)
    }
  }

  return (
    <Panel>
      <PanelHeader
        title="Model integrity"
        subtitle="Persisted registry · SHA-256 + license verification"
        icon={<ShieldCheck />}
        actions={
          <Button size="sm" variant="outline" onClick={() => void verify()} loading={verifying}>
            <RefreshCw /> Re-verify
          </Button>
        }
      />
      <PanelBody className="flex flex-col gap-2">
        {error ? (
          <Callout tone="warn" title="Registry unavailable">
            {error}
          </Callout>
        ) : null}
        {registry ? (
          <>
            {registry.models.map((model) => {
              const tone = model.usable ? 'ok' : model.status === 'missing' ? 'warn' : 'crit'
              return (
                <div key={model.id} className="flex flex-col gap-1 rounded border border-line-soft bg-graphite-925 p-2">
                  <div className="flex items-center gap-2">
                    <StatusDot tone={tone} />
                    <span className="text-[12.5px] text-ink-200">{model.name}</span>
                    <Badge tone={tone}>{model.status}</Badge>
                    <span className="ml-auto font-mono text-[10px] text-ink-600">{model.license}</span>
                  </div>
                  <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[10px] text-ink-500">
                    <span>integrity {model.integrityOk ? 'verified' : 'unverified'}</span>
                    <span>license {model.licenseOk ? 'approved' : 'not approved'}</span>
                    {model.sizeBytes ? <span>{fmtBytes(model.sizeBytes)}</span> : null}
                    <span className="truncate" title={model.sha256}>
                      sha {model.sha256 ? `${model.sha256.slice(0, 12)}…` : '—'}
                    </span>
                    {model.lastVerifiedAt ? <span>verified {fmtDateTime(model.lastVerifiedAt)}</span> : null}
                  </div>
                  {model.lastError ? <p className="text-[10.5px] text-warn-400">{model.lastError}</p> : null}
                </div>
              )
            })}
            {registry.problems.length > 0 ? (
              <p className="flex gap-1.5 text-[11px] text-warn-300">
                <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  Unavailable models are never offered for inference. Place reviewed weights in{' '}
                  <code className="font-mono">backend/models/</code> and re-verify.
                </span>
              </p>
            ) : null}
          </>
        ) : (
          <p className="py-4 text-center text-[12px] text-ink-600">Loading registry…</p>
        )}
      </PanelBody>
    </Panel>
  )
}

/** Database backup / restore panel (Phase 4 §三.8). */
export function BackupPanel() {
  const { push } = useToasts()
  const [state, setState] = React.useState<{
    loading: boolean
    error: string | null
    backups: BackupEntryWire[]
    directory: string | null
  }>({ loading: true, error: null, backups: [], directory: null })
  const [busy, setBusy] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      const payload = await businessApi.backups()
      setState({ loading: false, error: null, backups: payload.backups, directory: payload.directory })
    } catch (err) {
      setState((s) => ({ ...s, loading: false, error: errorText(err) }))
    }
  }, [])

  React.useEffect(() => {
    void load()
  }, [load])

  const create = async () => {
    setBusy('create')
    try {
      const info = await businessApi.createBackup()
      push({ title: 'Backup created', description: `${info.fileName} (${info.integrity})`, tone: 'ok' })
      await load()
    } catch (err) {
      push({ title: 'Backup failed', description: errorText(err), tone: 'crit' })
    } finally {
      setBusy(null)
    }
  }

  const restore = async (entry: BackupEntryWire) => {
    if (entry.integrity !== 'ok') {
      push({ title: 'Backup is not usable', description: `integrity: ${entry.integrity}`, tone: 'crit' })
      return
    }
    const confirmed = window.confirm(
      `Restore ${entry.fileName}?\n\nThe current database will be kept as a safety copy, and the service must be restarted afterwards.`,
    )
    if (!confirmed) return
    setBusy(entry.fileName)
    try {
      const result = await businessApi.restoreBackup(entry.fileName, true)
      push({
        title: 'Restore staged',
        description: result.message,
        tone: 'warn',
      })
    } catch (err) {
      push({ title: 'Restore failed', description: errorText(err), tone: 'crit' })
    } finally {
      setBusy(null)
    }
  }

  return (
    <Panel>
      <PanelHeader
        title="Database backup"
        subtitle="Verified snapshots of the local SQLite store"
        icon={<HardDriveDownload />}
        actions={
          <Button size="sm" variant="outline" onClick={() => void create()} loading={busy === 'create'}>
            <Database /> Back up now
          </Button>
        }
      />
      <PanelBody className="flex flex-col gap-2">
        {state.error ? (
          <Callout tone="warn" title="Backup service unavailable">
            {state.error}
          </Callout>
        ) : null}
        {state.directory ? (
          <p className="font-mono text-[10.5px] text-ink-600">{state.directory}</p>
        ) : null}
        {state.loading ? (
          <div className="flex items-center justify-center gap-2 py-4 text-[12px] text-ink-600">
            <Loader2 className="size-3.5 animate-spin" /> Reading backups…
          </div>
        ) : state.backups.length === 0 ? (
          <p className="py-4 text-center text-[11.5px] text-ink-600">
            No backups yet. A backup is a consistent snapshot that never overwrites an existing file.
          </p>
        ) : (
          <div className="flex max-h-56 flex-col divide-y divide-line-soft overflow-y-auto">
            {state.backups.map((entry) => (
              <div key={entry.fileName} className="flex items-center gap-2 py-1.5">
                <Badge tone={entry.integrity === 'ok' ? 'ok' : 'crit'}>{entry.integrity}</Badge>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-mono text-[11px] text-ink-300">{entry.fileName}</span>
                  <span className="block truncate font-mono text-[10px] text-ink-600">
                    {fmtBytes(entry.sizeBytes)} · schema v{entry.schemaVersion}
                    {entry.createdAt ? ` · ${fmtDateTime(entry.createdAt)}` : ''}
                  </span>
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={entry.integrity !== 'ok'}
                  loading={busy === entry.fileName}
                  onClick={() => void restore(entry)}
                >
                  <Upload /> Restore
                </Button>
              </div>
            ))}
          </div>
        )}
        <p className="text-[10.5px] text-ink-600">
          Restoring keeps the current database as a safety copy and requires a service restart. See
          <code className="mx-1 font-mono">docs/PERSISTENCE.md</code>for the full procedure.
        </p>
      </PanelBody>
    </Panel>
  )
}

export { Download, RefreshCw }
