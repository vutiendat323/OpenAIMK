import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { CameraPreview } from './CameraPreview'
import { QrScanBody, QrScanDialog } from './QrScanDialog'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))
// The body keeps the typed digits in state: `hooks()` below stands in for React's own state.
const hookRuntime = vi.hoisted(() => ({
  current: null as null | Record<string, (...args: never[]) => unknown>,
}))
vi.mock('react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react')>()
  const pick =
    (name: 'useState' | 'useRef') =>
    (...args: unknown[]) =>
      hookRuntime.current
        ? (hookRuntime.current[name] as (...a: unknown[]) => unknown)(...args)
        : (actual[name] as (...a: unknown[]) => unknown)(...args)
  return { ...actual, useState: pick('useState'), useRef: pick('useRef') }
})
// A dialog renders its content in a portal, which a string render skips.
vi.mock('./ui/dialog', () => {
  const part = ({ children }: { children?: ReactNode }) => <div>{children}</div>
  return {
    Dialog: ({ open, children }: { open: boolean; children?: ReactNode }) =>
      open ? <div data-dialog>{children}</div> : null,
    DialogContent: ({
      className,
      overlayClassName,
      children,
    }: {
      className?: string
      overlayClassName?: string
      children?: ReactNode
    }) => (
      <div data-content className={className} data-overlay-class={overlayClassName}>
        {children}
      </div>
    ),
    DialogHeader: part,
    DialogTitle: part,
    DialogDescription: part,
  }
})

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

const base = {
  disabled: false,
  scanning: false,
  hasMember: false,
  onRescan: vi.fn(),
  onPhone: vi.fn(),
  onOpenChange: vi.fn(),
}
const dialog = (props: Partial<Parameters<typeof QrScanDialog>[0]> = {}) =>
  renderToString(<QrScanDialog open qrReady {...base} {...props} />)

// Owner 2026-11-28: one page like KFC's ĐĂNG NHẬP — scan, HOẶC, phone, Bỏ qua | Xác nhận.
describe('QrScanDialog', () => {
  it('shows ĐĂNG NHẬP with the scan, HOẶC and the phone on one page', () => {
    const html = dialog()
    expect(html).toContain('ĐĂNG NHẬP')
    expect(html).toContain('camera-preview')
    expect(html).toContain('Mở mã thành viên trong app Trend, đưa mã đến camera cách khoảng 20 cm.')
    expect(html).toContain('HOẶC')
    expect(html).toContain('Đăng nhập bằng số điện thoại')
    expect(html).toContain('data-key="1"')
    expect(html).toContain('Trở lại')
    expect(html).toContain('Xác nhận')
    expect(html).not.toContain('data-key="Xong"')
    expect(html).not.toContain('qr-scan-tab')
    expect(html).not.toContain('Camera tại kiosk chưa sẵn sàng')
    expect(html.indexOf('camera-preview')).toBeLessThan(html.indexOf('HOẶC'))
    expect(html.indexOf('HOẶC')).toBeLessThan(html.indexOf('data-key="1"'))
  })

  it('keeps the phone and says the camera is not ready when it is not', () => {
    const html = dialog({ qrReady: false })
    expect(html).toContain('Camera tại kiosk chưa sẵn sàng. Bạn nhập số điện thoại nhé.')
    expect(html).toContain('data-key="1"')
    expect(html).not.toContain('camera-preview')
    expect(html).not.toContain('HOẶC')
  })

  it('puts its content and overlay on their own classes, which sit above the cart sidebar', () => {
    const html = dialog()
    expect(html).toContain('class="qr-scan-dialog"')
    expect(html).toContain('data-overlay-class="qr-scan-overlay"')
  })

  it('renders nothing while closed', () => {
    expect(dialog({ open: false })).toBe('')
  })

  it('Xác nhận sends a full number and closes; it waits for ten digits', () => {
    const onPhone = vi.fn()
    const onOpenChange = vi.fn()
    const react = hooks()
    react.install([])
    let tree = QrScanBody({ ...base, qrReady: true, onPhone, onOpenChange })
    const redraw = () => {
      react.reset()
      tree = QrScanBody({ ...base, qrReady: true, onPhone, onOpenChange })
    }
    const press = (key: string) => {
      const [pad] = find(tree, (el) => 'onKey' in (el.props as object))
      ;(pad.props as { onKey: (k: string) => void }).onKey(key)
      redraw()
    }
    const confirm = () =>
      find(tree, hasClass('qr-scan-confirm'))[0].props as {
        disabled: boolean
        onClick: () => void
      }
    for (const digit of '091234567') press(digit)
    expect(confirm().disabled).toBe(true)
    press('8')
    expect(confirm().disabled).toBe(false)
    confirm().onClick()
    expect(onPhone.mock.calls).toEqual([['0912345678']])
    expect(onOpenChange.mock.calls).toEqual([[false]])
    react.uninstall()
  })

  it('Bỏ qua closes without sending', () => {
    const onPhone = vi.fn()
    const onOpenChange = vi.fn()
    const react = hooks()
    react.install([])
    const tree = QrScanBody({ ...base, qrReady: true, onPhone, onOpenChange })
    ;(find(tree, hasClass('qr-scan-skip'))[0].props as { onClick: () => void }).onClick()
    expect(onOpenChange.mock.calls).toEqual([[false]])
    expect(onPhone).not.toHaveBeenCalled()
    react.uninstall()
  })
})

