import { readFileSync } from 'node:fs'
import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { CameraPreview } from './CameraPreview'
import { VoucherScanDialog, VoucherScanPanel, keepKeyboard } from './VoucherScanDialog'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))
// What the dialog hands to Radix, to call its focus handlers as Radix would.
const content = vi.hoisted(() => ({ props: {} as Record<string, unknown> }))
// A dialog renders its content in a portal, which a string render skips.
vi.mock('./ui/dialog', () => {
  const part = ({ children }: { children?: ReactNode }) => <div>{children}</div>
  return {
    Dialog: ({ open, children }: { open: boolean; children?: ReactNode }) =>
      open ? <div data-dialog>{children}</div> : null,
    DialogContent: ({
      className,
      children,
      ...rest
    }: {
      className?: string
      children?: ReactNode
      'data-typing'?: boolean
    }) => {
      content.props = rest
      return (
        <div data-content className={className} data-typing={String(rest['data-typing'])}>
          {children}
        </div>
      )
    },
    DialogHeader: part,
    DialogTitle: part,
    DialogDescription: part,
  }
})

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  const rendered =
    typeof element.type === 'function' && element.type !== CameraPreview
      ? (element.type as (props: unknown) => ReactNode)(element.props)
      : element.props.children
  return [...(match(element) ? [element] : []), ...find(rendered, match)]
}

const dialog = (props: Partial<Parameters<typeof VoucherScanDialog>[0]> = {}) => (
  <VoucherScanDialog
    open
    checking={false}
    error=""
    disabled={false}
    hasMember={false}
    onCode={() => {}}
    onOpenChange={() => {}}
    {...props}
  />
)
const panel = (props: Partial<Parameters<typeof VoucherScanPanel>[0]> = {}) =>
  VoucherScanPanel({
    checking: false,
    error: '',
    disabled: false,
    hasMember: false,
    draft: '',
    onDraft: () => {},
    onConfirm: () => {},
    onClose: () => {},
    onTyping: () => {},
    ...props,
  })
const byAction = (node: ReactNode, action: string) =>
  find(node, (el) => (el.props as { 'data-action'?: string })['data-action'] === action)

