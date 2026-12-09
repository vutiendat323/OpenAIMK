import { setNonce } from 'get-nonce'
import { createRoot } from 'react-dom/client'
import './dashboard.css'
import { PreferencesProvider } from '../preferences'
import { DashboardApp } from './DashboardApp'
import { DashboardLanguage } from './language'

const nonce = document.querySelector<HTMLMetaElement>('meta[name="csp-nonce"]')?.content
if (nonce && nonce !== '__CSP_NONCE__') setNonce(nonce)

createRoot(document.getElementById('root')!).render(
  <PreferencesProvider>
    <DashboardLanguage>
      <DashboardApp />
    </DashboardLanguage>
  </PreferencesProvider>,
)
