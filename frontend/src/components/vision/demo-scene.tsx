import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/**
 * Deterministic synthetic scene renderer.
 *
 * Used only to draw clearly-labelled *demo* camera imagery (Phase 1 UI, and the
 * virtual-camera backdrop of the Phase 3 simulation). It is a stylised
 * industrial facility illustration — no detection boxes are drawn here, and
 * every surface rendering it must carry a SIMULATION / DEMO provenance badge.
 */
export function DemoScene({
  seed = 1,
  zone = 'Corridor A-12',
  tag = 'VIRTUAL CAMERA',
  className,
  scanline = true,
  overlay,
  crop = 'wide',
}: {
  seed?: number
  zone?: string
  tag?: string
  className?: string
  scanline?: boolean
  overlay?: ReactNode
  crop?: 'wide' | 'portrait'
}) {
  const rand = mulberry32(seed)
  const sid = `s${seed}`
  const lights = Array.from({ length: 4 }, (_, i) => ({ x: 90 + i * 150 + rand() * 20, on: rand() > 0.12 }))
  const racks = Array.from({ length: 4 }, (_, i) => ({
    x: 20 + i * 26,
    y: 120 - i * 6,
    h: 150 - i * 18,
    d: i,
  }))
  const rightRacks = Array.from({ length: 3 }, (_, i) => ({ x: 470 + i * 34, y: 132 - i * 6, h: 140 - i * 18 }))
  const hazardX = 120 + rand() * 80

  return (
    <div
      className={cn(
        'relative isolate overflow-hidden bg-graphite-950',
        crop === 'wide' ? 'aspect-video' : 'aspect-[3/4]',
        className,
      )}
      role="img"
      aria-label={`Synthetic demo view — ${zone} (not a live camera)`}
    >
      <svg viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full">
        <defs>
          <linearGradient id={`ceiling-${sid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#1a232e" />
            <stop offset="1" stopColor="#111820" />
          </linearGradient>
          <linearGradient id={`floor-${sid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0d1319" />
            <stop offset="1" stopColor="#161d25" />
          </linearGradient>
          <linearGradient id={`pool-${sid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7fe9f5" stopOpacity="0.22" />
            <stop offset="1" stopColor="#7fe9f5" stopOpacity="0" />
          </linearGradient>
          <radialGradient id={`lamp-${sid}`} cx="0.5" cy="0.5" r="0.5">
            <stop offset="0" stopColor="#d9fbff" stopOpacity="0.9" />
            <stop offset="1" stopColor="#d9fbff" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={`vig-${sid}`} cx="0.5" cy="0.42" r="0.8">
            <stop offset="0.5" stopColor="#000" stopOpacity="0" />
            <stop offset="1" stopColor="#000" stopOpacity="0.78" />
          </radialGradient>
          <pattern id={`tile-${sid}`} width="32" height="32" patternUnits="userSpaceOnUse">
            <path d="M0 32H32M32 0V32" stroke="#243039" strokeWidth="1" />
          </pattern>
        </defs>

        {/* ceiling + walls */}
        <rect width="640" height="360" fill={`url(#ceiling-${sid})`} />
        <polygon points="0,120 640,120 640,360 0,360" fill={`url(#floor-${sid})`} />
        <polygon points="0,120 640,120 640,360 0,360" fill={`url(#tile-${sid})`} opacity="0.5" />
        {/* perspective corridor line */}
        <polygon points="0,120 640,120 380,150 260,150" fill="#0a1016" opacity="0.7" />

        {/* ceiling lamp fixtures */}
        {lights.map((l, i) => (
          <g key={i}>
            <rect x={l.x} y={22} width={86} height={7} rx={2} fill={l.on ? '#d8fbff' : '#39434d'} opacity={l.on ? 0.95 : 0.5} />
            <ellipse cx={l.x + 43} cy={40} rx={70} ry={44} fill={`url(#lamp-${sid})`} opacity={l.on ? 0.55 : 0.15} />
            <polygon
              points={`${l.x}, 26 ${l.x + 86}, 26 ${l.x + 130}, 170 ${l.x - 44}, 170`}
              fill={`url(#pool-${sid})`}
              opacity={l.on ? 0.5 : 0.1}
            />
          </g>
        ))}

        {/* overhead pipes running along the ceiling */}
        {[0, 1, 2].map((i) => (
          <g key={i}>
            <rect x="0" y={64 + i * 14} width="640" height={6} fill="#2a3642" />
            <rect x="0" y={64 + i * 14} width="640" height={2} fill="#41515f" opacity="0.8" />
            {[150, 330, 510].map((x) => (
              <rect key={x} x={x} y={64 + i * 14 - 3} width={5} height={12} fill="#1c252d" />
            ))}
          </g>
        ))}

        {/* left racking, receding */}
        {racks.map((r) => (
          <g key={r.d} opacity={0.95 - r.d * 0.1}>
            <rect x={r.x} y={120 + (r.d * 18) / 2} width={30} height={r.h} fill="#1b2530" stroke="#2d3a46" strokeWidth="1" />
            {[0, 1, 2].map((k) => (
              <rect key={k} x={r.x + 2} y={140 + (r.d * 18) / 2 + k * 48} width={26} height={18} fill="#22303c" />
            ))}
          </g>
        ))}

        {/* right racking */}
        {rightRacks.map((r, i) => (
          <g key={i} opacity={0.9 - i * 0.12}>
            <rect x={r.x} y={120 + (i * 18) / 2} width={34} height={r.h} fill="#1b2530" stroke="#2d3a46" strokeWidth="1" />
            {[0, 1, 2].map((k) => (
              <rect key={k} x={r.x + 2} y={142 + (i * 18) / 2 + k * 46} width={30} height={16} fill="#22303c" />
            ))}
          </g>
        ))}

        {/* loading bay doorway with cold exterior light */}
        <rect x="286" y="96" width="74" height="66" fill="#070b0f" />
        <rect x="290" y="100" width="66" height="62" fill="#0e2a36" opacity="0.9" />
        <rect x="290" y="100" width="12" height="62" fill="#173d4c" opacity="0.9" />
        <polygon points="286,162 360,162 400,300 246,300" fill="#123040" opacity="0.12" />

        {/* hazard floor marking */}
        <g opacity="0.7">
          <polygon
            points={`${hazardX},236 ${hazardX + 120},236 ${hazardX + 150},262 ${hazardX - 30},262`}
            fill="#8a6a12"
            opacity="0.55"
          />
          {[0, 1, 2, 3, 4].map((k) => (
            <polygon
              key={k}
              points={`${hazardX + k * 26},236 ${hazardX + k * 26 + 12},236 ${hazardX + k * 26 - 6},262 ${hazardX + k * 26 - 18},262`}
              fill="#c9a227"
              opacity="0.8"
            />
          ))}
        </g>

        {/* foreground maintenance cart silhouette */}
        <g opacity="0.85">
          <rect x="438" y="228" width="96" height="64" rx="4" fill="#141c24" stroke="#2a3742" strokeWidth="1.2" />
          <rect x="438" y="228" width="96" height="10" rx="3" fill="#22303c" />
          <circle cx="458" cy="296" r="7" fill="#0a0f13" stroke="#31404c" />
          <circle cx="514" cy="296" r="7" fill="#0a0f13" stroke="#31404c" />
          <rect x="452" y="204" width="14" height="26" fill="#1d2833" />
        </g>

        <rect width="640" height="360" fill={`url(#vig-${sid})`} />
      </svg>

      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_bottom,transparent_62%,oklch(0.05_0.01_250/0.9))]" />
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-[0.05] mix-blend-overlay"
        style={{ backgroundImage: 'repeating-linear-gradient(to bottom, #fff 0, #fff 1px, transparent 1px, transparent 3px)' }}
      />
      {scanline ? (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-24 animate-scan bg-[linear-gradient(to_bottom,transparent,oklch(0.72_0.13_190/0.06),transparent)]"
        />
      ) : null}

      <div className="pointer-events-none absolute top-0 left-0 flex flex-wrap items-center gap-1.5 p-2.5">
        <span className="rounded-sm bg-graphite-950/80 px-1.5 py-0.5 font-mono text-[9.5px] tracking-[0.12em] text-ink-400 ring-1 ring-white/10">
          {tag}
        </span>
        <span className="rounded-sm bg-graphite-950/80 px-1.5 py-0.5 font-mono text-[9.5px] tracking-[0.12em] text-teal-300 ring-1 ring-teal-500/30">
          {zone}
        </span>
      </div>
      {overlay}
    </div>
  )
}

function mulberry32(a: number) {
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
