export type SettingsSection = 'account' | 'topics' | 'data'

export const SETTINGS_SECTIONS: Array<{key: SettingsSection; path: string; label: string}> = [
  {key: 'account', path: '/settings', label: 'Account'},
  {key: 'topics', path: '/settings/topics', label: 'Topics'},
  {key: 'data', path: '/settings/data', label: 'Data and privacy'},
]

export function sectionAt(pathname: string): SettingsSection {
  const trimmed = pathname.replace(/\/+$/, '')
  return SETTINGS_SECTIONS.find((section) => section.path === trimmed)?.key ?? 'account'
}

export function sectionLabel(key: SettingsSection) {
  const found = SETTINGS_SECTIONS.find((section) => section.key === key)
  if (!found) throw new Error(`Unknown settings section ${key}.`)
  return found.label
}
