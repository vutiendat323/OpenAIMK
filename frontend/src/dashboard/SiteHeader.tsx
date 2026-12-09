import type { ReactNode } from 'react'
import { usePreferences } from '../usePreferences'
import { Separator } from './ui/separator'
import { SidebarTrigger } from './ui/sidebar'

/** The page's title bar; `children` are its actions on the right. */
export function SiteHeader({ title, children }: { title: string; children?: ReactNode }) {
  const { t } = usePreferences()
  return (
    <header className="flex h-(--header-height) shrink-0 items-center gap-2 border-b">
      <div className="flex w-full items-center gap-1 px-4 lg:gap-2 lg:px-6">
        <SidebarTrigger className="-ml-1" />
        <Separator
          orientation="vertical"
          className="mx-2 data-[orientation=vertical]:h-4 data-[orientation=vertical]:self-center"
        />
        <h1 className="text-base font-medium">{t(title)}</h1>
        {children && (
          <div className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
            {children}
          </div>
        )}
      </div>
    </header>
  )
}
