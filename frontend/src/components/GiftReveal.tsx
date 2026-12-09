import { useEffect, useRef, useState } from 'react'
import { usePreferences } from '../usePreferences'
import { BOX_OPEN_MS, GIFT_LINE, GIFT_REVEAL_MS, TICKET_MS, ticketText } from '../giftReveal'
import type { Gift } from '../types'
import './gift-reveal.css'

type Phase = 'closed' | 'open' | 'ticket'

// The gift pop-up after a paid order: a closed box, the open box, then the ticket with the
// gift's name. It closes by itself at GIFT_REVEAL_MS, or on a touch.
export function GiftReveal({ gift, onClose }: { gift: Gift; onClose: () => void }) {
  const { t } = usePreferences()
  const [phase, setPhase] = useState<Phase>('closed')
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })
  useEffect(() => {
    const timers = [
      setTimeout(() => setPhase('open'), BOX_OPEN_MS),
      setTimeout(() => setPhase('ticket'), TICKET_MS),
      setTimeout(() => close.current(), GIFT_REVEAL_MS),
    ]
    return () => timers.forEach(clearTimeout)
  }, [])
  const line = t(GIFT_LINE)
  const text = ticketText(gift, t)
  return (
    <div
      className="gift-reveal"
      role="dialog"
      aria-modal="true"
      aria-label={line}
      onClick={onClose}
    >
      {phase === 'ticket' ? (
        <>
          <div className="gift-ticket">
            <img src="/gift/ticket.webp" alt="" draggable={false} />
            {/* The ticket's white part: 30 % to 92 % across, 31 % to 73 % down. */}
            <div className="gift-ticket-text">
              <strong>{t(text.title)}</strong>
              <span>{t(text.detail)}</span>
            </div>
          </div>
          <p className="gift-line">{line}</p>
        </>
      ) : (
        <img
          key={phase}
          className={'gift-box gift-box-' + phase}
          src={phase === 'closed' ? '/gift/box-closed.webp' : '/gift/box-open.webp'}
          alt=""
          draggable={false}
        />
      )}
    </div>
  )
}
