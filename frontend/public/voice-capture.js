/* PCM16 mono 16 kHz, 40 ms packets (640 samples = 1280 bytes). Output is silent: no local mic loopback.
 * Linear-phase Blackman-windowed sinc low-pass FIR before decimation prevents
 * above-8 kHz energy from aliasing into the speech band (0.25 ms group delay at 48 kHz).
 */
const PACKET_SAMPLES = 640
function buildLowpassFir(taps, cutoffNorm) {
  const half = (taps - 1) / 2
  const kernel = new Float32Array(taps)
  let sum = 0
  for (let i = 0; i < taps; i++) {
    const n = i - half
    const sinc = n === 0 ? 2 * cutoffNorm : Math.sin(2 * Math.PI * cutoffNorm * n) / (Math.PI * n)
    const w =
      0.42 -
      0.5 * Math.cos((2 * Math.PI * i) / (taps - 1)) +
      0.08 * Math.cos((4 * Math.PI * i) / (taps - 1))
    kernel[i] = sinc * w
    sum += kernel[i]
  }
  for (let i = 0; i < taps; i++) kernel[i] /= sum
  return kernel
}

class TrendCapture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.taps = 25
    this.direct = sampleRate === 16000
    this.exact3 = sampleRate === 48000
    this.kernel = this.direct ? null : buildLowpassFir(this.taps, Math.min(6800, 0.425 * 16000) / sampleRate)
    this.buf = new Float32Array(this.taps)
    this.pos = 0
    this.sub = 0
    this.phase = 0
    this.prevY = 0
    this.hasPrev = false
    this.packet = new Int16Array(PACKET_SAMPLES)
    this.index = 0
    this.generation = 0
    this.port.onmessage = ({ data }) => {
      if (Number.isInteger(data?.generation) && data.generation >= 0) {
        this.generation = data.generation
        this.buf.fill(0)
        this.pos = 0
        this.sub = 0
        this.phase = 0
        this.prevY = 0
        this.hasPrev = false
        this.index = 0
        this.packet = new Int16Array(PACKET_SAMPLES)
      }
    }
  }

  _emit(value) {
    this.packet[this.index++] = Math.round(Math.max(-1, Math.min(1, value)) * 32767)
    if (this.index === PACKET_SAMPLES) {
      this.port.postMessage({ generation: this.generation, data: this.packet.buffer }, [
        this.packet.buffer,
      ])
      this.packet = new Int16Array(PACKET_SAMPLES)
      this.index = 0
    }
  }

  _fir() {
    let acc = 0
    let idx = this.pos
    const n = this.taps
    const buf = this.buf
    const k = this.kernel
    for (let j = 0; j < n; j++) {
      acc += buf[idx] * k[j]
      if (++idx === n) idx = 0
    }
    return acc
  }

  process(inputs) {
    const channels = inputs[0]
    if (!channels?.length) return true
    const chCount = channels.length
    const frames = channels[0].length
    for (let i = 0; i < frames; i++) {
      let sample = 0
      for (let c = 0; c < chCount; c++) sample += channels[c][i]
      sample /= chCount

      if (this.direct) {
        this._emit(sample)
        continue
      }

      this.buf[this.pos] = sample
      if (++this.pos === this.taps) this.pos = 0

      if (this.exact3) {
        if (++this.sub === 3) {
          this.sub = 0
          this._emit(this._fir())
        }
      } else {
        const y = this._fir()
        if (!this.hasPrev) {
          this.prevY = y
          this.hasPrev = true
          continue
        }
        this.phase += 16000
        if (this.phase >= sampleRate) {
          this.phase -= sampleRate
          const frac = 1 - this.phase / 16000
          this._emit(this.prevY + (y - this.prevY) * frac)
        }
        this.prevY = y
      }
    }
    return true
  }
}

registerProcessor('trend-pcm-capture', TrendCapture)
