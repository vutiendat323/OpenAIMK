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

describe('QrScanDialog', () => {
  it('opens on Mã QR with the preview and instruction when the camera is ready', () => {
    const html = dialog()
    expect(html).toContain('Quét QR để tìm thành viên')
    expect(html).toContain('Quét mã QR định danh hoặc nhập số điện thoại để tích điểm')
    expect(html).toContain('Mã QR')
    expect(html).toContain('Số điện thoại')
    expect(html).toContain('camera-preview')
    expect(html).toContain('Mở app Trend → Mã QR của tôi, rồi đưa mã vào khung')
    expect(html).not.toContain('data-key')
    expect(html).not.toContain('Camera tại kiosk chưa sẵn sàng')
  })

  it('opens on Số điện thoại with the camera-not-ready text when it is not', () => {
    const html = dialog({ qrReady: false })
    expect(html).toContain('Camera tại kiosk chưa sẵn sàng. Bạn nhập số điện thoại nhé.')
    expect(html).toContain('data-key="Xong"')
    expect(html).not.toContain('camera-preview')
    expect(html).not.toContain('Mở app Trend')
  })

  it('puts its content and overlay on their own classes, which sit above the cart sidebar', () => {
    const html = dialog()
    expect(html).toContain('class="qr-scan-dialog"')
    expect(html).toContain('data-overlay-class="qr-scan-overlay"')
  })

  it('renders nothing while closed', () => {
    expect(dialog({ open: false })).toBe('')
  })

  it('sending a number calls onPhone and closes', () => {
    const onPhone = vi.fn()
    const onOpenChange = vi.fn()
    const slots: { value?: unknown; current?: unknown }[] = []
    // The pad is a child element of the body: run the body's hooks with a tiny runtime.
    const react = hooks()
    react.install(slots)
    let tree = QrScanBody({ ...base, qrReady: false, onPhone, onOpenChange })
    const press = (key: string) => {
      const [pad] = find(tree, (el) => 'onKey' in (el.props as object))
      ;(pad.props as { onKey: (k: string) => void }).onKey(key)
      react.reset()
      tree = QrScanBody({ ...base, qrReady: false, onPhone, onOpenChange })
    }
    for (const digit of '0912345678') press(digit)
    expect(onPhone).not.toHaveBeenCalled()
    press('Xong')
    expect(onPhone.mock.calls).toEqual([['0912345678']])
    expect(onOpenChange.mock.calls).toEqual([[false]])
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
const activeTab = (tree: ReactNode) =>
  (find(tree, hasClass('qr-scan-tabs'))[0].props as { value: string }).value

describe('QrScanBody tab and scan window', () => {
  it('chooses the tab once, when the dialog opens', () => {
    const view = body()
    expect(activeTab(view.draw({ qrReady: false }))).toBe('phone')
    // The camera becomes ready while the guest is on the phone tab: they stay there.
    expect(activeTab(view.draw({ qrReady: true }))).toBe('phone')
    view.done()
    const ready = body()
    expect(activeTab(ready.draw({ qrReady: true }))).toBe('qr')
    ready.done()
  })

  it('moves a guest off a QR tab that cannot work, and keeps them on the phone tab after', () => {
    const view = body()
    expect(activeTab(view.draw({ qrReady: true }))).toBe('qr')
    expect(activeTab(view.draw({ qrReady: false }))).toBe('phone')
    expect(activeTab(view.draw({ qrReady: true }))).toBe('phone')
    view.done()
  })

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