const text = (node: ReactNode): string =>
  Array.isArray(node)
    ? node.map(text).join('')
    : isValidElement(node)
      ? text((node as ReactElement<{ children?: ReactNode }>).props.children)
      : typeof node === 'string'
        ? node
        : ''
const hasClass = (name: string) => (el: ReactElement) =>
  String((el.props as { className?: string }).className)
    .split(' ')
    .includes(name)

// One body, drawn again and again with new props as the page would, its hooks driven by hand.
function body() {
  const react = hooks()
  react.install([])
  return {
    draw(props: Partial<Parameters<typeof QrScanBody>[0]> = {}) {
      react.reset()
      return QrScanBody({ ...base, qrReady: true, ...props })
    },
    done: react.uninstall,
  }
}
describe('QrScanBody scan window', () => {
  it('shows the preview while the window is open or has not opened yet', () => {
    const view = body()
    for (const scanning of [false, true, true]) {
      const tree = view.draw({ scanning })
      expect(find(tree, (el) => el.type === CameraPreview)).toHaveLength(1)
      expect(find(tree, hasClass('qr-scan-expired'))).toHaveLength(0)
    }
    view.done()
  })

  it('says the time is over once the window closed with no member, and offers Quét lại', () => {
    const onRescan = vi.fn()
    const view = body()
    view.draw({ scanning: true, onRescan })
    const tree = view.draw({ scanning: false, onRescan })
    const [expired] = find(tree, hasClass('qr-scan-expired'))
    expect(text(expired)).toContain('Hết thời gian quét.')
    expect(find(tree, (el) => el.type === CameraPreview)).toHaveLength(0)
    const [again] = find(tree, hasClass('qr-scan-rescan'))
    expect(text(again)).toBe('Quét lại')
    ;(again.props as { onClick: () => void }).onClick()
    expect(onRescan).toHaveBeenCalledTimes(1)
    // The host reopened the window: the preview is back.
    const back = view.draw({ scanning: true, onRescan })
    expect(find(back, hasClass('qr-scan-expired'))).toHaveLength(0)
    expect(find(back, (el) => el.type === CameraPreview)).toHaveLength(1)
    view.done()
  })

  it('does not say the time is over when a member was attached', () => {
    const view = body()
    view.draw({ scanning: true })
    const tree = view.draw({ scanning: false, hasMember: true })
    expect(find(tree, hasClass('qr-scan-expired'))).toHaveLength(0)
    view.done()
  })

  it('does not offer Quét lại where the camera is not ready', () => {
    const view = body()
    view.draw({ scanning: true })
    const tree = view.draw({ scanning: false, qrReady: false })
    expect(find(tree, hasClass('qr-scan-rescan'))).toHaveLength(0)
    view.done()
  })

  it('disables Quét lại while the order is being placed', () => {
    const view = body()
    view.draw({ scanning: true })
    const tree = view.draw({ scanning: false, disabled: true })
    expect(
      (find(tree, hasClass('qr-scan-rescan'))[0].props as { disabled: boolean }).disabled,
    ).toBe(true)
    view.done()
  })
})

// useState and useRef for one component, driven by hand.
function hooks() {
  const state = { slots: [] as { value?: unknown; current?: unknown }[], index: 0 }
  return {
    install(slots: typeof state.slots) {
      state.slots = slots
      hookRuntime.current = {
        useState: (start: unknown) => {
          const at = state.index++
          const slot = (state.slots[at] ??= { value: start })
          return [
            slot.value,
            (next: unknown) => {
              slot.value =
                typeof next === 'function' ? (next as (v: unknown) => unknown)(slot.value) : next
            },
          ]
        },
        useRef: (start: unknown) => (state.slots[state.index++] ??= { current: start }),
      }
    },
    reset() {
      state.index = 0
    },
    uninstall() {
      hookRuntime.current = null
    },
  }
}

// Owner, 2026-12-03: the Trend Coffee logo tops every popup.
describe('the ĐĂNG NHẬP popup', () => {
  it('has the Trend Coffee logo above its title', () => {
    const html = renderToString(<QrScanDialog open {...base} qrReady />)
    expect(html).toContain('class="popup-logo" src="/logo-trend.png" alt="Trend Coffee"')
    expect(html.indexOf('popup-logo')).toBeLessThan(html.indexOf('ĐĂNG NHẬP'))
  })
})
