import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { translate } from '../translations'
import { PreferencesContext, usePreferences } from '../usePreferences'
import type { Language } from '../usePreferences'

// Its own key: the kiosk's language belongs to the guest screen, which staff must not change.
const KEY = 'trendcoffee.dashboard.language'

// The kiosk's English for these words speaks to a guest ("My cart", "Checkout").
const staffEnglish: Record<string, string> = { 'Đơn hàng': 'Orders', 'Thanh toán': 'Payment' }

function chosen(): Language | null {
  try {
    const value = localStorage.getItem(KEY)
    return value === 'vi' || value === 'en' ? value : null
  } catch {
    return null
  }
}

/** The dashboard's language: the kiosk's until the staff choose one here. */
export function DashboardLanguage({ children }: { children: ReactNode }) {
  const kiosk = usePreferences()
  const [language, setLanguage] = useState<Language>(() => chosen() ?? kiosk.language)
  // Not a layout effect: it must run after the kiosk provider has set its own `lang`.
  useEffect(() => {
    document.documentElement.lang = language
  }, [language])
  const value = useMemo(
    () => ({
      ...kiosk,
      language,
      setLanguage: (next: Language) => {
        setLanguage(next)
        try {
          localStorage.setItem(KEY, next)
        } catch {
          // The choice still holds for this page when browser storage is unavailable.
        }
      },
      t: (text: string) => (language === 'en' && staffEnglish[text]) || translate(language, text),
    }),
    [kiosk, language],
  )
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>
}
