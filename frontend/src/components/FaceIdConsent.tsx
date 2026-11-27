import { Button } from '@/components/ui/button'
import { UserRoundX } from 'lucide-react'
import { canAgree, FACE_ID_NAME_MAX, memberInitial } from '../faceId'
import { usePreferences } from '../usePreferences'

export function FaceIdConsent({
  open,
  name,
  busy,
  error,
  onNameChange,
  onAgree,
  onDecline,
}: {
  open: boolean
  name: string
  busy: boolean
  error: string
  onNameChange: (name: string) => void
  onAgree: () => void
  onDecline: () => void
}) {
  const { t } = usePreferences()
  if (!open) return null
  return (
    <div className="face-id-consent fixed inset-0 flex items-center justify-center bg-black/30 p-4">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="face-id-title"
        className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl"
      >
        <h2 id="face-id-title" className="text-xl font-semibold">
          {t('Lần sau Trend nhớ bạn nhé?')}
        </h2>
        <p className="mt-3 text-sm">
          {t(
            'Trend lưu tên bạn, dãy số đặc trưng khuôn mặt (không lưu ảnh) và các món bạn đã đặt.',
          )}
        </p>
        <p className="mt-2 text-sm">
          {t(
            'Dãy số khuôn mặt chỉ lưu trên máy kiosk này, có mã hóa. Tên và món bạn hay gọi được gửi cho trợ lý AI của Trend để trò chuyện với bạn.',
          )}
        </p>
        <p className="mt-2 text-sm">
          {t(
            'Tự xóa sau 12 tháng nếu bạn không ghé. Muốn xóa ngay: nói “xóa dữ liệu của tôi” hoặc chạm Quên tôi.',
          )}
        </p>
        <label className="mt-4 block text-sm font-medium" htmlFor="face-id-name">
          {t('Tên của bạn')}
        </label>
        <input
          id="face-id-name"
          className="mt-1 w-full rounded-lg border px-3 py-2"
          value={name}
          maxLength={FACE_ID_NAME_MAX}
          onChange={(event) => onNameChange(event.target.value)}
        />
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
        <div className="mt-5 flex justify-end gap-3">
          <Button variant="outline" onClick={onDecline} disabled={busy}>
            {t('Không')}
          </Button>
          <Button data-face-id-agree="true" onClick={onAgree} disabled={busy || !canAgree(name)}>
            {t('Đồng ý')}
          </Button>
        </div>
      </section>
    </div>
  )
}

// The recognised guest in the top bar, like a loyalty-member chip: a yellow circle with the
// first letter, the name, and a small red "Quên tôi" action under it.
export function FaceIdMember({ name, onForget }: { name: string; onForget: () => void }) {
  const { t } = usePreferences()
  if (!name.trim()) return null
  return (
    <div className="face-id-member" role="group" aria-label={t('Khách quen') + ': ' + name}>
      <span className="face-id-member-avatar" aria-hidden="true">
        {memberInitial(name)}
      </span>
      <span className="face-id-member-text">
        <span className="face-id-member-name">{name}</span>
        <button
          type="button"
          className="face-id-member-forget"
          onClick={onForget}
          data-face-id-forget="true"
        >
          <UserRoundX size={10} aria-hidden="true" />
          {t('Quên tôi')}
        </button>
      </span>
    </div>
  )
}
