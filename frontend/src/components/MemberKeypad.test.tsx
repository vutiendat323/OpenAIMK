import { renderToString } from 'react-dom/server'
import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { KeypadPad } from './KeypadPad'
import { MemberKeypad } from './MemberKeypad'
import { keypadStep } from '../phoneKeypad'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

// The tests below render to a string, which runs no effects. `mounted` swaps in a tiny hook
// runtime (state, ref, effect with cleanup) so a keypad can be opened, closed and unmounted.
const hooks = vi.hoisted(() => ({
  runtime: null as null | Record<string, (...args: never[]) => unknown>,
}))
vi.mock('react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react')>()
  const pick =
    (name: 'useState' | 'useRef' | 'useEffect') =>
    (...args: unknown[]) =>
      hooks.runtime
        ? (hooks.runtime[name] as (...a: unknown[]) => unknown)(...args)
        : (actual[name] as (...a: unknown[]) => unknown)(...args)
  return {
    ...actual,
    useState: pick('useState'),
    useRef: pick('useRef'),
    useEffect: pick('useEffect'),
  }
})

const render = (element: ReactElement) => renderToString(element)

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

describe('keypadStep', () => {
  it('accepts only digits, at most ten', () => {
    let digits = ''
    for (const key of ['0', 'a', '9', ' ', '+', '1', '2', '3', '4', '5', '6', '7', '8', '9'])
      digits = keypadStep(digits, key).digits
    expect(digits).toBe('0912345678')
  })

  it('removes the last digit with the backspace key', () => {
    expect(keypadStep('0912', '⌫').digits).toBe('091')
    expect(keypadStep('', '⌫').digits).toBe('')
  })

  it('sends only a full ten-digit number, once, and clears the digits', () => {
    expect(keypadStep('091234567', 'Xong')).toEqual({ digits: '091234567' })
    const sent = keypadStep('0912345678', 'Xong')
    expect(sent).toEqual({ digits: '', send: '0912345678' })
    // A second tap on Xong finds nothing typed: nothing is sent again.
    expect(keypadStep(sent.digits, 'Xong').send).toBeUndefined()
  })
})

describe('KeypadPad', () => {
  const pad = (digits: string, onKey = vi.fn()) => <KeypadPad digits={digits} onKey={onKey} />

  it('has ten digits, a backspace and Xong', () => {
    const html = render(pad(''))
    for (const key of '0123456789') expect(html).toContain(`data-key="${key}"`)
    expect(html).toContain('data-key="⌫"')
    expect(html).toContain('data-key="Xong"')
  })

  it('enables Xong only at ten digits', () => {
    const done = /<button[^>]*data-key="Xong"[^>]*>/
    expect(done.exec(render(pad('091234567')))?.[0]).toContain(' disabled=""')
    expect(done.exec(render(pad('0912345678')))?.[0]).not.toContain(' disabled=""')
  })

  it('reports each pressed key', () => {
    const onKey = vi.fn()
    const buttons = find(
      KeypadPad({ digits: '', onKey }),
      (el) => 'data-key' in (el.props as object),
    )
    for (const button of buttons) (button.props as { onClick: () => void }).onClick()
    expect(onKey.mock.calls.map(([key]) => key)).toEqual([
      '1',
      '2',
      '3',
      '4',
      '5',
      '6',
      '7',
      '8',
      '9',
      '⌫',
      '0',
      'Xong',
    ])
  })

  it('shows the typed digits while typing', () => {
    expect(render(pad('0912'))).toContain('0912')
  })
})

