import { Input } from '../components/ui/input'
import { usePreferences } from '../usePreferences'
import type { RangeChoice } from './data'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select'
import { ToggleGroup, ToggleGroupItem } from './ui/toggle-group'

const presets = [
  ['today', 'Hôm nay'],
  ['week', '7 ngày'],
  ['month', 'Tháng này'],
  ['custom', 'Chọn ngày'],
] as const

/** The dates to report: buttons, or a drop-down when `compact` (beside other filters). */
export function RangePicker({
  choice,
  onChange,
  compact = false,
}: {
  choice: RangeChoice
  onChange: (choice: RangeChoice) => void
  compact?: boolean
}) {
  const { t } = usePreferences()
  // A toggle group answers '' when the chosen item is pressed again: nothing changed.
  const pick = (preset: string) => {
    if (preset) onChange({ ...choice, preset: preset as RangeChoice['preset'] })
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {compact ? (
        <Select value={choice.preset} onValueChange={pick}>
          <SelectTrigger aria-label={t('Khoảng ngày')}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent position="popper">
            {presets.map(([preset, label]) => (
              <SelectItem key={preset} value={preset}>
                {t(label)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <ToggleGroup
          type="single"
          variant="outline"
          spacing={0}
          aria-label={t('Khoảng ngày')}
          value={choice.preset}
          onValueChange={pick}
        >
          {presets.map(([preset, label]) => (
            <ToggleGroupItem
              key={preset}
              value={preset}
              className="data-[state=on]:bg-primary data-[state=on]:text-primary-foreground"
            >
              {t(label)}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}
      {choice.preset === 'custom' &&
        (['from', 'to'] as const).map((end) => (
          <label key={end} className="flex items-center gap-1 text-sm">
            {t(end === 'from' ? 'Từ' : 'Đến')}
            <Input
              className="w-auto"
              type="date"
              value={choice.custom[end]}
              onChange={(event) =>
                onChange({ ...choice, custom: { ...choice.custom, [end]: event.target.value } })
              }
            />
          </label>
        ))}
    </div>
  )
}
