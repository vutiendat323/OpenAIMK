// What a `voice_turn` event does to Trend's player. The server sends `hold: false` for a guest
// turn into silence: drop the queue only, so the next reply is heard (2026-11-23 16:28: four
// short replies were muted until an assistant turn that came after they had played). A guest
// cutting Trend off, or the kiosk stopping a reply, holds it; so does an older server.
export function voiceTurnAction(event: {
  type: string
  role?: string
  hold?: boolean
}): 'stop' | 'interrupt' | 'resume' | null {
  if (event.type !== 'voice_turn') return null
  if (event.role !== 'user') return 'resume'
  return event.hold === false ? 'stop' : 'interrupt'
}
