// Renders Robot Trend for scripts/render-pet-snapshots.py. It imports the kiosk's own trend.ts
// through Vite, so the pictures carry the printed chest text and the idle smile.
import { snapshot } from 'wobnimo'
import { trend, trendPalette } from '../src/components/pet/trend'

declare global {
  interface Window {
    snapshots?: Record<string, string>
    snapshotError?: string
  }
}

// The same options as Volt's fallbacks (public/pet/README.md), held 2.2 s instead of 1.5 s: the
// engine's first blink runs from about 1.4 s, so the default catches the eyes closed.
const fallback = { size: 384, pixelRatio: 1, framing: 1.05, floor: 0, seed: 0.5, settle: 2.2 }
const states = ['idle', 'thinking', 'listening', 'speaking', 'error'] as const
const turns = [0, 45, 90, 180]
// Every state's face, for review (output/trend-robot/face-<state>.png).
const faces = [
  'idle',
  'happy',
  'celebrating',
  'speaking',
  'listening',
  'thinking',
  'working',
  'error',
  'surprised',
  'sad',
  'sleeping',
] as const

async function render() {
  const pictures: Record<string, string> = {}
  for (const state of states) {
    const canvas = await snapshot(trend, { ...fallback, state, palette: trendPalette })
    pictures[`trend-${state}`] = canvas.toDataURL('image/webp', 0.9)
  }
  for (const degrees of turns) {
    const canvas = await snapshot(trend, {
      ...fallback,
      size: 512,
      state: 'idle',
      turn: (degrees * Math.PI) / 180,
      palette: trendPalette,
    })
    pictures[`turn-${degrees}`] = canvas.toDataURL('image/png')
  }
  for (const state of faces) {
    const canvas = await snapshot(trend, { ...fallback, size: 320, state, palette: trendPalette })
    pictures[`face-${state}`] = canvas.toDataURL('image/png')
  }
  window.snapshots = pictures
}

render().catch((error: unknown) => {
  window.snapshotError = String(error)
})
