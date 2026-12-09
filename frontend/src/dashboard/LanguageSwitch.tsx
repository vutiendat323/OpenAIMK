import { usePreferences } from '../usePreferences'
import type { Language } from '../usePreferences'
import { ToggleGroup, ToggleGroupItem } from './ui/toggle-group'

const choices = [
  ['vi', 'Tiếng Việt'],
  ['en', 'English'],
] as const

export function LanguageSwitch() {
  const { language, setLanguage, t } = usePreferences()
  return (
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      spacing={0}
      value={language}
      // Pressing the chosen one again sends '', which would leave no language.
      onValueChange={(next) => next && setLanguage(next as Language)}
      aria-label={t('Ngôn ngữ')}
    >
      {choices.map(([value, name]) => (
        <ToggleGroupItem
          key={value}
          value={value}
          lang={value}
          className="data-[state=on]:bg-primary data-[state=on]:text-primary-foreground"
        >
          {name}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
