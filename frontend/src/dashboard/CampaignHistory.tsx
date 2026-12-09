import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api'
import { usePreferences } from '../usePreferences'
import { LOG_ACTIONS, campaignError, logDetail } from './campaigns'
import type { CampaignReport, LogAction, LogEntry } from './campaigns'
import { chosenRange, latestOnly, presetRange, rangeComplete, shopTime } from './data'
import type { RangeChoice } from './data'
import { RangePicker } from './RangePicker'
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from './ui/table'

const dayMonth = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`

/** Gifts given by day (rows) and reward (columns), with the totals below. */
export function CampaignReportTable({ report }: { report: CampaignReport }) {
  const { t } = usePreferences()
  if (report.given === 0)
    return <p className="dash-empty">{t('Chưa tặng quà nào trong khoảng này.')}</p>
  const dayTotal = (counts: Record<string, number>) =>
    Object.values(counts).reduce((sum, count) => sum + count, 0)

  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>{t('Ngày')}</TableHead>
            {report.rewards.map((reward) => (
              <TableHead key={reward} className="text-right">
                {t(reward)}
              </TableHead>
            ))}
            <TableHead className="text-right">{t('Tổng')}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {report.days.map((day) => (
            <TableRow key={day.date}>
              <TableCell>{dayMonth(day.date)}</TableCell>
              {report.rewards.map((reward) => (
                <TableCell key={reward} className="text-right tabular-nums">
                  {day.counts[reward] ?? 0}
                </TableCell>
              ))}
              <TableCell className="text-right tabular-nums">{dayTotal(day.counts)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
        <TableFooter>
          <TableRow>
            <TableCell>{t('Tổng')}</TableCell>
            {report.rewards.map((reward) => (
              <TableCell key={reward} className="text-right tabular-nums">
                {report.totals[reward] ?? 0}
              </TableCell>
            ))}
            <TableCell className="text-right tabular-nums">{report.given}</TableCell>
          </TableRow>
        </TableFooter>
      </Table>
    </div>
  )
}

/** Every save and state change, newest first. */
export function CampaignLog({
  entries,
  names,
}: {
  entries: LogEntry[]
  names: Record<string, string>
}) {
  const { t } = usePreferences()
  if (entries.length === 0) return <p className="dash-empty">{t('Chưa có thay đổi nào.')}</p>
  return (
    <ol className="dash-campaign-log">
      {[...entries].reverse().map((entry, index) => {
        const detail = logDetail(entry, t, names)
        return (
          <li key={index}>
            <span className="text-muted-foreground tabular-nums">{shopTime(entry.at)}</span>
            <span className="font-medium">
              {t(LOG_ACTIONS[entry.action as LogAction] ?? entry.action)}
            </span>
            {detail && <span className="text-muted-foreground">{detail}</span>}
          </li>
        )
      })}
    </ol>
  )
}

type TabProps = { code: string; id: string; onForbidden: () => void }

function useAlive() {
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  return alive
}

/** The Báo cáo tab: the last 7 days unless the manager picks other dates. */
export function CampaignReportTab({ code, id, onForbidden }: TabProps) {
  const { t } = usePreferences()
  const [choice, setChoice] = useState<RangeChoice>(() => ({
    preset: 'week',
    custom: presetRange('week', new Date()),
  }))
  const [result, setResult] = useState<{
    choice: RangeChoice
    data?: CampaignReport
    error?: string
  } | null>(null)
  const [latest] = useState(latestOnly)
  const alive = useAlive()

  const load = useCallback(async () => {
    const range = chosenRange(choice, new Date())
    if (!rangeComplete(range)) return
    try {
      const data = await latest(api.campaignReport(code, id, range))
      if (data && alive.current) setResult({ choice, data })
    } catch (problem) {
      if (!alive.current) return
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setResult({ choice, error: campaignError(problem) })
    }
  }, [choice, code, id, latest, onForbidden, alive])

  useEffect(() => {
    const first = setTimeout(() => void load(), 0)
    return () => clearTimeout(first)
  }, [load])

  const shown = result?.choice === choice ? result : null
  const complete = choice.preset !== 'custom' || rangeComplete(choice.custom)

  return (
    <div className="flex flex-col gap-3">
      <RangePicker compact choice={choice} onChange={setChoice} />
      {!complete ? (
        <p className="dash-empty" role="status">
          {t('Chọn đủ hai ngày.')}
        </p>
      ) : shown?.error ? (
        <p className="dash-error" role="alert">
          {t(shown.error)}
        </p>
      ) : shown?.data ? (
        <CampaignReportTable report={shown.data} />
      ) : (
        <p className="dash-empty" role="status">
          {t('Đang tải…')}
        </p>
      )}
    </div>
  )
}

/** The Nhật ký tab; read again when the campaign changes (`version`). */
export function CampaignLogTab({
  code,
  id,
  onForbidden,
  names,
  version,
}: TabProps & { names: Record<string, string>; version: string }) {
  const { t } = usePreferences()
  const [result, setResult] = useState<{ entries?: LogEntry[]; error?: string } | null>(null)

  useEffect(() => {
    let active = true
    api
      .campaignLog(code, id)
      .then((entries) => {
        if (active) setResult({ entries })
      })
      .catch((problem: Error) => {
        if (!active) return
        if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
        setResult({ error: campaignError(problem) })
      })
    return () => {
      active = false
    }
  }, [code, id, onForbidden, version])

  if (result?.error)
    return (
      <p className="dash-error" role="alert">
        {t(result.error)}
      </p>
    )
  if (!result?.entries)
    return (
      <p className="dash-empty" role="status">
        {t('Đang tải…')}
      </p>
    )
  return <CampaignLog entries={result.entries} names={names} />
}
