// The payment states that change on their own: the poll goes on until they settle.
// "awaiting_scan" is a Xu order waiting for the guest to show the app's QR to the camera.
const POLLING = ['pending', 'creating', 'unavailable', 'awaiting_scan']
export const keepsPolling = (status: string) => POLLING.includes(status)
