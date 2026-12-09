import { ChevronLeft, ChevronRight, CircleCheck, RefreshCw, Search, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, money } from '../api'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '../components/ui/sheet'
import { usePreferences } from '../usePreferences'
import {
  chosenRange,
  latestOnly,
  methodLabels,
  orderCount,
  orderStatus,
  presetRange,
  printAlert,
  rangeComplete,
  shopTime,
} from './data'
import type { DashboardOrder, OrderPage, OrderQuery, RangeChoice } from './data'
import { OrderDetail } from './OrderDetail'
import { RangePicker } from './RangePicker'
import { SiteHeader } from './SiteHeader'
import { Badge } from './ui/badge'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/table'

export function OrdersTable({
  page,
  onPage,
}: {
  page: OrderPage
  onPage?: (page: number) => void
}) {
  const { language, t } = usePreferences()
  const [open, setOpen] = useState<DashboardOrder | null>(null)
  // The panel has no trigger of its own: give the focus back to the row's time when it closes.
  const opener = useRef<HTMLElement | null>(null)
  const method = Object.fromEntries(methodLabels)

  return (
    <>
      {page.orders.length === 0 ? (
        <p className="dash-empty">{t('Không có đơn nào.')}</p>
      ) : (
        <div className="overflow-hidden rounded-lg border bg-card">
          <Table>
            <TableHeader className="bg-muted">
              <TableRow>
                <TableHead>{t('Giờ')}</TableHead>
                <TableHead className="@max-3xl/main:hidden">{t('Thẻ')}</TableHead>
                <TableHead>{t('Món')}</TableHead>
                <TableHead className="text-right">{t('Thực thu')}</TableHead>
                <TableHead className="@max-3xl/main:hidden">{t('Hình thức')}</TableHead>
                <TableHead>{t('Trạng thái')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {page.orders.map((order) => {
                const alert = printAlert(order)
                return (
                  <TableRow
                    key={order.id}
                    className="cursor-pointer"
                    onClick={(event) => {
                      opener.current = event.currentTarget.querySelector('button')
                      setOpen(order)
                    }}
                  >
                    <TableCell className="@max-3xl/main:whitespace-normal">
                      <button
                        type="button"
                        className="text-left underline underline-offset-4"
                        aria-haspopup="dialog"
                      >
                        {shopTime(order.created_at)}
                      </button>
                    </TableCell>
                    <TableCell className="@max-3xl/main:hidden">
                      {order.vibrating_card ?? '—'}
                    </TableCell>
                    <TableCell className="whitespace-normal @3xl/main:min-w-52">
                      <span className="line-clamp-2">
                        {order.lines.map((line) => `${line.quantity}× ${line.name}`).join(', ')}
                      </span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {order.charged_vnd === null ? '—' : money(order.charged_vnd)}
                    </TableCell>
                    <TableCell className="@max-3xl/main:hidden">
                      {t(method[order.method])}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-col items-start gap-1">
                        <Badge variant={order.paid ? 'outline' : 'destructive'}>
                          {order.paid && <CircleCheck data-icon="inline-start" />}
                          {t(orderStatus(order))}
                        </Badge>
                        {alert && <Badge variant="destructive">{t(alert)}</Badge>}
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
      <div className="flex items-center justify-end gap-2 text-sm text-muted-foreground max-sm:justify-center">
        <Button
          variant="outline"
          size="icon-sm"
          aria-label={t('Trang trước')}
          disabled={page.page <= 1}
          onClick={() => onPage?.(page.page - 1)}
        >
          <ChevronLeft />
        </Button>
        <span>{`${t('trang')} ${page.page}/${page.pages} · ${orderCount(page.total, language, t)}`}</span>
        <Button
          variant="outline"
          size="icon-sm"
          aria-label={t('Trang sau')}
          disabled={page.page >= page.pages}
          onClick={() => onPage?.(page.page + 1)}
        >
          <ChevronRight />
        </Button>
      </div>
      <Sheet open={open !== null} onOpenChange={(next) => !next && setOpen(null)}>
        <SheetContent
          className="dash gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md"
          // The sheet's own close button is named in Vietnamese only.
          showCloseButton={false}
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            opener.current?.focus()
          }}
        >
          <SheetClose asChild>
            <Button variant="ghost" size="icon-sm" className="absolute top-3 right-3">
              <X />
              <span className="sr-only">{t('Đóng')}</span>
            </Button>
          </SheetClose>
          {open && (
            <>
              <SheetHeader>
                <SheetTitle>{`${t('Đơn lúc')} ${shopTime(open.created_at)}`}</SheetTitle>
                <SheetDescription>
                  {t('Chi tiết đơn')}
                  {open.vibrating_card !== null && ` · ${t('Thẻ')} ${open.vibrating_card}`}
                </SheetDescription>
              </SheetHeader>
              <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
                <OrderDetail order={open} />
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </>
  )
}

type Filters = Pick<OrderQuery, 'paid' | 'method' | 'q' | 'page'> & { choice: RangeChoice }

export function OrdersView({ code, onForbidden }: { code: string; onForbidden: () => void }) {
  const { t } = usePreferences()
  const [filters, setFilters] = useState<Filters>(() => ({
    choice: { preset: 'today', custom: presetRange('month', new Date()) },
    paid: 'all',
    method: 'all',
    q: '',
    page: 1,
  }))
  const [result, setResult] = useState<{
    filters: Filters
    data?: OrderPage
    error?: string
  } | null>(null)
  const [latest] = useState(latestOnly)
  // A changed filter starts again at the first page.
  const change = (patch: Partial<Filters>) =>
    setFilters((previous) => ({ ...previous, page: 1, ...patch }))

  const load = useCallback(async () => {
    const { choice, ...query } = filters
    const range = chosenRange(choice, new Date())
    if (!rangeComplete(range)) return
    try {
      const data = await latest(api.dashboardOrders(code, { ...range, ...query }))
      if (data) setResult({ filters, data })
    } catch (problem) {
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setResult({ filters, error: (problem as Error).message })
    }
  }, [filters, code, latest, onForbidden])

  // A short pause, so that typing a search does not ask once a key.
  useEffect(() => {
    const timer = setTimeout(() => void load(), 300)
    return () => clearTimeout(timer)
  }, [load])

  const stale = result?.filters !== filters
  const complete = filters.choice.preset !== 'custom' || rangeComplete(filters.choice.custom)

  return (
    <>
      <SiteHeader title="Đơn hàng">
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
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              className="pl-8"
              type="search"
              maxLength={100}
              aria-label={t('Tìm: số thẻ, món')}
              placeholder={t('Tìm: số thẻ, món')}
              value={filters.q}
              onChange={(event) => change({ q: event.target.value })}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            <RangePicker
              compact
              choice={filters.choice}
              onChange={(choice) => change({ choice })}
            />
            <Select
              value={filters.paid}
              onValueChange={(paid) => change({ paid: paid as Filters['paid'] })}
            >
              <SelectTrigger aria-label={t('Thanh toán')}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent position="popper">
                <SelectItem value="all">{t('Tất cả')}</SelectItem>
                <SelectItem value="paid">{t('Đã trả')}</SelectItem>
                <SelectItem value="unpaid">{t('Chưa trả')}</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={filters.method}
              onValueChange={(method) => change({ method: method as Filters['method'] })}
            >
              <SelectTrigger aria-label={t('Hình thức')}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent position="popper">
                <SelectItem value="all">{t('Mọi hình thức')}</SelectItem>
                {methodLabels.map(([method, name]) => (
                  <SelectItem key={method} value={method}>
                    {t(name)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        {!complete ? (
          <p className="dash-empty" role="status">
            {t('Chọn đủ hai ngày.')}
          </p>
        ) : (
          <>
            {stale && (
              <p className="text-xs text-muted-foreground" role="status">
                {t('Đang tải…')}
              </p>
            )}
            {!stale && result?.error && (
              <p className="dash-error" role="alert">
                {t(result.error)}
              </p>
            )}
            {result?.data && <OrdersTable page={result.data} onPage={(page) => change({ page })} />}
          </>
        )}
      </div>
    </>
  )
}
