export type SettingsSection = 'account' | 'connections' | 'topics' | 'data' | 'stack'

export const SETTINGS_SECTIONS: Array<{key: SettingsSection; path: string; label: string}> = [
  {key: 'account', path: '/settings', label: 'Account'},
  {key: 'connections', path: '/settings/connections', label: 'Connections'},
  {key: 'topics', path: '/settings/topics', label: 'Topics'},
  {key: 'data', path: '/settings/data', label: 'Data and privacy'},
  {key: 'stack', path: '/settings/stack', label: 'Stack'},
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
