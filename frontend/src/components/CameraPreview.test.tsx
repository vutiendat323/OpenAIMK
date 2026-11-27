import { renderToString } from 'react-dom/server'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CameraPreview } from './CameraPreview'
import { publishPreview, publishRead, resetPreview } from '../qrPreview'

describe('CameraPreview', () => {
  beforeEach(() => {
    vi.useRealTimers()
    resetPreview()
  })

  it('shows the placeholder without a fresh frame', () => {
    const html = renderToString(<CameraPreview />)
    expect(html).toContain('camera-preview-placeholder')
    expect(html).not.toContain('<img')
  })

  it('shows the mirrored frame inside the brackets', () => {
    publishPreview('AAAA')
    const html = renderToString(<CameraPreview label="Camera" />)
    expect(html).toContain('src="data:image/jpeg;base64,AAAA"')
    expect(html).toContain('scaleX(-1)')
    expect(html).not.toContain('camera-preview-placeholder')
    expect(html.match(/data-corner="/g)).toHaveLength(4)
    expect(html).toContain('aria-label="Camera"')
  })

  it('turns the brackets green while flashing', () => {
    publishPreview('AAAA')
    expect(renderToString(<CameraPreview />)).toContain('data-flash="false"')
    publishRead()
    expect(renderToString(<CameraPreview />)).toContain('data-flash="true"')
  })
})
