import { Gift, LayoutDashboard, Lock, ReceiptText, Settings } from 'lucide-react'
import type { CSSProperties, ReactNode } from 'react'
import { usePreferences } from '../usePreferences'
import { LanguageSwitch } from './LanguageSwitch'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
} from './ui/sidebar'
import { useSidebar } from './ui/use-sidebar'

export type Tab = 'overview' | 'orders' | 'reward' | 'kiosk'

const sections = [
  ['overview', 'Tổng quan', LayoutDashboard],
  ['orders', 'Đơn hàng', ReceiptText],
  ['reward', 'Reward / Marketing', Gift],
  ['kiosk', 'Kiosk', Settings],
] as const

type Actions = { tab: Tab; onTab: (tab: Tab) => void; onLock: () => void }

function Menu({ tab, onTab, onLock }: Actions) {
  const { t } = usePreferences()
  // On a phone the menu is a drawer, so choosing from it closes it.
  const { setOpenMobile } = useSidebar()

  return (
    <Sidebar variant="inset">
      <SidebarHeader>
        <p className="px-2 py-1.5 text-base font-semibold">Trend Coffee</p>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              {sections.map(([key, label, Icon]) => (
                <SidebarMenuItem key={key}>
                  <SidebarMenuButton
                    type="button"
                    isActive={tab === key}
                    aria-current={tab === key ? 'page' : undefined}
                    onClick={() => {
                      setOpenMobile(false)
                      onTab(key)
                    }}
                  >
                    <Icon />
                    <span>{t(label)}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <div className="px-2">
          <LanguageSwitch />
        </div>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              type="button"
              onClick={() => {
                setOpenMobile(false)
                onLock()
              }}
            >
              <Lock />
              <span>{t('Khóa')}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  )
}

/** The frame of the shadcn `dashboard-01` template: menu on the left, the page beside it. */
export function DashboardShell({ children, ...actions }: Actions & { children: ReactNode }) {
  return (
    <SidebarProvider
      className="dash"
      style={{ '--header-height': 'calc(var(--spacing) * 12)' } as CSSProperties}
    >
      <Menu {...actions} />
      <SidebarInset className="min-w-0">
        <div className="@container/main flex min-w-0 flex-1 flex-col">{children}</div>
      </SidebarInset>
    </SidebarProvider>
  )
}
