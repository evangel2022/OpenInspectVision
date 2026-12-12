import * as React from 'react'
import { store, useSidebar } from '@/lib/runtime-store'
import { AppHeader, Sidebar } from '@/components/layout/shell'
import { StatusBar } from '@/components/layout/status-bar'

/**
 * Application chrome: header (navigation toggle + breadcrumb + transport),
 * collapsible sidebar, scrollable work area and the persistent status bar.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { open, toggle } = useSidebar()

  React.useEffect(() => {
    const mq = window.matchMedia('(max-width: 1023px)')
    const apply = () => store.setSidebar(!mq.matches)
    apply()
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [])

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-graphite-950">
      <AppHeader onToggleSidebar={toggle} sidebarOpen={open} />
      <div className="flex min-h-0 flex-1">
        <Sidebar open={open} />
        <main data-scroll-root className="min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[1680px] p-3 md:p-4">{children}</div>
        </main>
      </div>
      <StatusBar />
    </div>
  )
}

