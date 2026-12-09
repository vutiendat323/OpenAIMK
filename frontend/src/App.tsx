import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react'
import {
  AlertCircle,
  ChevronUp,
  Check,
  ClipboardCheck,
  Menu,
  QrCode,
  Search,
  ShoppingCart,
  X,
} from 'lucide-react'
import { Button } from './components/ui/button'
import { Input } from './components/ui/input'
import { ProductImage } from './components/ProductImage'
import { Cart } from './components/Cart'
import { HeaderShortcuts } from './components/HeaderShortcuts'
import { CheckoutProcessing } from './components/CheckoutProcessing'
import { ProductPanel } from './components/OrderDialogs'
import { GiftReveal } from './components/GiftReveal'
import { needsGiftFetch, pickGiftOrder } from './giftReveal'
import { PayMethodStep } from './components/PayMethodStep'
import { defaultSidebarWidth } from './sidebarWidth'
import { MemberGreeting } from './components/MemberGreeting'
import {
  STEP_LABELS,
  acceptsView,
  markPaid,
  reorderLines,
  successView,
  dockAction,
  canSend,
  hostStateArrived,
  initialMethodTap,
  isDoneOrder,
  stepStatus,
  selectMethod,
} from './checkoutSteps'
import type { MethodTap } from './checkoutSteps'
import { ProgressPanel } from './components/ProgressPanel'
import { PaymentQr } from './components/PaymentQr'
import { AvatarAssistant } from './components/AvatarAssistant'
import { SettingsDialog } from './components/SettingsDialog'
import { VirtualKeyboard } from './components/VirtualKeyboard'
import { StaffUnlock } from './components/StaffUnlock'
import { FaceIdConsent, FaceIdMember } from './components/FaceIdConsent'
import { faceIdInitial, faceIdOnEvent } from './faceId'
import { QR_HINTS } from './qrHints'
import { staffPromptRequired } from './staffPrompt'
import { matchShortcut, saveShown, storedShown } from './kioskShortcuts'
import { DEFAULT_IDLE_SECONDS } from './kioskTiming'
import { usePreferences } from './usePreferences'
import { initialNavigation, navigationReducer } from './navigation'
import type { NavigationAction } from './navigation'
import { filterMenu } from './menuSearch'
import { ApiError, api, money } from './api'
import { initialState, leavesVoucherScan, memberDialogOpened, reducer, voucherTap } from './state'
import type { Action, KioskState } from './state'
import { useKioskVoice } from './useKioskVoice'
import { publishPreview, publishRead, resetPreview } from './qrPreview'
import type {
  Fulfillment,
  Gift,
  ImageMap,
  MenuCategory,
  MenuItem,
  Options,
  Order,
  PaymentMethod,
} from './types'
import allCategory from '../Category/tat-ca-clean.png'
import bestSellerCategory from '../Category/Rising flame and star icon-2.png'
import smoothieCategory from '../Category/Fruit smoothie cup with apple-3.png'
import newCategory from '../Category/Evergreen three-star sparkle icon-4.png'
import cakeCategory from '../Category/Green layered cake slice with cherry-5.png'
import coffeeCategory from '../Category/Steaming green coffee cup icon-6.png'
import foodCategory from '../Category/Green chicken drumstick cutlery icon-7.png'
import sodaCategory from '../Category/Fizzy soda cup icon-8.png'
import beerCategory from '../Category/Foamy beer mug and wine glass-9.png'
import teaCategory from '../Category/Teapot and tea cup icon-10.png'
import customPriceCategory from '../Category/Restaurant kiosk price tag-11.png'
import cartBucket from '../Category/green-open-bucket-no-drumstick.png'
import brandLogo from '../Category/Noel Trend Coffee logo.png'

const categoryIcons: Record<string, string> = {
  'cà phê': coffeeCategory,
  'món trà': teaCategory,
  'sinh tố': smoothieCategory,
  'món bánh': cakeCategory,
  'món ăn': foodCategory,
  'nước giải khát': sodaCategory,
  'bia/ rượu vang': beerCategory,
  'giá tùy chỉnh': customPriceCategory,
}
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Chưa xử lý được yêu cầu.'
// The voucher on the cart now, for the "why" of a changed total (final review I9).
const appliedVoucher = (state: KioskState) =>
  state.voucher?.title && !state.voucher.off ? state.voucher.title : null
