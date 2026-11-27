// Face-ID on the screen (2026-11-25): the consent card after an order and the "Quên tôi" button
// for a recognised guest. The kiosk decides; the screen only follows its events.
export interface FaceIdState {
  open: boolean
  name: string
  recognized: string
  busy: boolean
  error: string
}

export const faceIdInitial: FaceIdState = {
  open: false,
  name: '',
  recognized: '',
  busy: false,
  error: '',
}

export const FACE_ID_NAME_MAX = 40

export function canAgree(name: string): boolean {
  const trimmed = name.trim()
  return trimmed.length > 0 && trimmed.length <= FACE_ID_NAME_MAX
}

export function faceIdOnEvent(
  state: FaceIdState,
  event: { type: string; name?: string },
): FaceIdState {
  switch (event.type) {
    case 'session':
    case 'ended':
      return faceIdInitial
    case 'face_id_offer':
      return { ...state, open: true, error: '' }
    case 'face_id_name':
      return { ...state, name: event.name || state.name }
    case 'face_id_saved':
      return { ...state, open: false, busy: false, error: '', recognized: event.name || state.name }
    case 'face_id_known':
      return { ...state, recognized: event.name || '' }
    case 'face_id_forgotten':
      return { ...state, recognized: '' }
    default:
      return state
  }
}

// The letter in the yellow circle of the member chip: the first character of the name.
export function memberInitial(name: string): string {
  const first = Array.from(name.trim())[0]
  return first ? first.toLocaleUpperCase('vi') : ''
}
