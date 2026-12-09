import { RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { api, ApiError, money } from '../api'
import { Button } from '../components/ui/button'
import { usePreferences } from '../usePreferences'
import {
  REFRESH_MS,
  chosenRange,
  latestOnly,
  methodLabels,
  orderCount,
  presetRange,
  rangeComplete,
  shopTime,
  soldRows,
} from './data'
import type { MethodKey, Overview, RangeChoice, Totals } from './data'
import { RangePicker } from './RangePicker'
import { RevenueChart } from './RevenueChart'
import { SiteHeader } from './SiteHeader'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from './ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from './ui/table'

const dayMonth = (key: string) => `${key.slice(8, 10)}/${key.slice(5, 7)}`

/** One of the template's section cards. */
function Stat({
  label,
  value,
  note,
  small = false,
}: {
  label: string
  value: string | number
  note?: string
  small?: boolean
}) {
  return (
    <Card
      size={small ? 'sm' : 'default'}
      className="@container/card bg-linear-to-t from-primary/5 to-card shadow-xs"
    >
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle
          className={
            small
              ? 'font-semibold tabular-nums'
              : // The template's two sizes, smaller when the amount would not fit its card.
                'text-[length:clamp(0.875rem,calc(100cqi/var(--em)),1.5rem)] font-semibold tabular-nums @[250px]/card:text-[length:clamp(0.875rem,calc(100cqi/var(--em)),1.875rem)]'
          }
          // About how many ems wide the figure is, at 0.6 em a character.
          style={{ '--em': String(value).length * 0.6 } as CSSProperties}
        >
          {value}
        </CardTitle>
      </CardHeader>
      {note && <CardFooter className="mt-auto text-xs text-muted-foreground">{note}</CardFooter>}
    </Card>
  )
}

function Cells({ totals }: { totals: Totals }) {
  return (
    <>
      <TableCell className="text-right">{totals.orders}</TableCell>
      {methodLabels.map(([method]) => (
        <TableCell key={method} className="text-right @max-3xl/main:hidden">
          {money(totals.methods[method].revenue_vnd)}
        </TableCell>
      ))}
      <TableCell className="text-right font-medium">{money(totals.revenue_vnd)}</TableCell>
    </>
  )
}

/** The cards, the chart and the table of one answer, so that they cannot disagree. */
export function OverviewReport({ data }: { data: Overview }) {
  const { language, t } = usePreferences()
  const { totals, rows, group } = data
  const label = (key: string) => (group === 'hour' ? `${key}h` : dayMonth(key))
  const longLabel = (key: string) =>
    group === 'hour' ? `${key}h` : `${dayMonth(key)}/${key.slice(0, 4)}`
  const name = Object.fromEntries(methodLabels)
  const ofMethod = (method: MethodKey) => money(totals.methods[method].revenue_vnd)
  const ordersOf = (method: MethodKey) => orderCount(totals.methods[method].orders, language, t)

  return (
    <>
      <div className="grid grid-cols-2 gap-4 @3xl/main:grid-cols-4">
        <Stat
          label={t('Doanh thu')}
          value={money(totals.revenue_vnd)}
          note={t('Theo kiosk ghi nhận, chưa trừ hoàn tiền tại quán.')}
        />
        <Stat
          label={t('Tổng đơn hàng')}
          value={totals.orders}
          note={
            data.unpaid_orders > 0
              ? t('{n} đơn chưa trả tiền không được tính.').replace(
                  '{n}',
                  String(data.unpaid_orders),
                )
              : undefined
          }
        />
        <Stat label={t(name.bank)} value={ofMethod('bank')} note={ordersOf('bank')} />
        <Stat label={t(name.xu)} value={ofMethod('xu')} note={ordersOf('xu')} />
      </div>
      <div className="grid grid-cols-2 items-center gap-4 @3xl/main:grid-cols-4">
        <Stat small label={t(name.cash)} value={ofMethod('cash')} />
        <Stat small label={t(name.card)} value={ofMethod('card')} />
        {!totals.methods.cash.orders && !totals.methods.card.orders && (
          <p className="col-span-2 text-xs text-muted-foreground">
            {t('Kiosk chỉ nhận VietQR và Xu')}
          </p>
        )}
      </div>
      {totals.orders === 0 ? (
        <p className="dash-empty">{t('Chưa có đơn đã trả trong khoảng này.')}</p>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>{t('Biểu đồ doanh thu')}</CardTitle>
            </CardHeader>
            <CardContent>
              <RevenueChart
                key={`${data.from}${data.to}`}
                bars={rows.map((row) => ({
                  key: row.key,
                  label: label(row.key),
                  value: row.revenue_vnd,
                  orders: row.orders,
                }))}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>{t('Bảng thống kê')}</CardTitle>
            </CardHeader>
            <CardContent>
              <Table className="tabular-nums">
                <TableHeader>
                  <TableRow>
                    <TableHead>{t(group === 'hour' ? 'Giờ' : 'Ngày')}</TableHead>
                    <TableHead className="text-right">{t('Đơn')}</TableHead>
                    {methodLabels.map(([method, title]) => (
                      <TableHead key={method} className="text-right @max-3xl/main:hidden">
                        {t(title)}
                      </TableHead>
                    ))}
                    <TableHead className="text-right">{t('Doanh thu')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {soldRows(rows).map((row) => (
                    <TableRow key={row.key} data-key={row.key}>
                      <TableCell className="font-medium">{longLabel(row.key)}</TableCell>
                      <Cells totals={row} />
                    </TableRow>
                  ))}
                </TableBody>
                <TableFooter>
                  <TableRow>
                    <TableCell>{t('Tổng')}</TableCell>
                    <Cells totals={totals} />
                  </TableRow>
                </TableFooter>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </>
  )
}

export function OverviewView({ code, onForbidden }: { code: string; onForbidden: () => void }) {
  const { t } = usePreferences()
  const [choice, setChoice] = useState<RangeChoice>(() => ({
    preset: 'today',
    custom: presetRange('month', new Date()),
  }))
  // Kept with the range it answers, so that old totals are never shown under a new range.
  const [result, setResult] = useState<{
    choice: RangeChoice
    data?: Overview
    error?: string
  } | null>(null)
  const [latest] = useState(latestOnly)

  const load = useCallback(async () => {
    const range = chosenRange(choice, new Date())
    if (!range.from || !range.to) return
    try {
      const data = await latest(api.dashboardOverview(code, range))
      if (data) setResult({ choice, data })
    } catch (problem) {
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setResult((previous) => ({
        choice,
        data: previous?.choice === choice ? previous.data : undefined,
        error: (problem as Error).message,
      }))
    }
  }, [choice, code, latest, onForbidden])

  // At once, then on the minute while this tab is the open one.
  useEffect(() => {
    const first = setTimeout(() => void load(), 0)
    const timer = setInterval(() => void load(), REFRESH_MS)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [load])

  const shown = result?.choice === choice ? result : null
  const complete = choice.preset !== 'custom' || rangeComplete(choice.custom)

  return (
    <>
      <SiteHeader title="Tổng quan">
        {shown?.data && <span>{`${t('Cập nhật lúc')} ${shopTime(shown.data.generated_at)}`}</span>}
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t('Làm mới')}
          onClick={() => void load()}
        >
          <RefreshCw />
        </Button>
      </SiteHeader>
      <div className="flex flex-col gap-4 p-4 lg:p-6">
        <RangePicker choice={choice} onChange={setChoice} />
        {!complete ? (
          <p className="dash-empty" role="status">
            {t('Chọn đủ hai ngày.')}
          </p>
        ) : (
          <>
            {shown?.error && (
              <p className="dash-error" role="alert">
                {t(shown.error)}
              </p>
            )}
            {shown?.data ? (
              <OverviewReport data={shown.data} />
            ) : (
              !shown?.error && (
                <p className="dash-empty" role="status">
                  {t('Đang tải…')}
                </p>
              )
            )}
          </>
        )}
      </div>
    </>
  )
}