export default function App() {
  const { t, character } = usePreferences()
  const [state, localDispatch] = useReducer(reducer, undefined, initialState)
  const stateRef = useRef(state)
  useLayoutEffect(() => {
    stateRef.current = state
  }, [state])
  const [items, setItems] = useState<MenuItem[]>([])
  const [catalogs, setCatalogs] = useState<MenuCategory[]>([])
  const [tables, setTables] = useState<
    { id: string; name: string; status: string; available: boolean; location: string }[]
  >([])
  const [tablesLoading, setTablesLoading] = useState(false)
  const [merchantConnected, setMerchantConnected] = useState(false)
  const [images, setImages] = useState<ImageMap>({})
  const [token, setToken] = useState('')
  const [generation, setGeneration] = useState(0)
  const [bootRevision, setBootRevision] = useState(0)
  const [faceId, setFaceId] = useState(faceIdInitial)
  const epoch = useRef(0)
  const [loading, setLoading] = useState(true)
  const [bootError, setBootError] = useState('')
  const [category, setCategory] = useState('all')
  const [query, setQuery] = useState('')
  const [voiceMenuIds, setVoiceMenuIds] = useState<string[] | null>(null)
  const [selected, setSelected] = useState<MenuItem | null>(null)
  const [navigation, navigate] = useReducer(navigationReducer, initialNavigation)
  const [viewportWidth, setViewportWidth] = useState(() => window.innerWidth)
  const [customSidebarWidth, setCustomSidebarWidth] = useState<number | null>(null)
  const maxSidebarWidth = Math.floor(viewportWidth * 0.94)
  const minSidebarWidth = Math.min(280, maxSidebarWidth)
  const sidebarWidth = Math.min(
    maxSidebarWidth,
    customSidebarWidth ?? defaultSidebarWidth(viewportWidth),
  )
  useEffect(() => {
    const updateViewportWidth = () => setViewportWidth(window.innerWidth)
    window.addEventListener('resize', updateViewportWidth)
    return () => window.removeEventListener('resize', updateViewportWidth)
  }, [])
  function resizeSidebar(width: number) {
    setCustomSidebarWidth(Math.max(minSidebarWidth, Math.min(maxSidebarWidth, Math.round(width))))
  }
  const navigationButton = useRef<HTMLButtonElement>(null)
  const sidebar = useRef<HTMLElement>(null)
  // A short list (a category, search results) can sit above the screen when the menu is scrolled down.
  function scrollMenuToTop() {
    menuScroll.current?.scrollTo({ top: 0, behavior: 'instant' })
  }
  function showView(view: NavigationAction) {
    if (submitLock.current) return
    setSelected(null)
    navigate(view)
    if (view === 'menu') navigationButton.current?.focus()
  }
  function closeSidebar() {
    if (submitLock.current) return
    navigate('close')
    navigationButton.current?.focus()
  }
  const progress = navigation.open && navigation.view === 'progress'
  useEffect(() => {
    if (!navigation.open) return
    const onKey = (event: KeyboardEvent) => {
      if (
        event.key === 'Escape' &&
        !event.defaultPrevented &&
        !document.querySelector('[role="dialog"], [role="listbox"]')
      ) {
        event.preventDefault()
        closeSidebar()
      }
    }
    window.addEventListener('keydown', onKey)
    sidebar.current?.focus({ preventScroll: true })
    return () => window.removeEventListener('keydown', onKey)
  }, [navigation.open, navigation.view])
  // Staff controls (Settings, microphone, start talking, table picker) start hidden on every
  // page load. Ctrl+Alt+S shows them; the choice is not remembered.
  const [settingsVisible, setSettingsVisible] = useState(false)
  const [keyboardEnabled, setKeyboardEnabled] = useState(() => storedShown('keyboard'))
  // Staff-only actions (Settings, microphone on/off) need the staff code once per page load.
  const [staffVerified, setStaffVerified] = useState(false)
  const [staffAction, setStaffAction] = useState<(() => void) | null>(null)
  const staffOnly = (action: () => void) =>
    staffVerified || !staffPromptRequired() ? action() : setStaffAction(() => action)
  useEffect(() => {
    // Staff shortcuts: Ctrl+Alt+S hides/shows the staff buttons (display only); Ctrl+Alt+K
    // turns the on-screen keyboard off/on (for example while testing with a physical keyboard).
    const onKey = (event: KeyboardEvent) => {
      const shortcut = matchShortcut(event)
      if (!shortcut) return
      event.preventDefault()
      if (shortcut === 'settings') setSettingsVisible((visible) => !visible)
      else setKeyboardEnabled((enabled) => !enabled)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  useEffect(() => saveShown('keyboard', keyboardEnabled), [keyboardEnabled])
  const [submitting, setSubmitting] = useState(false)
  const [success, setSuccess] = useState<Order | null>(null)
  // The gift pop-up after a paid order, and the orders it has been opened for (once each).
  const [giftShown, setGiftShown] = useState<{ gift: Gift; orderId: string } | null>(null)
  const revealed = useRef(new Set<string>())
  // Thanh toán's method tap: placed only at the total shown (checkout steps, option 1b).
  const [methodTap, setMethodTap] = useState<MethodTap>(initialMethodTap)
  // An order of this guest was confirmed paid: the Hoàn tất step can be opened.
  const [doneSeen, setDoneSeen] = useState(false)
  // Thanh toán shows one thing at a time: the ways to pay, or an earlier unpaid order's QR.
  const [showEarlierQr, setShowEarlierQr] = useState(false)
  const [error, setError] = useState('')
  const [voucherEntryOpen, setVoucherEntryOpen] = useState(false)
  const [showScrollTop, setShowScrollTop] = useState(false)
  const menuScroll = useRef<HTMLDivElement>(null)
  const lastActivity = useRef(0)
  const guestInteracted = useRef(false)
  const submitLock = useRef(false)
  const checkoutAttempt = useRef<{ signature: string; id: string } | null>(null)
  const tableRequest = useRef(0)
  const voice = useKioskVoice((event) => {
    if (event.type === 'session' || event.type === 'ended' || event.type.startsWith('face_id_'))
      setFaceId((state) => faceIdOnEvent(state, event))
    if (event.type === 'session' || event.type === 'ended') {
      clearGuestState()
      if (event.type === 'session' && event.session_token) {
        setToken(event.session_token)
        localDispatch({
          type: 'hydrate',
          state: {
            cart: event.cart || [],
            fulfillment: event.fulfillment || '',
            tableLabel: event.tableLabel || '',
            orderNote: ('orderNote' in event && event.orderNote) || '',
            quote: event.quote || null,
            revision: event.revision || 0,
            member: event.member ?? null,
            pointsUsed: event.pointsUsed || 0,
            paymentMethod: event.paymentMethod || 'vietqr',
            voucher: event.voucher ?? null,
            payableVnd: event.payableVnd ?? null,
            voucherEntry: event.voucherEntry === true,
            memberScan: event.memberScan === true,
            memberDialog: event.memberDialog === true,
            qrCamera: event.qrCamera === true,
            memberQrReady: event.memberQrReady === true,
            voucherDialog: event.voucherDialog === true,
            voucherChecking: event.voucherChecking === true,
          },
          newGuest: true,
        })
        setLoading(false)
      } else {
        setToken('')
        setLoading(true)
        setBootRevision((value) => value + 1)
      }
    } else if (event.type === 'state') {
      // Trend opened the Tích điểm dialog (kiosk_scan): the cart holds it, so show the cart.
      if (
        memberDialogOpened(stateRef.current.memberDialog, event.memberDialog === true) &&
        !submitLock.current
      )
        showView('cart')
      localDispatch({
        type: 'hydrate',
        state: {
          cart: event.cart || [],
          fulfillment: event.fulfillment || '',
          tableLabel: event.tableLabel || '',
          orderNote: ('orderNote' in event && event.orderNote) || '',
          quote: event.quote || null,
          revision: event.revision || 0,
          member: event.member ?? null,
          pointsUsed: event.pointsUsed || 0,
          paymentMethod: event.paymentMethod || 'vietqr',
          voucher: event.voucher ?? null,
          payableVnd: event.payableVnd ?? null,
          voucherEntry: event.voucherEntry === true,
          memberScan: event.memberScan === true,
          memberDialog: event.memberDialog === true,
          qrCamera: event.qrCamera === true,
          memberQrReady: event.memberQrReady === true,
          voucherDialog: event.voucherDialog === true,
          voucherChecking: event.voucherChecking === true,
        } as KioskState,
      })
    } else if (event.type === 'view') {
      if (event.view === 'menu') {
        setCategory('all')
        setQuery(event.query || '')
        setVoiceMenuIds(event.item_ids ?? null)
      }
      const cartLines = stateRef.current.cart.reduce((sum, line) => sum + line.quantity, 0)
      if (event.view === 'progress' && event.order_id) {
        // The paid notice names its order: it is paid, and Hoàn tất can open, even when the
        // guest stays on a new cart (final review I2, I3).
        const paidId = event.order_id
        setDoneSeen(true)
        setSuccess((shown) => markPaid(shown, paidId))
        void revealGift(paidId)
      }
      if (
        ['menu', 'cart', 'payment', 'progress'].includes(event.view || '') &&
        acceptsView(event.view || '', { orderId: event.order_id, cartCount: cartLines })
      ) {
        showView(event.view as NavigationAction)
        // The voucher scan dialog lives in the cart: leaving it closes the scan (review M3).
        if (leavesVoucherScan(event.view || '', stateRef.current.voucherDialog))
          void voice.action({ type: 'voucher_scan', value: false }).catch(() => {})
      }
    } else if (event.type === 'action' && event.name === 'voucher_entry') {
      // The host opened the code entry (the guest spoke of a voucher): show the cart with it.
      if (!submitLock.current) {
        setVoucherEntryOpen(true)
        showView('cart')
      }
    } else if (event.type === 'qr_hint') {
      // The camera read a QR the kiosk could not use: say why, in words the guest can act on.
      const hint = QR_HINTS[event.code ?? '']
      if (hint) setError(hint)
    } else if (event.type === 'qr_preview') {
      // The picture goes to the preview store, not to state: ten a second must not render the page.
      if (event.jpeg) publishPreview(event.jpeg)
    } else if (event.type === 'qr_read') {
      publishRead()
    } else if (event.type === 'checkout') {
      submitLock.current = event.pending === true
      setSubmitting(event.pending === true)
      if (event.pending) {
        setError('')
        setSelected(null)
        navigate('payment')
      } else if (event.error) {
        setError(new ApiError(event.error).message)
        navigate('cart')
      }
    } else if (event.type === 'order' && event.order) {
      checkoutAttempt.current = null
      setSuccess(event.order)
    }
  }, token)
  function dispatch(action: Action) {
    // Stopping the camera scan still goes out while an order is placed: the keypad closes then.
    if (submitLock.current && action.type !== 'member_scan') return
    if (action.type === 'table') tableRequest.current += 1
    if (
      voice.isActive() &&
      [
        'add',
        'quantity',
        'remove',
        'line_note',
        'order_note',
        'fulfillment',
        'table',
        'clear',
        'member_phone',
        'member_forget',
        'member_scan',
        'xu_shop_qr',
        'points',
        'pay_method',
        'voucher_code',
        'voucher_off',
        'voucher_on',
        'voucher_choose',
        'voucher_scan',
      ].includes(action.type)
    ) {
      void voice
        .action(action)
        .then((reply) => {
          // The reply to a typed number says only whether the member exists, never the number.
          if (action.type === 'member_phone' && (reply as { found?: boolean })?.found === false)
            setError('Chưa thấy số này trong danh sách thành viên. Bạn kiểm tra lại số nhé.')
        })
        .catch((error) => setError(errorText(error)))
    } else localDispatch(action)
  }
  // The topbar's two shortcuts (owner 2026-12-03). Their popups live in the cart.
  function tapVoucher() {
    const tap = voucherTap(state)
    if (tap === 'scan') {
      showView('cart')
      dispatch({ type: 'voucher_scan', value: true })
    } else if (tap === 'field') {
      setVoucherEntryOpen(true)
      showView('cart')
    } else setError(new ApiError(tap).message)
  }
  function tapMember() {
    // The host opens ĐĂNG NHẬP and the cart is shown with it; a member's account is in the cart.
    if (state.member) showView('cart')
    else dispatch({ type: 'member_scan', value: true })
  }
  async function selectFulfillment(value: Fulfillment) {
    if (submitLock.current) return
    const request = ++tableRequest.current
    const captured = epoch.current
    const current = stateRef.current
    setError('')
    dispatch({ type: 'fulfillment', value })
    if (!merchantConnected || value !== 'at_table') return
    setTablesLoading(true)
    try {
      const live = await api.tables()
      if (captured !== epoch.current || request !== tableRequest.current) return
      setTables(live.tables)
      const currentTable = live.tables.find(
        (table) => table.available && table.name === current.tableLabel,
      )
      if (voice.isActive()) return
      if (!currentTable && live.first_available) {
        localDispatch({ type: 'table', value: live.first_available.name })
      } else if (!currentTable) {
        localDispatch({ type: 'table', value: '' })
        throw new ApiError('no_available_tables')
      }
    } catch (error) {
      if (captured === epoch.current && request === tableRequest.current) setError(errorText(error))
    } finally {
      if (captured === epoch.current && request === tableRequest.current) setTablesLoading(false)
    }
  }
  useEffect(() => {
    const captured = epoch.current
    let active = true
    void Promise.all([
      api.session(),
      api.menu(),
      fetch('/menu-images.json')
        .then((response) => (response.ok ? response.json() : {}))
        .catch(() => ({})),
    ])
      .then(([session, menu, imageMap]) => {
        if (active && captured === epoch.current) {
          setToken(session.session_token)
          setItems(menu.items)
          setCatalogs(menu.categories ?? [])
          setMerchantConnected(menu.merchant_connected)
          setImages(imageMap)
          lastActivity.current = Date.now()
          setLoading(false)
        }
      })
      .catch((error) => {
        if (active) {
          setBootError(errorText(error))
          setLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [bootRevision])
  function clearGuestState() {
    resetPreview()
    epoch.current += 1
    setGeneration(epoch.current)
    setBootError('')
    localDispatch({ type: 'reset' })
    setSelected(null)
    navigate('reset')
    setSubmitting(false)
    submitLock.current = false
    checkoutAttempt.current = null
    setSuccess(null)
    setGiftShown(null)
    revealed.current.clear()
    setMethodTap(initialMethodTap)
    setDoneSeen(false)
    setShowEarlierQr(false)
    setError('')
    setVoucherEntryOpen(false)
    setQuery('')
    setVoiceMenuIds(null)
    setCategory('all')
    setShowScrollTop(false)
    menuScroll.current?.scrollTo({ top: 0, behavior: 'instant' })
    guestInteracted.current = false
    lastActivity.current = Date.now()
  }
  // A paid order with a gift opens the gift pop-up, once per order, and never over a new cart.
  // The page's own copy of the order carries the gift; the host's list is read only when the page
  // does not hold that order.
  async function revealGift(orderId: string) {
    if (revealed.current.has(orderId)) return
    // Claimed at once: the paid notice and the payment screen both report the same payment, and an
    // order paid over a new cart does not open the pop-up later, when the cart is empty again.
    revealed.current.add(orderId)
    if (stateRef.current.cart.length > 0) return
    const captured = epoch.current
    let gift = pickGiftOrder(orderId, success, [])
    const asksHost = !gift && needsGiftFetch(orderId, success)
    if (asksHost) {
      try {
        gift = pickGiftOrder(orderId, success, (await api.progress(token)).orders)
      } catch {
        // No gift is no pop-up: the order is paid and the guest is not held up.
      }
    }
    // A new guest, or a new cart, since the question was asked: the pop-up is not theirs.
    if (captured !== epoch.current || stateRef.current.cart.length > 0) return
    if (gift) setGiftShown({ gift, orderId })
    else if (asksHost) revealed.current.delete(orderId) // the read failed or came late: try again
  }
  function resetGuest() {
    if (submitLock.current) return
    if (voice.isActive()) {
      voice.end()
      return
    }
    clearGuestState()
    setLoading(true)
    setToken('')
    setBootRevision((value) => value + 1)
  }
  // Staff-tuned idle time (Settings → Kiosk); read again for every new guest.
  const idleSeconds = useRef(DEFAULT_IDLE_SECONDS)
  useEffect(() => {
    let active = true
    api
      .kioskTiming()
      .then((timing) => {
        if (active) idleSeconds.current = timing.values.idle_seconds
      })
      .catch(() => {
        // Keep the previous value; the server still ends idle voice sessions itself.
      })
    return () => {
      active = false
    }
  }, [bootRevision])
  const idleActions = useRef({
    activity: voice.activity,
    active: voice.isActive,
    reset: resetGuest,
  })
  useLayoutEffect(() => {
    idleActions.current = { activity: voice.activity, active: voice.isActive, reset: resetGuest }
  })
  useEffect(() => {
    const activity = () => {
      guestInteracted.current = true
      lastActivity.current = Date.now()
      idleActions.current.activity()
    }
    window.addEventListener('pointerdown', activity)
    window.addEventListener('keydown', activity)
    window.addEventListener('wheel', activity, { passive: true })
    const timer = window.setInterval(() => {
      if (
        !guestInteracted.current ||
        loading ||
        submitLock.current ||
        idleActions.current.active()
      ) {
        lastActivity.current = Date.now()
        return
      }
      const elapsed = Date.now() - lastActivity.current
      // No on-screen countdown. In a voice session the server has Trend ask a quiet guest
      // instead; without a voice session nobody can ask, so the screen resets for the next guest.
      if (elapsed >= idleSeconds.current * 1000) idleActions.current.reset()
    }, 1000)
    return () => {
      clearInterval(timer)
      window.removeEventListener('pointerdown', activity)
      window.removeEventListener('keydown', activity)
      window.removeEventListener('wheel', activity)
    }
  }, [loading])
  function add(
    item: MenuItem,
    quantity = 1,
    options: Options = Object.fromEntries(
      Object.entries(item.options).map(([key, values]) => [key, values[0]]),
    ),
  ) {
    const next = reducer(stateRef.current, { type: 'add', item, quantity, options })
    if (next === stateRef.current) {
      setError('Mỗi yêu cầu tối đa 20 dòng và 100 món. Bạn giảm số lượng nhé.')
      return
    }
    setError('')
    dispatch({ type: 'add', item, quantity, options })
  }
  // No way to serve the drinks yet: say so and focus the control that is missing.
  function fulfillmentMissing(snapshot = stateRef.current) {
    if (snapshot.fulfillment && (snapshot.fulfillment !== 'at_table' || snapshot.tableLabel.trim()))
      return false
    setError(
      snapshot.fulfillment === 'at_table'
        ? 'Bạn nhập số bàn để phục vụ đúng chỗ nhé.'
        : 'Bạn chọn dùng tại quán hoặc mang đi trước nhé.',
    )
    showView('cart')
    requestAnimationFrame(() =>
      document
        .getElementById(snapshot.fulfillment === 'at_table' ? 'table-label' : 'fulfillment')
        ?.focus(),
    )
    return true
  }
  // "Đặt lại đơn": the order's drinks still on the menu go back in the cart (owner 2026-11-28).
  function reorder(order: Order) {
    const { lines, missing } = reorderLines(order, items)
    for (const line of lines) add(line.item, line.quantity, line.options)
    showView('cart')
    if (missing.length)
      setError(
        `${t('Món này không còn bán')}: ${missing.join(', ')}. ${t('Các món khác đã vào giỏ.')}`,
      )
  }
  async function checkout(snapshot = stateRef.current) {
    if (submitLock.current || !token || !snapshot.cart.length) return
    if (fulfillmentMissing(snapshot)) return
    submitLock.current = true
    setSubmitting(true)
    setSelected(null)
    navigate('payment')
    setError('')
    const captured = epoch.current
    const payload = {
      lines: [...snapshot.cart]
        .sort((a, b) => a.key.localeCompare(b.key))
        .map((line) => ({
          item_id: line.item.id,
          quantity: line.quantity,
          options: Object.fromEntries(
            Object.entries(line.options).sort(([a], [b]) => a.localeCompare(b)),
          ),
          note: (line.note || '').trim(),
        })),
      fulfillment: snapshot.fulfillment,
      table_label: snapshot.fulfillment === 'at_table' ? snapshot.tableLabel.trim() : null,
      order_note: snapshot.orderNote.trim(),
    }
    const signature = JSON.stringify(payload)
    if (!checkoutAttempt.current || checkoutAttempt.current.signature !== signature) {
      checkoutAttempt.current = { signature, id: crypto.randomUUID() }
    }
    try {
      if (voice.isActive()) {
        await voice.command({ type: 'checkout' })
      } else {
        const order = await api.checkout(token, {
          checkout_id: checkoutAttempt.current.id,
          ...payload,
        })
        if (captured === epoch.current) {
          checkoutAttempt.current = null
          setSuccess(order)
          localDispatch({ type: 'clear' })
        }
      }
    } catch (error) {
      if (captured === epoch.current) {
        setError(errorText(error))
        navigate('cart')
        if (
          error instanceof ApiError &&
          [
            'catalog_changed',
            'quote_expired',
            'stale_catalog',
            'sold_out',
            'invalid_options',
            'fulfillment_required',
            'table_required',
            'item_not_found',
            'invalid_lines',
            'invalid_quantity',
            'quantity_limit',
          ].includes(error.code)
        )
          checkoutAttempt.current = null
      }
    } finally {
      if (captured === epoch.current) {
        submitLock.current = false
        setSubmitting(false)
      }
    }
  }
  // Thanh toán (KFC style): selecting a way to pay sets it on the host; only Đặt đơn places.
  function chooseMethod(method: PaymentMethod) {
    const select = selectMethod(methodTap, {
      method,
      current: state.paymentMethod,
      shownTotal: state.payableVnd ?? cartTotal,
      voucherTitle: appliedVoucher(state),
    })
    if (select.effect === 'none') return
    setMethodTap(select.next)
    void voice.action({ type: 'pay_method', value: method }).catch((error) => {
      setError(errorText(error))
      setMethodTap(initialMethodTap)
    })
  }
  useEffect(() => {
    const arrived = hostStateArrived(methodTap, {
      paymentMethod: state.paymentMethod,
      payableVnd: state.payableVnd,
      voucherTitle: appliedVoucher(state),
    })
    if (arrived.next !== methodTap) setMethodTap(arrived.next)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [methodTap, state.paymentMethod, state.payableVnd, state.voucher])
  useEffect(() => {
    // A new order: any method question is over. It shows itself (a local-queue order on Hoàn
    // tất), never while the guest builds the next cart; a re-sent order stays where it is.
    setMethodTap(initialMethodTap)
    setShowEarlierQr(false)
    if (!success) return
    const view = successView(success, state.cart.length)
    if (!view) return
    navigate(view)
    const panel = document.getElementById('checkout-panel')
    if (panel) panel.scrollTop = 0
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [success?.id])
  const menuResults = voiceMenuIds
    ? items.filter((item) => voiceMenuIds.includes(item.id))
    : filterMenu(items, query)
  const orderedCatalogs = useMemo(() => {
    const list = [...catalogs]
    // Swap 'món trà' and 'món ăn' if needed
    const teaIdx = list.findIndex((c) => c.name.trim().toLowerCase() === 'món trà')
    const foodIdx = list.findIndex((c) => c.name.trim().toLowerCase() === 'món ăn')
    if (teaIdx !== -1 && foodIdx !== -1 && teaIdx > foodIdx) {
      const temp = list[foodIdx]
      list[foodIdx] = list[teaIdx]
      list[teaIdx] = temp
    }

    // Move 'nước giải khát' replace 'món bánh'
    const drinkIdx = list.findIndex((c) => c.name.trim().toLowerCase() === 'nước giải khát')
    const cakeIdx = list.findIndex((c) => c.name.trim().toLowerCase() === 'món bánh')
    if (drinkIdx !== -1 && cakeIdx !== -1 && drinkIdx < cakeIdx) {
      const temp = list[drinkIdx]
      list[drinkIdx] = list[cakeIdx]
      list[cakeIdx] = temp
    }

    // Rule: categories with items come first; empty categories (0 items) must never be above non-empty categories
    const hasItems = (cat: MenuCategory) =>
      items.some(
        (item) =>
          item.category_id === cat.id ||
          item.category.trim().toLowerCase() === cat.name.trim().toLowerCase(),
      )

    const nonEmpty = list.filter((c) => hasItems(c))
    const empty = list.filter((c) => !hasItems(c))
    return [...nonEmpty, ...empty]
  }, [catalogs, items])
  const categories = [
    { key: 'all', label: t('Tất cả'), icon: allCategory },
    { key: '__top_sell__', label: t('Bán chạy'), icon: bestSellerCategory },
    { key: '__new_product__', label: t('Món mới'), icon: newCategory },
    ...orderedCatalogs.map(({ id, name }) => ({
      key: id,
      label: name.charAt(0).toLocaleUpperCase('vi') + name.slice(1),
      icon: categoryIcons[name.trim().toLocaleLowerCase('vi')] || allCategory,
    })),
  ]
  const visible = menuResults.filter((item) => {
    if (category === 'all') return true
    if (category === '__top_sell__') return item.is_top_sell === true
    if (category === '__new_product__') return item.is_new === true
    return (item.category_id || item.category.trim()) === category
  })
  // "All" shows the menu in parts, one heading per category in the rail's order; a chosen
  // category (or Best sellers / New) is one grid under its own title.
  const sections = (() => {
    if (category !== 'all') return [{ key: category, label: '', items: visible }]
    const groups = new Map<string, MenuItem[]>()
    for (const item of visible) {
      const key = item.category_id || item.category.trim()
      groups.set(key, [...(groups.get(key) ?? []), item])
    }
    const known = orderedCatalogs
      .filter(({ id }) => groups.has(id))
      .map(({ id, name }) => ({
        key: id,
        label: name.charAt(0).toLocaleUpperCase('vi') + name.slice(1),
        items: groups.get(id) ?? [],
      }))
    const knownKeys = new Set(known.map((section) => section.key))
    const rest = [...groups]
      .filter(([key]) => !knownKeys.has(key))
      .map(([key, list]) => ({ key, label: list[0].category.trim(), items: list }))
    return [...known, ...rest]
  })()
  const cart = (
    <Cart
      key={generation}
      state={state}
      dispatch={dispatch}
      images={images}
      submitting={submitting}
      onFulfillment={selectFulfillment}
      tables={tables}
      tablesLoading={tablesLoading}
      merchantConnected={merchantConnected}
      tablePickerVisible={settingsVisible}
      loyalty={voice.active}
      voucherEntryOpen={voucherEntryOpen}
      onVoucherEntry={setVoucherEntryOpen}
    />
  )
  const cartCount = state.cart.reduce((count, line) => count + line.quantity, 0)
  const cartTotal = state.cart.reduce(
    (total, line) => total + line.quantity * line.item.price_vnd,
    0,
  )
  const cartReady =
    cartCount > 0 &&
    Boolean(state.fulfillment) &&
    (state.fulfillment !== 'at_table' || Boolean(state.tableLabel.trim()))
  // An earlier order still waiting for payment while the guest builds the next cart.
  const earlierUnpaid = success?.merchant && !isDoneOrder(success) ? success : null
  const dock = dockAction({ voiceActive: voice.active, cartCount, cartReady, success })
  const steps = stepStatus({
    view: navigation.view,
    // Without voice there is no method to choose: "Đến thanh toán" places VietQR at once.
    cartReady: cartReady && voice.active,
    // A placed order waits for payment, unless the guest is already building the next one.
    awaitingPayment:
      cartCount === 0 && success !== null && Boolean(success.merchant) && !isDoneOrder(success),
    hasDone: doneSeen || (success !== null && isDoneOrder(success)),
  })
  const assistantIdle = voice.enabled && voice.armed && !voice.active
  if ((loading || bootError) && !assistantIdle)
    return (
      <main className="boot-screen">
        <img src={brandLogo} alt="Trend Coffee" className="boot-brand-logo" draggable={false} />
        <h1>{loading ? t('Trend đang chuẩn bị thực đơn…') : t('Chưa kết nối được với Trend')}</h1>
        <p>{t(bootError) || t('Một chút cà phê, một ngày thật vui.')}</p>
        {bootError && (
          <Button className="primary-action" onClick={resetGuest}>
            {t('Thử kết nối lại')}
          </Button>
        )}
      </main>
    )
  return (
    <div
      className={
        'simple-kiosk' +
        (voice.enabled ? ' avatar-kiosk' : '') +
        (assistantIdle ? ' assistant-idle' : '') +
        (success ? ' checkout-open' : '') +
        (submitting ? ' checkout-pending' : '') +
        (navigation.open ? ' sidebar-open' : ' sidebar-closed')
      }
      data-character={character}
    >
      {!assistantIdle && (
        <header className="topbar" inert={submitting}>
          <a
            href="/"
            className="brand brand-noel"
            aria-label={t('Trend Coffee, trang thực đơn')}
            onClick={(event) => {
              event.preventDefault()
              showView('menu')
              setCategory('all')
              setQuery('')
              setVoiceMenuIds(null)
              scrollMenuToTop()
            }}
          >
            <img src={brandLogo} alt="Trend Coffee" className="brand-logo-img" draggable={false} />
          </a>
          <div className="header-actions">
            {settingsVisible && <SettingsDialog voice={voice} staffOnly={staffOnly} />}
            <FaceIdMember
              name={faceId.recognized}
              onForget={() => {
                voice.command({ type: 'face_id_forget' }).catch(() => {})
              }}
            />
            {/* Member and voucher live on the kiosk host: only in a voice session. */}
            {voice.active && (
              <HeaderShortcuts
                member={state.member !== null}
                disabled={submitting}
                onVoucher={tapVoucher}
                onMember={tapMember}
              />
            )}
            <Button
              variant="ghost"
              className="navigation-toggle header-cart"
              size="icon"
              aria-label={t('Xem giỏ hàng')}
              aria-controls="checkout-panel"
              onClick={() => showView('cart')}
            >
              <span className="checkout-dock-bag cart-bucket">
                <img src={cartBucket} alt="" draggable={false} />
                <span className="checkout-dock-count">{cartCount}</span>
              </span>
            </Button>
            <Button
              ref={navigationButton}
              variant="ghost"
              className="navigation-toggle"
              size="icon"
              aria-label={t('Mở hoặc đóng thanh bên')}
              aria-controls="checkout-panel"
              aria-expanded={navigation.open}
              onClick={() => navigate('toggle')}
            >
              <Menu />
            </Button>
          </div>
        </header>
      )}
      <div className="kiosk-layout">
        {voice.enabled && (
          <AvatarAssistant
            voice={voice}
            token={token}
            controlsVisible={settingsVisible}
            staffOnly={staffOnly}
          />
        )}
        <div
          className="menu-workspace"
          inert={submitting}
          hidden={assistantIdle}
          ref={menuScroll}
          onScroll={(event) => setShowScrollTop(event.currentTarget.scrollTop > 200)}
        >
          <nav className="category-rail" aria-label={t('Danh mục thực đơn')}>
            <div className="category-list">
              {categories.map(({ key, label, icon }) => (
                <button
                  key={key}
                  className={'category-button ' + (category === key ? 'active' : '')}
                  aria-pressed={category === key}
                  onClick={() => {
                    setCategory(key)
                    setQuery('')
                    setVoiceMenuIds(null)
                    scrollMenuToTop()
                  }}
                >
                  <span className="category-icon">
                    <img src={icon} alt="" draggable={false} />
                  </span>
                  <span>{label}</span>
                </button>
              ))}
            </div>
          </nav>
          <main className="menu-main">
            <section aria-labelledby="menu-heading" className="menu-section">
              <MemberGreeting member={state.member} />
              <div className="menu-toolbar">
                <div>
                  <h2 id="menu-heading">
                    {category === 'all'
                      ? t('Thực đơn')
                      : categories.find((item) => item.key === category)?.label}
                  </h2>
                </div>
                <div className="search-control">
                  <Search />
                  <label htmlFor="menu-search" className="sr-only">
                    {t('Tìm món')}
                  </label>
                  <Input
                    id="menu-search"
                    placeholder={t('Tìm món…')}
                    value={query}
                    autoComplete="off"
                    autoCorrect="off"
                    autoCapitalize="off"
                    spellCheck={false}
                    onChange={(event) => {
                      setQuery(event.target.value)
                      setVoiceMenuIds(null)
                    }}
                  />
                  {query && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="search-clear-btn"
                      aria-label={t('Xóa tìm kiếm')}
                      onClick={() => {
                        setQuery('')
                        setVoiceMenuIds(null)
                      }}
                    >
                      <X />
                    </Button>
                  )}
                </div>
              </div>
              {error && !navigation.open && (
                <div className="global-error no-results-banner" role="alert">
                  <div className="global-error-body">
                    <AlertCircle className="no-results-icon" aria-hidden="true" />
                    <span className="no-results-title">{t(error)}</span>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t('Đóng thông báo')}
                    onClick={() => setError('')}
                  >
                    <X />
                  </Button>
                </div>
              )}
              {selected && !assistantIdle && (
                <ProductPanel
                  key={selected.id}
                  item={selected}
                  locked={submitting}
                  images={images}
                  onClose={() => setSelected(null)}
                  onAdd={add}
                />
              )}
              {visible.length === 0 ? (
                <div className="no-results" role="status">
                  <div className="no-results-banner">
                    <AlertCircle className="no-results-icon" aria-hidden="true" />
                    <span className="no-results-title">{t('Chưa tìm thấy món này')}</span>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    className="no-results-btn"
                    onClick={() => {
                      setQuery('')
                      setVoiceMenuIds(null)
                      setCategory('all')
                      scrollMenuToTop()
                    }}
                  >
                    {t('Xem tất cả món')}
                  </Button>
                </div>
              ) : (
                sections.map((section, sectionIndex) => {
                  const offset = sections
                    .slice(0, sectionIndex)
                    .reduce((total, previous) => total + previous.items.length, 0)
                  return (
                    <section
                      key={section.key}
                      className={'menu-category' + (category === 'all' ? ' is-compact' : '')}
                    >
                      {section.label && <h3 className="menu-category-heading">{section.label}</h3>}
                      <div className="product-grid">
                        {section.items.map((item, position) => {
                          const index = offset + position
                          return (
                            <article
                              className={
                                'product-card' +
                                (item.stale || item.availability === 'sold_out'
                                  ? ' is-unavailable'
                                  : '')
                              }
                              key={item.id}
                              onClick={() => {
                                if (!item.stale && item.availability !== 'sold_out') {
                                  setSelected(item)
                                }
                              }}
                            >
                              <button
                                type="button"
                                className="product-photo"
                                aria-label={t('Xem') + ' ' + item.name}
                                disabled={submitting}
                                onClick={(event) => {
                                  event.stopPropagation()
                                  setSelected(item)
                                }}
                              >
                                <ProductImage item={item} images={images} eager={index < 3} />
                              </button>
                              <div className="product-card-body">
                                <button
                                  type="button"
                                  className="product-name"
                                  onClick={(event) => {
                                    event.stopPropagation()
                                    setSelected(item)
                                  }}
                                >
                                  {item.name}
                                </button>
                                {item.variant_name && item.variant_name !== 'tiêu chuẩn' && (
                                  <p className="product-variant">{item.variant_name}</p>
                                )}
                                <div className="product-price">
                                  <strong>{money(item.price_vnd)}</strong>
                                </div>
                                {(item.stale || item.availability === 'sold_out') && (
                                  <small className="unavailable">
                                    {item.stale ? t('Cần cập nhật thực đơn') : t('Tạm hết món')}
                                  </small>
                                )}
                              </div>
                            </article>
                          )
                        })}
                      </div>
                    </section>
                  )
                })
              )}
            </section>
          </main>
        </div>
        {navigation.open && !assistantIdle && (
          <button
            className="sidebar-backdrop"
            aria-label={t('Đóng thanh bên')}
            disabled={submitting}
            onClick={closeSidebar}
          />
        )}
        {navigation.open && !assistantIdle && !submitting && (
          <div
            className="sidebar-resize"
            style={{ right: sidebarWidth }}
            role="separator"
            aria-label={t('Thay đổi độ rộng thanh bên')}
            aria-orientation="vertical"
            aria-valuemin={minSidebarWidth}
            aria-valuemax={maxSidebarWidth}
            aria-valuenow={sidebarWidth}
            tabIndex={0}
            onPointerDown={(event) => {
              event.currentTarget.setPointerCapture(event.pointerId)
              event.preventDefault()
            }}
            onPointerMove={(event) => {
              if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                resizeSidebar(viewportWidth - event.clientX)
              }
            }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
                event.preventDefault()
                resizeSidebar(sidebarWidth + (event.key === 'ArrowLeft' ? 20 : -20))
              }
            }}
          />
        )}
        <aside
          ref={sidebar}
          tabIndex={-1}
          id="checkout-panel"
          className="cart-sidebar navigation-sidebar"
          style={{ width: sidebarWidth }}
          aria-label={t('Giỏ hàng và thanh toán')}
          aria-busy={submitting}
          hidden={assistantIdle || !navigation.open}
        >
          {submitting ? (
            <CheckoutProcessing />
          ) : (
            <>
              <header className="sidebar-heading">
                <img className="sidebar-logo" src="/logo-trend.png" alt="Trend Coffee" />
                <Button
                  variant="ghost"
                  size="icon"
                  className="navigation-toggle"
                  aria-label={t('Đóng thanh bên')}
                  onClick={closeSidebar}
                >
                  <X />
                </Button>
              </header>
              <nav className="sidebar-navigation" aria-label={t('Điều hướng kiosk')}>
                {(
                  [
                    ['cart', ShoppingCart],
                    ['payment', QrCode],
                    ['progress', ClipboardCheck],
                  ] as const
                ).map(([view, Icon]) => (
                  <Button
                    key={view}
                    variant="ghost"
                    className={'sidebar-step' + (steps[view].done ? ' sidebar-step-done' : '')}
                    aria-current={steps[view].current ? 'step' : undefined}
                    disabled={!steps[view].enabled}
                    onClick={() => showView(view)}
                  >
                    <span className="sidebar-step-icon">
                      {steps[view].done ? (
                        <Check aria-hidden="true" />
                      ) : (
                        <Icon aria-hidden="true" />
                      )}
                    </span>
                    <span className="sidebar-step-label">{t(STEP_LABELS[view])}</span>
                  </Button>
                ))}
              </nav>
              {error && (
                <div className="global-error no-results-banner" role="alert">
                  <div className="global-error-body">
                    <AlertCircle className="no-results-icon" aria-hidden="true" />
                    <span className="no-results-title">{t(error)}</span>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t('Đóng thông báo')}
                    onClick={() => setError('')}
                  >
                    <X />
                  </Button>
                </div>
              )}
              {navigation.view === 'cart' && cart}
              {navigation.view === 'payment' &&
                (voice.active && cartCount > 0 ? (
                  earlierUnpaid && showEarlierQr ? (
                    <section className="pay-step-earlier" aria-labelledby="pay-step-earlier-title">
                      <header className="pay-step-header">
                        <h2 id="pay-step-earlier-title">
                          {earlierUnpaid.vibrating_card
                            ? `${t('Đơn số')} ${earlierUnpaid.vibrating_card}`
                            : t('Đơn trước')}
                        </h2>
                        <Button
                          type="button"
                          variant="outline"
                          className="pay-step-back-cart"
                          onClick={() => setShowEarlierQr(false)}
                        >
                          {t('Quay lại')}
                        </Button>
                      </header>
                      <PaymentQr
                        key={token + earlierUnpaid.id}
                        token={token}
                        orderId={earlierUnpaid.id}
                        merchantOrderId={earlierUnpaid.merchant?.order_slug}
                        initialPayment={earlierUnpaid.payment}
                        card={earlierUnpaid.vibrating_card}
                        fulfillment={earlierUnpaid.fulfillment}
                        method={earlierUnpaid.payment_method}
                        merchantError={earlierUnpaid.merchant?.error}
                        onPaid={() => {
                          setDoneSeen(true)
                          setSuccess((shown) => markPaid(shown, earlierUnpaid.id))
                          void revealGift(earlierUnpaid.id)
                          setShowEarlierQr(false)
                        }}
                      />
                    </section>
                  ) : (
                    <PayMethodStep
                      totalVnd={state.payableVnd ?? cartTotal}
                      pointsUsed={state.pointsUsed}
                      method={methodTap.pending?.method ?? state.paymentMethod}
                      member={state.member !== null}
                      disabled={submitting}
                      sendDisabled={!canSend(methodTap)}
                      change={methodTap.change}
                      onSelect={chooseMethod}
                      onSend={() => {
                        setMethodTap(initialMethodTap)
                        void checkout()
                      }}
                      onBackToCart={() => showView('cart')}
                      earlier={
                        earlierUnpaid
                          ? {
                              card: earlierUnpaid.vibrating_card ?? null,
                              totalVnd: earlierUnpaid.total_vnd,
                            }
                          : null
                      }
                      onShowEarlier={() => setShowEarlierQr(true)}
                      onDropPoints={() => dispatch({ type: 'points', value: 0 })}
                    />
                  )
                ) : success?.merchant ? (
                  <PaymentQr
                    key={token + success.id}
                    token={token}
                    orderId={success.id}
                    merchantOrderId={success.merchant.order_slug}
                    initialPayment={success.payment}
                    variant="checkout"
                    card={success.vibrating_card}
                    fulfillment={success.fulfillment}
                    method={success.payment_method}
                    merchantError={success.merchant.error}
                    onSwitchToVietQr={
                      voice.active
                        ? () => dispatch({ type: 'pay_method', value: 'vietqr' })
                        : undefined
                    }
                    onShowShopQr={voice.active ? () => dispatch({ type: 'xu_shop_qr' }) : undefined}
                    onPaid={() => {
                      setDoneSeen(true)
                      setSuccess((shown) => markPaid(shown, success.id))
                      void revealGift(success.id)
                      showView('progress')
                    }}
                  />
                ) : (
                  token && <PaymentQr key={token} token={token} />
                ))}
              <ProgressPanel
                key={'progress-' + generation}
                open={progress}
                token={token}
                images={images}
                items={items}
                onReorder={reorder}
              />
            </>
          )}
        </aside>
      </div>
      {!assistantIdle && (
        <nav className="checkout-dock" aria-label={t('Giỏ hàng và thanh toán')} inert={submitting}>
          <div className="dock-order-preview">
            <button
              type="button"
              className="checkout-dock-summary"
              aria-label={t('Xem giỏ hàng')}
              onClick={() => showView('cart')}
            >
              <span className="checkout-dock-bag cart-bucket">
                <img src={cartBucket} alt="" draggable={false} />
                <span className="checkout-dock-count">{cartCount}</span>
              </span>
            </button>
            <div className="dock-products" aria-label={t('Món trong giỏ hàng')}>
              {state.cart.length === 0 ? (
                <span className="dock-empty">{t('Chưa có món trong giỏ.')}</span>
              ) : (
                state.cart.map((line) => (
                  <div className="dock-product" key={line.key}>
                    <button
                      type="button"
                      className="dock-product-view"
                      onClick={() => showView('cart')}
                      aria-label={t('Xem') + ' ' + line.item.name}
                    >
                      <span className="dock-product-image">
                        <ProductImage item={line.item} images={images} />
                      </span>
                      <span className="dock-product-name">{line.item.name}</span>
                      <span className="dock-product-quantity" aria-hidden="true">
                        {line.quantity}
                      </span>
                      <span className="sr-only">
                        {line.item.name} {line.quantity} × {money(line.item.price_vnd)}
                      </span>
                    </button>
                    <button
                      type="button"
                      className="dock-product-remove"
                      disabled={submitting}
                      aria-label={t('Bỏ món') + ' ' + line.item.name}
                      onClick={() => dispatch({ type: 'remove', key: line.key })}
                    >
                      <span aria-hidden="true">×</span>
                    </button>
                  </div>
                ))
              )}
            </div>
            <div className="dock-total">
              <span>{t('Tạm tính')}</span>
              <strong>{money(state.payableVnd ?? cartTotal)}</strong>
            </div>
          </div>
          <div className="dock-controls">
            {!success && (
              <Button
                type="button"
                variant="outline"
                className="checkout-dock-cancel"
                disabled={submitting}
                onClick={resetGuest}
              >
                {t('Hủy')}
              </Button>
            )}
            <Button
              type="button"
              className="checkout-dock-action"
              aria-label={cartCount ? t('Thanh toán') : undefined}
              disabled={submitting || (!cartCount && !success)}
              onClick={() => {
                if (dock === 'need_fulfillment') fulfillmentMissing()
                else if (dock === 'go_payment' || dock === 'show_payment') showView('payment')
                else if (dock === 'show_progress') showView('progress')
                else void checkout()
              }}
            >
              {cartCount
                ? t('Đến thanh toán')
                : dock === 'show_payment'
                  ? t('Xem thanh toán')
                  : t('Xem đơn')}
            </Button>
          </div>
        </nav>
      )}
      {showScrollTop && !assistantIdle && !navigation.open && (
        <button
          type="button"
          className="scroll-top"
          aria-label={t('Cuộn lên đầu trang')}
          onClick={() =>
            menuScroll.current?.scrollTo({
              top: 0,
              behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
                ? 'instant'
                : 'smooth',
            })
          }
        >
          <ChevronUp aria-hidden="true" />
        </button>
      )}
      {staffAction && (
        <StaffUnlock
          onUnlock={() => {
            setStaffVerified(true)
            setStaffAction(null)
            staffAction()
          }}
          onClose={() => setStaffAction(null)}
        />
      )}
      <FaceIdConsent
        open={faceId.open}
        name={faceId.name}
        busy={faceId.busy}
        error={faceId.error}
        onNameChange={(name) => setFaceId((state) => ({ ...state, name, error: '' }))}
        onAgree={() => {
          setFaceId((state) => ({ ...state, busy: true, error: '' }))
          voice
            .command({ type: 'face_id_consent', name: faceId.name })
            .catch((error: Error) =>
              setFaceId((state) => ({ ...state, busy: false, error: error.message })),
            )
        }}
        onDecline={() => setFaceId((state) => ({ ...state, open: false, error: '' }))}
      />
      {giftShown && (
        <GiftReveal
          key={giftShown.orderId}
          gift={giftShown.gift}
          onClose={() => setGiftShown(null)}
        />
      )}
      {keyboardEnabled && <VirtualKeyboard />}
    </div>
  )
}
