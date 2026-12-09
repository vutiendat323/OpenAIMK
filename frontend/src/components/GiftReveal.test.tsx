import { renderToString } from 'react-dom/server'
import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GiftReveal } from './GiftReveal'
import { BOX_OPEN_MS, GIFT_REVEAL_MS, TICKET_MS } from '../giftReveal'
import type { Gift } from '../types'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

// Rendering to a string runs no effects. `mounted` swaps in a tiny hook runtime (state, ref,
// effect with cleanup) so the pop-up's timers run, as in MemberKeypad.test.tsx.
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

type Props = { gift: Gift; onClose: () => void }
type Slot = { value?: unknown; current?: unknown; deps?: unknown[]; cleanup?: unknown }

function mounted(props: Props) {
  const slots: Slot[] = []
  let index = 0
  let dirty = false
  let pending: (() => void)[] = []
  let tree: ReactNode = null
  hooks.runtime = {
    useState: ((start: unknown) => {
      const at = index++
      slots[at] ??= { value: typeof start === 'function' ? (start as () => unknown)() : start }
      return [
        slots[at].value,
        (next: unknown) => {
          slots[at].value =
            typeof next === 'function' ? (next as (v: unknown) => unknown)(slots[at].value) : next
          dirty = true
        },
      ]
    }) as never,
    useRef: ((start: unknown) => (slots[index++] ??= { current: start })) as never,
    useEffect: ((run: () => unknown, deps?: unknown[]) => {
      const slot = (slots[index++] ??= {})
      if (deps && slot.deps && deps.every((dep, i) => Object.is(dep, slot.deps?.[i]))) return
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
      tree = GiftReveal(props)
      if (!dirty) break
    }
    const run = pending
    pending = []
    for (const effect of run) effect()
  }
  draw()
  return {
    // The drawn tree as HTML.
    get html() {
      return renderToString(tree as ReactElement)
    },
    get tree() {
      return tree
    },
    // Moves the clock, then draws what the timers changed.
    advance(ms: number) {
      vi.advanceTimersByTime(ms)
      draw()
    },
    unmount() {
      for (const slot of slots) if (typeof slot.cleanup === 'function') slot.cleanup()
      hooks.runtime = null
    },
  }
}

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

const cup: Gift = { kind: 'cup', name: 'Ly TrendAI' }
const TING = 'Ting ting! Trend AI vừa tặng bạn 1 món quà. Nhớ giữ lại hóa đơn nhé!'

describe('GiftReveal', () => {
  afterEach(() => vi.useRealTimers())

  it('has the timings of the design', () => {
    expect([BOX_OPEN_MS, TICKET_MS, GIFT_REVEAL_MS]).toEqual([1000, 2000, 5000])
  })

  it("shows the closed box, then the open box, then the ticket with the gift's name", () => {
    vi.useFakeTimers()
    const view = mounted({ gift: cup, onClose: vi.fn() })
    expect(view.html).toContain('/gift/box-closed.webp')
    expect(view.html).not.toContain('/gift/box-open.webp')
    expect(view.html).not.toContain('Ly TrendAI')
    view.advance(999)
    expect(view.html).toContain('/gift/box-closed.webp')
    view.advance(1)
    expect(view.html).toContain('/gift/box-open.webp')
    expect(view.html).not.toContain('/gift/box-closed.webp')
    expect(view.html).not.toContain('/gift/ticket.webp')
    view.advance(999)
    expect(view.html).toContain('/gift/box-open.webp')
    view.advance(1)
    expect(view.html).toContain('/gift/ticket.webp')
    expect(view.html).not.toContain('/gift/box-open.webp')
    expect(view.html).toContain('Ly TrendAI')
    expect(view.html).toContain('Nhận tại quầy')
    view.unmount()
  })

  it('shows the ting ting line under the ticket', () => {
    vi.useFakeTimers()
    const view = mounted({ gift: cup, onClose: vi.fn() })
    expect(view.html).not.toContain(`>${TING}<`)
    view.advance(TICKET_MS)
    expect(view.html).toContain(`>${TING}<`)
    expect(view.html.indexOf('/gift/ticket.webp')).toBeLessThan(view.html.indexOf(TING))
    // The dialog is named by it for a screen reader, from the start.
    expect(find(view.tree, (el) => (el.props as { role?: string }).role === 'dialog')).toHaveLength(
      1,
    )
    expect(view.html).toContain(`role="dialog"`)
    expect(view.html).toContain(`aria-label="${TING}"`)
    view.unmount()
  })

  it('closes itself after 5 s', () => {
    vi.useFakeTimers()
    const onClose = vi.fn()
    const view = mounted({ gift: cup, onClose })
    view.advance(GIFT_REVEAL_MS - 1)
    expect(onClose).not.toHaveBeenCalled()
    view.advance(1)
    expect(onClose).toHaveBeenCalledTimes(1)
    view.advance(10_000)
    expect(onClose).toHaveBeenCalledTimes(1)
    view.unmount()
  })

  it('closes on a touch', () => {
    vi.useFakeTimers()
    const onClose = vi.fn()
    const view = mounted({ gift: cup, onClose })
    const [overlay] = find(view.tree, (el) => (el.props as { role?: string }).role === 'dialog')
    ;(overlay.props as { onClick: () => void }).onClick()
    expect(onClose).toHaveBeenCalledTimes(1)
    view.unmount()
  })

  it('clears its timers when it goes away', () => {
    vi.useFakeTimers()
    const onClose = vi.fn()
    const view = mounted({ gift: cup, onClose })
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    view.unmount()
    expect(vi.getTimerCount()).toBe(0)
    vi.advanceTimersByTime(GIFT_REVEAL_MS * 2)
    expect(onClose).not.toHaveBeenCalled()
  })

  it('shows a voucher as a voucher for the next order', () => {
    vi.useFakeTimers()
    const view = mounted({ gift: { kind: 'voucher', name: 'Voucher 15%' }, onClose: vi.fn() })
    view.advance(TICKET_MS)
    expect(view.html).toContain('Voucher 15%')
    expect(view.html).toContain('Cho đơn sau · nhận thẻ tại quầy')
    view.unmount()
  })
})
