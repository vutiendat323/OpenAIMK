import type { Fulfillment } from './types'

/** How the order is served, shown under its code: "Mang đi", or "Tại quán · Bàn 3". */
export function orderPlace(
  fulfillment: Fulfillment | undefined,
  tableLabel: string | null | undefined,
  t: (text: string) => string,
): string | null {
  if (fulfillment === 'takeaway') return t('Mang đi')
  if (fulfillment !== 'at_table') return null
  const table = (tableLabel || '').trim()
  return t('Tại quán') + (table ? ' · ' + t('Bàn') + ' ' + table : '')
}