describe('MemberKeypad', () => {
  const props = {
    disabled: false,
    qrReady: true,
    scanning: false,
    onScan: vi.fn(),
    onPhone: vi.fn(),
    onForget: vi.fn(),
  }

  it('offers Tích điểm while no member is known, with no digits on screen', () => {
    const html = render(<MemberKeypad {...props} member={null} />)
    expect(html).toContain('Tích điểm')
    expect(html).not.toContain('data-key')
  })

  it('opens the scan dialog when asked, and leaves it closed otherwise', () => {
    const open = (defaultOpen: boolean) => {
      const view = mounted({ ...props, member: null, defaultOpen })
      const [dialog] = find(view.tree, isDialog)
      view.unmount()
      return (dialog.props as { open: boolean }).open
    }
    expect(open(true)).toBe(true)
    expect(open(false)).toBe(false)
  })

  it('shows the label, the points and Không phải tôi for a member, never a phone', () => {
    const html = render(
      <MemberKeypad {...props} member={{ label: 'Anh Minh', points: 120, usualItems: [] }} />,
    )
    expect(html).toContain('Anh Minh')
    expect(html).toContain('120')
    expect(html).toContain('Không phải tôi')
    expect(html).not.toContain('Tích điểm')
    expect(html).not.toContain('data-key')
  })

  it('disables the controls while the order is being placed', () => {
    const html = render(<MemberKeypad {...props} disabled member={null} />)
    expect(/<button[^>]*>/.exec(html)?.[0]).toContain(' disabled=""')
  })

  it('the old camera line is gone', () => {
    const line = 'hoặc đưa mã QR định danh trong app Trend lại gần camera'
    for (const defaultOpen of [true, false])
      expect(
        render(<MemberKeypad {...props} member={null} defaultOpen={defaultOpen} />),
      ).not.toContain(line)
  })
})

type Slot = { value?: unknown; current?: unknown; deps?: unknown[]; cleanup?: unknown }
function mounted(initial: Parameters<typeof MemberKeypad>[0]) {
  const slots: Slot[] = []
  let index = 0
  let dirty = false
  let pending: (() => void)[] = []
  let props = initial
  let tree: ReactNode = null
  hooks.runtime = {
    useState: ((start: unknown) => {
      const slot = (slots[index] ??= { value: start })
      const at = index++
      return [
        slot.value,
        (next: unknown) => {
          slots[at].value =
            typeof next === 'function' ? (next as (v: unknown) => unknown)(slots[at].value) : next
          dirty = true
        },
      ]
    }) as never,
    useRef: ((start: unknown) => (slots[index++] ??= { current: start })) as never,
    useEffect: ((run: () => unknown, deps: unknown[]) => {
      const slot = (slots[index++] ??= {})
      if (slot.deps && deps.every((dep, i) => Object.is(dep, slot.deps?.[i]))) return
      slot.deps = deps
      pending.push(() => {
        if (typeof slot.cleanup === 'function') slot.cleanup()
        slot.cleanup = run()
      })
    }) as never,
  }
  function draw() {
    for (let round = 0; round < 5; round += 1) {
      index = 0
      dirty = false
      tree = MemberKeypad(props)
      if (!dirty) break
    }
    const run = pending
    pending = []
    for (const effect of run) effect()
  }
  draw()
  return {
    get tree() {
      return tree
    },
    update(next: Partial<typeof props>) {
      props = { ...props, ...next }
      draw()
    },
    // Runs a handler of the drawn tree, then draws again.
    click(match: (element: ReactElement) => boolean) {
      const [element] = find(tree, match)
      ;(element.props as { onClick: () => void }).onClick()
      draw()
    },
    unmount() {
      for (const slot of slots) if (typeof slot.cleanup === 'function') slot.cleanup()
      hooks.runtime = null
    },
  }
}

const isDialog = (el: ReactElement) => 'onOpenChange' in (el.props as object)
const isOpenButton = (el: ReactElement) =>
  String((el.props as { className?: string }).className).includes('member-keypad-open')

