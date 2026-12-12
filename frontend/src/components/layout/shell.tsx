import type { ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import {
  Activity,
  Boxes,
  CircleUserRound,
  ClipboardCheck,
  Cpu,
  Gauge,
  LayoutDashboard,
  Menu,
  Radio,
  ScrollText,
  TriangleAlert,
  X,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { StatusDot } from '@/components/ui/badge'
import { useSystemRuntime } from '@/lib/runtime-store'

export interface NavItem {
  to: string
  label: string
  short: string
  icon: ReactNode
  hint: string
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Overview', short: 'OVW', icon: <LayoutDashboard />, hint: 'System status & KPIs' },
  { to: '/live', label: 'Live Vision', short: 'LIV', icon: <Activity />, hint: 'Camera, inference & overlay' },
  { to: '/inspection', label: 'Inspection', short: 'INS', icon: <ClipboardCheck />, hint: 'Routes, tasks & robot' },
  { to: '/events', label: 'Events', short: 'EVT', icon: <TriangleAlert />, hint: 'Anomalies & evidence' },
  { to: '/models', label: 'Models & Devices', short: 'MDL', icon: <Boxes />, hint: 'Models, backends, devices' },
  { to: '/reports', label: 'Reports', short: 'RPT', icon: <ScrollText />, hint: 'History & exports' },
]

function TransportRail() {
  const { runtime, transport } = useSystemRuntime()
  return (
    <div className="hidden items-center gap-1.5 border-l border-line pl-3 lg:flex">
      <Radio className="size-3.5 text-teal-400" aria-hidden />
      <span className="text-[10.5px] font-medium tracking-[0.1em] text-ink-500 uppercase">
        {transport === 'local-api' ? 'Local API' : 'Demo transport'}
      </span>
      <span className="text-[10.5px] text-ink-700">·</span>
      <span className="flex items-center gap-1 text-[10.5px] tracking-[0.06em] text-ink-400 uppercase">
        <StatusDot tone={runtime.online ? 'ok' : 'warn'} pulse={runtime.online} />
        {runtime.online ? 'Edge online' : 'Edge unreachable'}
      </span>
    </div>
  )
}

export function AppHeader({ onToggleSidebar, sidebarOpen }: { onToggleSidebar: () => void; sidebarOpen: boolean }) {
  const location = useLocation()
  const current = NAV_ITEMS.find((n) => n.to === location.pathname) ?? NAV_ITEMS[0]
  return (
    <header className="sticky top-0 z-30 flex h-12 shrink-0 items-center gap-3 border-b border-line bg-graphite-925/95 px-3">
      <button
        type="button"
        aria-label={sidebarOpen ? 'Hide navigation' : 'Show navigation'}
        aria-expanded={sidebarOpen}
        onClick={onToggleSidebar}
        className="rounded p-1.5 text-ink-400 hover:bg-graphite-800 hover:text-ink-100"
      >
        {sidebarOpen ? <X className="size-4" /> : <Menu className="size-4" />}
      </button>
      <nav className="flex min-w-0 items-center gap-1.5 text-[12px]" aria-label="Breadcrumb">
        <span className="hidden text-ink-600 sm:inline">OpenInspect</span>
        <span className="hidden text-ink-700 sm:inline">/</span>
        <span className="truncate font-medium text-ink-200">{current.label}</span>
        <span className="ml-2 hidden rounded border border-line px-1.5 py-0.5 font-mono text-[10px] text-ink-500 md:inline">
          {current.short} · 0.1.0
        </span>
      </nav>
      <div className="ml-auto flex items-center gap-2">
        <TransportRail />
        <div className="hidden h-5 w-px bg-line md:block" />
        <div className="flex items-center gap-1.5 rounded-md border border-line bg-graphite-900 px-2 py-1 text-[11px] text-ink-400">
          <CircleUserRound className="size-3.5 text-ink-500" aria-hidden />
          <span className="hidden sm:inline">Operator</span>
          <span className="text-ink-600">· local</span>
        </div>
      </div>
    </header>
  )
}

function SidebarLink({ item }: { item: NavItem }) {
  return (
    <NavLink
      to={item.to}
      end={item.to === '/'}
      className={({ isActive }) =>
        cn(
          'group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[12.5px] transition-colors',
          isActive ? 'bg-graphite-800 text-ink-100' : 'text-ink-500 hover:bg-graphite-850 hover:text-ink-200',
        )
      }
    >
      {({ isActive }) => (
        <>
          <span
            aria-hidden
            className={cn('absolute top-1.5 bottom-1.5 left-0 w-[2px] rounded-full', isActive ? 'bg-teal-400' : 'bg-transparent')}
          />
          <span className={cn('pl-1 [&_svg]:size-4', isActive ? 'text-teal-400' : 'text-ink-500 group-hover:text-ink-300')}>
            {item.icon}
          </span>
          <span className="flex-1 truncate">{item.label}</span>
          <span className="font-mono text-[9.5px] tracking-[0.08em] text-ink-700">{item.short}</span>
        </>
      )}
    </NavLink>
  )
}

export function Sidebar({ open }: { open: boolean }) {
  const { runtime } = useSystemRuntime()
  return (
    <aside
      className={cn(
        'flex shrink-0 flex-col overflow-hidden border-r border-line bg-graphite-925 transition-[width] duration-200 ease-out',
        open ? 'w-56' : 'w-0 border-r-0',
      )}
      aria-hidden={!open}
      inert={!open}
    >
      <div className={cn('flex w-56 flex-col transition-opacity duration-150', !open && 'pointer-events-none opacity-0')}>
      <div className="flex h-12 w-56 shrink-0 items-center gap-2.5 border-b border-line px-3.5">
        <div className="grid size-7 shrink-0 place-items-center rounded-md bg-graphite-950 ring-1 ring-line-strong">
          <Gauge className="size-4 text-teal-400" aria-hidden />
        </div>
        <div className="min-w-0">
          <p className="truncate text-[12.5px] font-semibold tracking-wide text-ink-100">OpenInspect</p>
          <p className="truncate text-[10px] tracking-[0.12em] text-ink-600 uppercase">Vision · 0.1.0</p>
        </div>
      </div>

      <nav className="flex w-56 flex-col gap-0.5 p-2" aria-label="Primary">
        <p className="px-2 pt-1 pb-1.5 text-[9.5px] font-semibold tracking-[0.16em] text-ink-600 uppercase">Workstation</p>
        {NAV_ITEMS.map((n) => (
          <SidebarLink key={n.to} item={n} />
        ))}
      </nav>

      <div className="mx-2 mt-2 w-[calc(14rem-1rem)] rounded-md border border-line-soft bg-graphite-900/70 p-2.5">
        <p className="text-[9.5px] font-semibold tracking-[0.14em] text-ink-600 uppercase">Edge node</p>
        <p className="mt-1 truncate font-mono text-[11.5px] text-ink-300">{runtime.hostname || 'local-edge'}</p>
        <div className="mt-1.5 flex items-center gap-1.5 text-[10.5px] text-ink-500">
          <StatusDot tone={runtime.online ? 'ok' : 'warn'} pulse />
          {runtime.online ? 'operational' : 'demo fallback'}
        </div>
        <div className="mt-1.5 flex items-center gap-1.5 text-[10.5px] text-ink-500">
          <Cpu className="size-3" aria-hidden /> CPU path only · GPU probe pending
        </div>
      </div>

      <div className="mt-auto w-56 border-t border-line p-2">
        <Link
          to="/models"
          className="flex items-center justify-between rounded px-2 py-1.5 text-[11px] text-ink-500 hover:bg-graphite-850 hover:text-ink-200"
        >
          Runtime details
          <span className="font-mono text-[10px] text-ink-600">{runtime.version}</span>
        </Link>
      </div>
      </div>
    </aside>
  )
}
