import {InternalLink} from './InternalLink'

export function HistoryTabs({active}: {active: 'activity' | 'patterns'}) {
  return (
    <nav className="history-tabs" aria-label="History views">
      <InternalLink to="/history" className={active === 'activity' ? 'history-tab on' : 'history-tab'} ariaCurrent={active === 'activity'}>
        Activity
      </InternalLink>
      <InternalLink to="/patterns" className={active === 'patterns' ? 'history-tab on' : 'history-tab'} ariaCurrent={active === 'patterns'}>
        Patterns
      </InternalLink>
    </nav>
  )
}
