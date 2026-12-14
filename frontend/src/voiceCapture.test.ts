import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const WORKLET_CODE = readFileSync(
  resolve(__dirname, '../public/voice-capture.js'),
  'utf8',
)

interface CapturedPacket {
  generation: number
  data: ArrayBuffer
}

function loadProcessor(rate: number) {
  let ProcessorCtor: (new () => {
    port: { onmessage: ((ev: { data: unknown }) => void) | null; postMessage: (msg: unknown) => void }
    process: (inputs: Float32Array[][]) => boolean
  }) | null = null

  const posted: CapturedPacket[] = []
  class MockAudioWorkletProcessor {
    port = {
      onmessage: null as ((ev: { data: unknown }) => void) | null,
      postMessage: (msg: unknown) => {
        posted.push(msg as CapturedPacket)
      },
    }
  }

  const registerProcessor = (name: string, ctor: typeof ProcessorCtor) => {
    if (name === 'trend-pcm-capture') ProcessorCtor = ctor
  }

  const fn = new Function('AudioWorkletProcessor', 'registerProcessor', 'sampleRate', WORKLET_CODE)
  fn(MockAudioWorkletProcessor, registerProcessor, rate)
  if (!ProcessorCtor) throw new Error('trend-pcm-capture processor not registered')
  return { processor: new ProcessorCtor(), posted }
}

function feedSignal(
  processor: ReturnType<typeof loadProcessor>['processor'],
  samples: Float32Array,
  quantum = 128,
) {
  for (let offset = 0; offset < samples.length; offset += quantum) {
    const chunk = samples.subarray(offset, Math.min(offset + quantum, samples.length))
    processor.process([[chunk]])
  }
}

function sine(rate: number, freq: number, durationSec: number, amp = 0.5) {
  const n = Math.floor(rate * durationSec)
  const out = new Float32Array(n)
  for (let i = 0; i < n; i++) out[i] = amp * Math.sin((2 * Math.PI * freq * i) / rate)
  return out
}

function rmsInt16(packets: CapturedPacket[], skipPackets = 1) {
  let sumSq = 0
  let count = 0
  for (const pkt of packets.slice(skipPackets)) {
    const view = new Int16Array(pkt.data)
    for (let i = 0; i < view.length; i++) {
      const v = view[i] / 32767
      sumSq += v * v
      count++
    }
  }
  return Math.sqrt(sumSq / Math.max(1, count))
}

describe('voice-capture.js', () => {
  it('emits 640-sample (40 ms) 16 kHz packets at 48 kHz and resets cleanly on generation change', () => {
    const { processor, posted } = loadProcessor(48000)
    // 0.25 s at 48 kHz -> 6 full 40 ms packets (1920 input samples per packet)
    feedSignal(processor, sine(48000, 1000, 0.25))
    expect(posted.length).toBe(6)
    expect(posted[0].generation).toBe(0)
    expect(posted[0].data.byteLength).toBe(1280)

    processor.port.onmessage?.({ data: { generation: 7 } })
    posted.length = 0
    feedSignal(processor, sine(48000, 1000, 0.05))
    expect(posted.length).toBe(1)
    expect(posted[0].generation).toBe(7)
    expect(posted[0].data.byteLength).toBe(1280)
  })

  it('passes 1 kHz speech near unity gain at 48 kHz', () => {
    const { processor, posted } = loadProcessor(48000)
    const amp = 0.5
    const expectedRms = amp / Math.SQRT2
    feedSignal(processor, sine(48000, 1000, 0.4, amp))
    expect(posted.length).toBeGreaterThanOrEqual(4)
    const ratio = rmsInt16(posted, 1) / expectedRms
    expect(ratio).toBeGreaterThanOrEqual(0.96)
    expect(ratio).toBeLessThanOrEqual(1.03)
  })

  it('attenuates 12 kHz above-Nyquist energy by > 45 dB at 48 kHz (anti-aliasing)', () => {
    const { processor, posted } = loadProcessor(48000)
    const amp = 0.5
    const inputRms = amp / Math.SQRT2
    feedSignal(processor, sine(48000, 12000, 0.4, amp))
    expect(posted.length).toBeGreaterThanOrEqual(4)
    const ratio = rmsInt16(posted, 1) / inputRms
    expect(ratio).toBeLessThan(0.0056) // > 45 dB attenuation
  })

  it('supports 16 kHz passthrough and 44.1 kHz non-integer resampling', () => {
    for (const rate of [16000, 44100]) {
      const { processor, posted } = loadProcessor(rate)
      const amp = 0.5
      const expectedRms = amp / Math.SQRT2
      feedSignal(processor, sine(rate, 1000, 0.4, amp))
      expect(posted.length).toBeGreaterThanOrEqual(8)
      expect(posted[0].data.byteLength).toBe(1280)
      const ratio = rmsInt16(posted, 1) / expectedRms
      expect(ratio).toBeGreaterThanOrEqual(0.94)
      expect(ratio).toBeLessThanOrEqual(1.04)
    }
  })
})
