import { QrCodeIcon } from 'lucide-react'
import { useQrPreview } from '../qrPreview'

const CORNERS = ['tl', 'tr', 'bl', 'br']

// What the kiosk's camera sees while it reads a QR code, mirrored like a mirror, inside four
// corner brackets that flash green when a code was read.
export function CameraPreview({ label }: { label?: string }) {
  const { src, fresh, flashing } = useQrPreview()
  return (
    <div
      className="camera-preview"
      data-flash={flashing ? 'true' : 'false'}
      role={label ? 'img' : undefined}
      aria-label={label}
    >
      {fresh && src ? (
        <img
          className="camera-preview-image"
          src={src}
          alt=""
          draggable={false}
          style={{ transform: 'scaleX(-1)' }}
        />
      ) : (
        <div className="camera-preview-placeholder">
          <QrCodeIcon aria-hidden="true" />
        </div>
      )}
      {CORNERS.map((corner) => (
        <span key={corner} className="camera-preview-corner" data-corner={corner} />
      ))}
    </div>
  )
}
