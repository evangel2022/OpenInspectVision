import * as React from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import './styles/index.css'
import { AppShell } from '@/components/layout/app-shell'
import { startRuntimeProbe } from '@/lib/bootstrap'
import { OverviewPage } from '@/pages/overview'
import { LiveVisionPage } from '@/pages/live-vision'
import { InspectionPage } from '@/pages/inspection'
import { EventsPage } from '@/pages/events'
import { ModelsDevicesPage } from '@/pages/models'
import { ReportsPage } from '@/pages/reports'
import { NotFoundPage } from '@/pages/not-found'

function Root() {
  React.useEffect(() => {
    startRuntimeProbe()
  }, [])
  return (
    <BrowserRouter>
      <AppShell>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/live" element={<LiveVisionPage />} />
          <Route path="/inspection" element={<InspectionPage />} />
          <Route path="/events" element={<EventsPage />} />
          <Route path="/models" element={<ModelsDevicesPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  )
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
