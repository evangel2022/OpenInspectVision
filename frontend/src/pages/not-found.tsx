import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-center">
      <p className="font-mono text-[11px] tracking-[0.2em] text-ink-600 uppercase">route not found</p>
      <h1 className="text-[22px] font-semibold text-ink-200">This workstation view does not exist</h1>
      <p className="max-w-sm text-[12.5px] text-ink-500">The requested page is not part of the OpenInspect Vision 0.1.0 console.</p>
      <Link to="/">
        <Button>Back to Overview</Button>
      </Link>
    </div>
  )
}
