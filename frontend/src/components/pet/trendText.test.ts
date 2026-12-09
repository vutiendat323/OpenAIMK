import { expect, it } from 'vitest'
import { trendTextShader } from './trendText'

it('packs the white Trend AI chest text as a shader function within 128 by 32 pixels', () => {
  expect(trendTextShader).toContain('vec4 sampleTrendText(vec2 uv)')
  const size = trendTextShader.match(/vec2\((\d+)\.0, (\d+)\.0\)\);/)!
  expect(Number(size[1])).toBeLessThanOrEqual(128)
  expect(Number(size[2])).toBeLessThanOrEqual(32)
  // Every visible palette entry is white: the text is printed white on the green chest.
  const colors = [...trendTextShader.matchAll(/vec4\(([\d.]+), ([\d.]+), ([\d.]+), ([\d.]+)\)/g)]
  const visible = colors.filter((color) => Number(color[4]) > 0)
  expect(visible.length).toBeGreaterThan(0)
  for (const color of visible) expect(color.slice(1, 4).map(Number)).toEqual([1, 1, 1])
})
