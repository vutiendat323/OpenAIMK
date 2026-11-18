import type { Fulfillment } from './types'

/** How the order is served, shown under its code: "Mang đi" or "Tại quán". Never the table
 * number: the kiosk picks the first free table for the shop's order system and the guest sits
 * anywhere (user decision 2026-11-18). */
export function orderPlace(
  fulfillment: Fulfillment | undefined,
  t: (text: string) => string,
): string | null {
  if (fulfillment === 'takeaway') return t('Mang đi')
  if (fulfillment !== 'at_table') return null
  return t('Tại quán')
}
