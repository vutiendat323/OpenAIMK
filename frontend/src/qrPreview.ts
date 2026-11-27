import { useRef, useSyncExternalStore } from 'react'

// The newest camera picture the host sent while it scans for a QR code, and when it read one.
// The pictures come ten times a second: they live here, outside React state, so only the one
// component that shows them (CameraPreview, through `useQrPreview`) renders again.
const WINDOW_MS = 1000
const TICK_MS = 250

let frame: { src: string; at: number } | null = null
let readAt: number | null = null
const listeners = new Set<() => void>()
let tick: ReturnType<typeof setInterval> | undefined

function emit() {
  for (const listener of [...listeners]) listener()
}

export function publishPreview(jpeg: string) {
  frame = { src: `data:image/jpeg;base64,${jpeg}`, at: Date.now() }
  emit()
}

export function publishRead() {
  readAt = Date.now()
  emit()
}

export function resetPreview() {
  frame = null
  readAt = null
  emit()
}

// The clock runs only while someone looks: it lets a stale picture and a finished flash show.
export function subscribePreview(listener: () => void) {
  listeners.add(listener)
  if (listeners.size === 1) tick = setInterval(emit, TICK_MS)
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) clearInterval(tick)
  }
}

export interface QrPreview {
  src: string | null
  fresh: boolean
  flashing: boolean
}

export function useQrPreview(now: () => number = Date.now): QrPreview {
  const last = useRef<QrPreview | null>(null)
  function snapshot(): QrPreview {
    const at = now()
    const next = {
      src: frame?.src ?? null,
      fresh: frame !== null && at - frame.at < WINDOW_MS,
      flashing: readAt !== null && at - readAt < WINDOW_MS,
    }
    const old = last.current
    if (old && old.src === next.src && old.fresh === next.fresh && old.flashing === next.flashing)
      return old
    last.current = next
    return next
  }
  return useSyncExternalStore(subscribePreview, snapshot, snapshot)
}
