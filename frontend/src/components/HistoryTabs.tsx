import {PageTabs, type PageTab} from './PageTabs'

const HISTORY_TABS: readonly PageTab[] = [
  {to: '/history', label: 'Activity'},
  {to: '/patterns', label: 'Patterns'},
]

const PATHS = {activity: '/history', patterns: '/patterns'}

export function HistoryTabs({active}: {active: 'activity' | 'patterns'}) {
  return <PageTabs label="History views" tabs={HISTORY_TABS} current={PATHS[active]} />
}
