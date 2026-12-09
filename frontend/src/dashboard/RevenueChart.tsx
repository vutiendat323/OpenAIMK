import { useEffect, useRef, useState } from 'react'
import { money } from '../api'
import { usePreferences } from '../usePreferences'
import { barHeights, orderCount } from './data'

const PLOT = 160 // height of the tallest bar
const TOP = 6 // room for the dot on the largest value
const BOTTOM = 20 // room for the day or hour labels
const MIN_SLOT = 6 // a year of days scrolls sideways instead of merging
const LABEL_ROOM = 44

export type Bar = { key: string; label: string; value: number; orders: number }

/** Revenue over the days or hours, as an area; the numbers are also in the table below it. */
export function RevenueChart({ bars }: { bars: Bar[] }) {
  const { language, t } = usePreferences()
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  const [selected, setSelected] = useState<number | null>(null)

  useEffect(() => {
    if (!box.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])

  // A long range opens at its latest day, not at an empty start.
  useEffect(() => {
    if (box.current) box.current.scrollLeft = box.current.scrollWidth
  }, [bars.length, width])

  const chartWidth = Math.max(width, bars.length * MIN_SLOT)
  const slot = chartWidth / Math.max(1, bars.length)
  const every = Math.ceil(LABEL_ROOM / slot)
  const base = TOP + PLOT
  const heights = barHeights(
    bars.map((bar) => bar.value),
    PLOT,
  )
  // Straight segments through the middle of each column: a curve could dip below zero.
  const points = heights.map((height, index) => [index * slot + slot / 2, base - height])
  const line = points.map(([x, y], index) => `${index ? 'L' : 'M'}${x},${y}`).join('')
  const area = points.length
    ? `${line}L${points[points.length - 1][0]},${base}L${points[0][0]},${base}Z`
    : ''
  const describe = (bar: Bar) =>
    `${bar.label}: ${money(bar.value)} · ${orderCount(bar.orders, language, t)}`
  const chosen = selected === null ? undefined : bars[selected]

  return (
    <figure className="dash-chart">
      {/* Outside the scrolling part, so that the scale stays in sight. */}
      <p className="dash-chart-max">{money(Math.max(0, ...bars.map((bar) => bar.value)))}</p>
      <div ref={box} className="dash-chart-scroll">
        <svg
          width={chartWidth}
          height={base + BOTTOM}
          role="img"
          aria-label={t('Biểu đồ doanh thu')}
        >
          <defs>
            <linearGradient id="dash-area-fill" x1="0" y1="0" x2="0" y2="1">
              <stop className="dash-area-top" offset="5%" />
              <stop className="dash-area-bottom" offset="95%" />
            </linearGradient>
          </defs>
          {[TOP, TOP + PLOT / 2, base].map((y) => (
            <line key={y} className="dash-grid" x1="0" x2={chartWidth} y1={y} y2={y} />
          ))}
          <path className="dash-area" d={area} />
          <path className="dash-line" d={line} />
          {bars.map((bar, index) => (
            <g key={bar.key} className={index === selected ? 'dash-column chosen' : 'dash-column'}>
              {/* Under its point when the column is wide enough, else from its left edge. */}
              {index % every === 0 && (
                <text
                  className="dash-axis"
                  x={index * slot + (slot >= LABEL_ROOM ? slot / 2 : 0)}
                  textAnchor={slot >= LABEL_ROOM ? 'middle' : 'start'}
                  y={base + 14}
                >
                  {bar.label}
                </text>
              )}
              {/* The whole column answers to a touch, not only the line. */}
              <rect
                x={index * slot}
                y={TOP}
                width={slot}
                height={PLOT}
                onClick={() => setSelected(index)}
                onPointerEnter={() => setSelected(index)}
              >
                <title>{describe(bar)}</title>
              </rect>
            </g>
          ))}
          {selected !== null && points[selected] && (
            <circle className="dash-dot" cx={points[selected][0]} cy={points[selected][1]} r="4" />
          )}
        </svg>
      </div>
      <figcaption aria-live="polite">
        {chosen ? describe(chosen) : t('Chạm vào biểu đồ để xem số tiền.')}
      </figcaption>
    </figure>
  )
}
