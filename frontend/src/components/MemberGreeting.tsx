import { CircleDollarSign, Star } from 'lucide-react'
import { usePreferences } from '../usePreferences'
import type { Member } from '../types'

/**
 * The menu's greeting once a member is known (owner 2026-11-28, like KFC's "Chào Phong · MEMBER"):
 * their name, points, Xu and tier. A masked label ("Thành viên ···123") is never shown here.
 */
export function MemberGreeting({ member }: { member: Member | null }) {
  const { t } = usePreferences()
  if (!member) return null
  const named = !member.label.startsWith('Thành viên')
  return (
    <section className="member-greeting" aria-label={t('Thành viên')}>
      <p className="member-greeting-hello">
        {named ? `${t('Chào')} ${member.label}` : t('Chào bạn')}
      </p>
      <p className="member-greeting-meta">
        <span className="member-greeting-points">
          <Star aria-hidden="true" />
          {member.points.toLocaleString('vi-VN')}
          <span className="sr-only"> {t('điểm')}</span>
        </span>
        {member.xu !== undefined && (
          <span className="member-greeting-points member-greeting-xu">
            <CircleDollarSign aria-hidden="true" />
            {`${member.xu.toLocaleString('vi-VN')} Xu`}
          </span>
        )}
        <span className="member-greeting-tier">{t('THÀNH VIÊN')}</span>
      </p>
    </section>
  )
}