describe('MemberKeypad camera scan', () => {
  const base = {
    disabled: false,
    qrReady: true,
    scanning: false,
    onPhone: vi.fn(),
    onForget: vi.fn(),
    member: null,
  }
  type Dialog = {
    open: boolean
    onOpenChange: (open: boolean) => void
    onPhone: (p: string) => void
  }
  const dialog = (view: ReturnType<typeof mounted>) => find(view.tree, isDialog)[0].props as Dialog

  it('Tích điểm opens the dialog and starts the scan', () => {
    const onScan = vi.fn()
    const view = mounted({ ...base, onScan })
    expect(dialog(view).open).toBe(false)
    expect(onScan).not.toHaveBeenCalled()
    view.click(isOpenButton)
    expect(dialog(view).open).toBe(true)
    expect(onScan.mock.calls).toEqual([[true]])
    view.unmount()
    expect(onScan.mock.calls).toEqual([[true], [false]])
  })

  it('closing, sending a number or a member attached stops the scan', () => {
    // Closing with the dialog's own close button or Escape.
    const closed = vi.fn()
    let view = mounted({ ...base, onScan: closed })
    view.click(isOpenButton)
    dialog(view).onOpenChange(false)
    view.update({})
    expect(dialog(view).open).toBe(false)
    expect(closed.mock.calls).toEqual([[true], [false]])
    view.unmount()
    // A number sent: the dialog reports it, then closes itself.
    const sent = vi.fn()
    const onPhone = vi.fn()
    view = mounted({ ...base, onScan: sent, onPhone })
    view.click(isOpenButton)
    dialog(view).onPhone('0912345678')
    dialog(view).onOpenChange(false)
    view.update({})
    expect(onPhone).toHaveBeenCalledWith('0912345678')
    expect(sent.mock.calls).toEqual([[true], [false]])
    view.unmount()
  })

  it('keeps the dialog open for 600 ms after a member is attached, then closes it', () => {
    vi.useFakeTimers()
    try {
      const onScan = vi.fn()
      const view = mounted({ ...base, onScan })
      view.click(isOpenButton)
      view.update({ member: { label: 'Anh Minh', points: 120, usualItems: [] } })
      // The member card shows under the open dialog, which still scans and shows the read.
      expect(dialog(view).open).toBe(true)
      expect((dialog(view) as unknown as { hasMember: boolean }).hasMember).toBe(true)
      vi.advanceTimersByTime(599)
      view.update({})
      expect(dialog(view).open).toBe(true)
      expect(onScan.mock.calls).toEqual([[true]])
      vi.advanceTimersByTime(1)
      view.update({})
      expect(dialog(view).open).toBe(false)
      expect(onScan.mock.calls).toEqual([[true], [false]])
      // Forgotten again, it stays closed.
      view.update({ member: null })
      expect(dialog(view).open).toBe(false)
      expect(onScan.mock.calls).toEqual([[true], [false]])
      view.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('does not close the dialog later when the member is forgotten within the hold', () => {
    vi.useFakeTimers()
    try {
      const view = mounted({ ...base, onScan: vi.fn() })
      view.click(isOpenButton)
      view.update({ member: { label: 'Anh Minh', points: 120, usualItems: [] } })
      view.update({ member: null })
      vi.advanceTimersByTime(2000)
      view.update({})
      expect(dialog(view).open).toBe(true)
      view.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('a hold that is running when the keypad goes away is cancelled', () => {
    vi.useFakeTimers()
    try {
      const onScan = vi.fn()
      const view = mounted({ ...base, onScan })
      view.click(isOpenButton)
      view.update({ member: { label: 'Anh Minh', points: 120, usualItems: [] } })
      view.unmount()
      expect(vi.getTimerCount()).toBe(0)
      expect(onScan.mock.calls).toEqual([[true], [false]])
    } finally {
      vi.useRealTimers()
    }
  })

  it('starts no scan when it opens with a member already attached', () => {
    const onScan = vi.fn()
    const view = mounted({
      ...base,
      onScan,
      member: { label: 'Anh Minh', points: 120, usualItems: [] },
      defaultOpen: true,
    })
    expect(onScan).not.toHaveBeenCalled()
    view.unmount()
  })

  it('stops the scan when the keypad goes away while open', () => {
    const onScan = vi.fn()
    const view = mounted({ ...base, onScan })
    view.click(isOpenButton)
    view.unmount()
    expect(onScan.mock.calls).toEqual([[true], [false]])
  })

  it('passes the QR readiness and the scan window to the dialog, and Quét lại asks again', () => {
    const onScan = vi.fn()
    const view = mounted({ ...base, onScan, qrReady: false, scanning: true })
    const props = find(view.tree, isDialog)[0].props as {
      qrReady: boolean
      scanning: boolean
      onRescan: () => void
    }
    expect(props.qrReady).toBe(false)
    expect(props.scanning).toBe(true)
    props.onRescan()
    expect(onScan.mock.calls).toEqual([[true]])
    view.unmount()
  })

  it('does not restart the scan when only the callback changes', () => {
    const first = vi.fn()
    const second = vi.fn()
    const view = mounted({ ...base, onScan: first })
    view.click(isOpenButton)
    view.update({ onScan: second })
    expect(first.mock.calls).toEqual([[true]])
    expect(second).not.toHaveBeenCalled()
    view.unmount()
    expect(second.mock.calls).toEqual([[false]])
  })
})
