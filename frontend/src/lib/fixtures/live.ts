import type { LiveSession, VisionSource } from '../types'
import { fixtureSession, fixtureSources } from './vision'

export function fixtureLiveSources(): VisionSource[] {
  return fixtureSources()
}

export function fixtureLiveSession(): LiveSession {
  return fixtureSession()
}
