import { useCallback, useEffect, useState } from 'react'
import { KioskTimingSettings } from '../components/KioskTimingSettings'
import { DashboardShell } from './DashboardShell'
import type { Tab } from './DashboardShell'
import { idleExpired } from './data'
import { OrdersView } from './OrdersView'
import { OverviewView } from './OverviewView'
import { RewardView } from './RewardView'
import { SiteHeader } from './SiteHeader'
import { StaffGate } from './StaffGate'
import { Card, CardContent } from './ui/card'

export function DashboardApp() {
  // The staff code stays in memory only: a reload asks for it again.
  const [code, setCode] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const lock = useCallback(() => setCode(null), [])

  // An unattended window must not keep showing revenue.
  useEffect(() => {
    if (code === null) return
    let last = Date.now()
    // Wall time, so that a tab that slept through the limit locks as soon as it wakes.
    const check = () => {
      if (idleExpired(last, Date.now())) lock()
    }
    const touch = () => {
      check()
      last = Date.now()
    }
    const timer = setInterval(check, 1000)
    window.addEventListener('pointerdown', touch, true)
    window.addEventListener('keydown', touch, true)
    document.addEventListener('visibilitychange', check)
    return () => {
      clearInterval(timer)
      window.removeEventListener('pointerdown', touch, true)
      window.removeEventListener('keydown', touch, true)
      document.removeEventListener('visibilitychange', check)
    }
  }, [code, lock])

  if (code === null)
    return (
      <main className="dash flex min-h-svh items-center justify-center p-4">
        <StaffGate onUnlock={setCode} />
      </main>
    )

  return (
    <DashboardShell tab={tab} onTab={setTab} onLock={lock}>
      {tab === 'overview' && <OverviewView code={code} onForbidden={lock} />}
      {tab === 'orders' && <OrdersView code={code} onForbidden={lock} />}
      {tab === 'reward' && <RewardView code={code} onForbidden={lock} />}
      {tab === 'kiosk' && (
        <>
          <SiteHeader title="Kiosk" />
          <div className="p-4 lg:p-6">
            <Card className="dash-kiosk max-w-[640px]">
              <CardContent>
                <KioskTimingSettings staffCode={code} onForbidden={lock} />
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </DashboardShell>
  )
}
