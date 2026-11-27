import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  publishPreview,
  publishRead,
  resetPreview,
  subscribePreview,
  useQrPreview,
} from './qrPreview'

function Probe({ now }: { now?: () => number }) {
  const { src, fresh, flashing } = useQrPreview(now)
  return createElement('p', null, `${src}|${fresh}|${flashing}`)
}
const read = (now?: () => number) => {
  const [src, fresh, flashing] = /<p>(.*)<\/p>/
    .exec(renderToString(createElement(Probe, { now })))![1]
    .split('|')
  return { src, fresh: fresh === 'true', flashing: flashing === 'true' }
}

describe('qrPreview', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(1_000_000)
    resetPreview()
  })
  afterEach(() => {
    resetPreview()
    vi.useRealTimers()
  })

  it('a published frame is fresh for one second', () => {
    publishPreview('AAAA')
    expect(read()).toEqual({ src: 'data:image/jpeg;base64,AAAA', fresh: true, flashing: false })
    expect(read(() => Date.now() + 999).fresh).toBe(true)
    // Stale after a second: the picture stays for the placeholder decision, not for display.
    expect(read(() => Date.now() + 1000).fresh).toBe(false)
  })

  it('a read flashes for one second', () => {
    expect(read().flashing).toBe(false)
    publishRead()
    expect(read().flashing).toBe(true)
    expect(read(() => Date.now() + 999).flashing).toBe(true)
    expect(read(() => Date.now() + 1000).flashing).toBe(false)
  })

  it('reset clears the frame', () => {
    publishPreview('AAAA')
    publishRead()
    resetPreview()
    expect(read()).toEqual({ src: 'null', fresh: false, flashing: false })
  })

  it('publishing a frame does not re-render a non-subscriber', () => {
    const renders = vi.fn()
    const Bystander = () => {
      renders()
      return null
    }
    renderToString(createElement(Bystander))
    for (let i = 0; i < 20; i += 1) publishPreview('AAAA' + i)
    publishRead()
    expect(renders).toHaveBeenCalledTimes(1)
    // No subscriber, no clock: nothing ticks while the page is not looking at the picture.
    expect(vi.getTimerCount()).toBe(0)
    const listener = vi.fn()
    const stop = subscribePreview(listener)
    publishPreview('BBBB')
    expect(listener).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(1)
    stop()
    expect(vi.getTimerCount()).toBe(0)
    publishPreview('CCCC')
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('ticks while subscribed so a stale frame and a finished flash are noticed', () => {
    const listener = vi.fn()
    const stop = subscribePreview(listener)
    vi.advanceTimersByTime(500)
    expect(listener).toHaveBeenCalledTimes(2)
    stop()
  })
})
