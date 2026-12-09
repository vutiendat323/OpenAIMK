// The payment states that change on their own: the poll goes on until they settle.
// "awaiting_scan" is a Xu order waiting for the guest to show the app's QR to the camera.
const POLLING = ['pending', 'creating', 'unavailable', 'awaiting_scan']
export const keepsPolling = (status: string) => POLLING.includes(status)
// The shown status just turned paid: Hoàn tất opens once (checkout steps, 2026-11-28).
export const becamePaid = (previous: string | undefined, next: string | undefined) =>
  next === 'paid' && previous !== 'paid'