// Owner 2026-12-02: laid out like the ĐĂNG NHẬP dialog — scan, HOẶC type the code, Trở lại / Xác nhận.
describe('VoucherScanDialog', () => {
  // Owner, 2026-12-03: the Trend Coffee logo tops every popup.
  it('has the Trend Coffee logo above its title', () => {
    const html = renderToString(dialog())
    expect(html).toContain('src="/logo-trend.png"')
    expect(html.indexOf('logo-trend.png"')).toBeLessThan(html.indexOf('QUÉT MÃ QR VOUCHER'))
  })

  it('is laid out like the sign-in dialog', () => {
    const html = renderToString(dialog())
    expect(html).toContain('QUÉT MÃ QR VOUCHER')
    expect(html).toContain('Vui lòng quét mã QR trên phiếu giảm giá vào camera của kiosk')
    // "20 cm" stands out, as in the owner's reference picture (2026-12-03).
    expect(html.replace(/<!-- -->/g, '')).toContain(
      'Đưa mã QR trên phiếu giảm giá đến camera, cách khoảng <strong>20 cm</strong>.',
    )
    expect(html).toContain('kiosk_qr_smooth.webp')
    expect(html).toContain('HOẶC')
    expect(html).toContain('Nhập mã giảm giá')
    expect(html).toContain('maxLength="50"')
    expect(html).toContain('autoComplete="off"')
    expect(html).toContain('Trở lại')
    expect(html).toContain('Xác nhận')
    expect(html).toContain('qr-scan-dialog')
    expect(find(panel(), (el) => el.type === CameraPreview)).toHaveLength(1)
  })

  // Owner 2026-12-02: no "Đang chờ quét mã QR…" line; only a check in progress is said.
  it('says only when a code is being checked', () => {
    expect(renderToString(dialog())).not.toContain('Đang chờ quét mã QR')
    expect(renderToString(dialog({ checking: true }))).toContain('Đang kiểm tra mã…')
  })

  it('keeps the code field boxed like the phone field of ĐĂNG NHẬP', () => {
    const html = renderToString(dialog())
    expect(html).toContain('voucher-scan-input')
    expect(html).toContain('voucher-scan-code')
  })

  // The on-screen keyboard lives outside the dialog: a key touched must not close it.
  it('stays open while the guest types on the on-screen keyboard', () => {
    const touch = (inKeyboard: boolean) => {
      const event = {
        target: {
          closest: (s: string) => (inKeyboard && s === '.kiosk-keyboard-wrapper' ? {} : null),
        },
        preventDefault: vi.fn(),
      }
      keepKeyboard(event as unknown as Event)
      return event.preventDefault
    }
    expect(touch(true)).toHaveBeenCalledTimes(1)
    expect(touch(false)).not.toHaveBeenCalled()
  })

  it('shows why a voucher QR did not work', () => {
    const html = renderToString(dialog({ error: 'Không tìm thấy mã này' }))
    expect(html).toContain('role="alert"')
    expect(html).toContain('Không tìm thấy mã này')
  })

  it('tells a guest without a member that some codes need sign-in', () => {
    const note = 'Một số mã cần đăng nhập trước khi dùng'
    expect(renderToString(dialog())).toContain(note)
    expect(renderToString(dialog({ hasMember: true }))).not.toContain(note)
  })

  it('confirms a typed code only when there is one', () => {
    const onConfirm = vi.fn()
    const [empty] = byAction(panel({ onConfirm }), 'voucher_code')
    expect((empty.props as { disabled?: boolean }).disabled).toBe(true)
    const [confirm] = byAction(panel({ draft: 'vip', onConfirm }), 'voucher_code')
    expect((confirm.props as { disabled?: boolean }).disabled).toBe(false)
    ;(confirm.props as { onClick: () => void }).onClick()
    expect(onConfirm).toHaveBeenCalledTimes(1)
    const [busy] = byAction(panel({ draft: 'vip', disabled: true }), 'voucher_code')
    expect((busy.props as { disabled?: boolean }).disabled).toBe(true)
  })

  it('closes from Trở lại', () => {
    const onClose = vi.fn()
    const [back] = byAction(panel({ onClose }), 'voucher_scan_close')
    ;(back.props as { onClick: () => void }).onClick()
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  // Owner 2026-12-02: the on-screen keyboard must not cover the field or Xác nhận. While the
  // guest types, the dialog moves to the top and shows only the code part.
  it('starts in the scan layout', () => {
    expect(renderToString(dialog())).toContain('data-typing="false"')
  })

  it('switches to the typing layout while the code field has focus', () => {
    const onTyping = vi.fn()
    const [field] = find(panel({ onTyping }), (el) => el.type === 'input')
    const props = field.props as { onFocus: () => void; onBlur: () => void }
    props.onFocus()
    props.onBlur()
    expect(onTyping.mock.calls).toEqual([[true], [false]])
  })

  it('keeps the field focused when Trở lại or Xác nhận is touched, so the tap lands', () => {
    for (const action of ['voucher_scan_close', 'voucher_code']) {
      const [button] = byAction(panel({ draft: 'vip' }), action)
      const event = { preventDefault: vi.fn() }
      ;(button.props as { onPointerDown: (e: typeof event) => void }).onPointerDown(event)
      expect(event.preventDefault).toHaveBeenCalledTimes(1)
    }
  })

  // Owner 2026-12-02: the QR scan part is never hidden, also while the guest types.
  it('hides nothing in the typing layout', () => {
    const css = readFileSync(new URL('./member-loyalty.css', import.meta.url), 'utf8')
    const rules = css.replace(/\/\*[\s\S]*?\*\//g, '').split('}')
    const selectors = (rule: string) => rule.split('{').slice(0, -1).join('{')
    const typing = rules.filter((rule) => selectors(rule).includes("[data-typing='true']"))
    expect(typing.length).toBeGreaterThan(0)
    expect(typing.join('}')).not.toMatch(/display:\s*none|visibility:\s*hidden|opacity:\s*0/)
  })

  // Owner 2026-12-03: the popup opens without the keyboard; a tap on the field brings it.
  it('opens with the focus on the popup itself, not on the code field', () => {
    renderToString(dialog())
    const focus = vi.fn()
    const event = { preventDefault: vi.fn(), currentTarget: { focus } }
    ;(content.props.onOpenAutoFocus as (e: typeof event) => void)(event)
    expect(event.preventDefault).toHaveBeenCalledTimes(1)
    expect(focus).toHaveBeenCalledTimes(1)
  })

  it('gives no field behind it the focus back on close', () => {
    renderToString(dialog())
    const event = { preventDefault: vi.fn() }
    ;(content.props.onCloseAutoFocus as (e: typeof event) => void)(event)
    expect(event.preventDefault).toHaveBeenCalledTimes(1)
  })

  // The corner X must not move away under the finger either (typing layout).
  it('keeps the field focused when the corner X is touched', () => {
    renderToString(dialog())
    const down = content.props.onPointerDownCapture as (e: unknown) => void
    const touch = (close: boolean) => {
      const event = {
        target: {
          closest: (s: string) => (close && s === '[data-slot="dialog-close"]' ? {} : null),
        },
        preventDefault: vi.fn(),
      }
      down(event)
      return event.preventDefault
    }
    expect(touch(true)).toHaveBeenCalledTimes(1)
    expect(touch(false)).not.toHaveBeenCalled()
  })

  it('keeps the reason visible in the typing layout', () => {
    const html = renderToString(dialog({ error: 'Không tìm thấy mã này' }))
    expect(html.indexOf('Không tìm thấy mã này')).toBeGreaterThan(html.indexOf('voucher-scan-code'))
  })

  it('renders nothing while closed', () => {
    expect(renderToString(dialog({ open: false }))).toBe('')
  })
})
