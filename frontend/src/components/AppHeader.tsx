import {useCallback, useEffect, useRef, useState} from 'react'
import {GearIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'
import {activeSection, isToolRoute, type Section} from '../layout'
import {InternalLink} from './InternalLink'
import {SoonToast} from './SoonToast'
import {AccountControl} from './account/AccountControl'

const TEAM_SOON = 'Team comparisons are releasing soon.'
export const TEAM_SOON_STATE = {soon: 'team'}

function routedFromTeam(state: unknown) {
  return typeof state === 'object' && state !== null && 'soon' in state && state.soon === 'team'
}

const destinations: Array<{path: string; label: string; section: Section}> = [
  {path: '/', label: 'Home', section: 'home'},
  {path: '/archive', label: 'Practice', section: 'practice'},
  {path: '/investigate', label: 'Investigate', section: 'investigate'},
  {path: '/history', label: 'History', section: 'history'},
]

/** Whether a scrolling row hides more of itself past its right edge, kept current as it scrolls or resizes. */
function useMoreToTheRight() {
  const row = useRef<HTMLElement>(null)
  const [more, setMore] = useState(false)

  useEffect(() => {
    const element = row.current
    if (!element) return
    const measure = () => setMore(element.scrollLeft + element.clientWidth < element.scrollWidth - 1)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    element.addEventListener('scroll', measure, {passive: true})
    return () => {
      observer.disconnect()
      element.removeEventListener('scroll', measure)
    }
  }, [])

  return {row, more}
}

export function AppHeader() {
  const location = useLocation()
  const navigate = useNavigate()
  const tool = isToolRoute(location.pathname)
  const active = activeSection(location.pathname)
  const [teamSoon, setTeamSoon] = useState(false)
  const hideTeamSoon = useCallback(() => setTeamSoon(false), [])
  const {row: nav, more} = useMoreToTheRight()
  let moreMarker: string | undefined
  if (more) moreMarker = ''

  useEffect(() => {
    if (!routedFromTeam(location.state)) return
    setTeamSoon(true)
    navigate({pathname: location.pathname, search: location.search}, {replace: true, state: null})
  }, [location.state])

  return (
    <header className={`chrome ${tool ? 'chrome--tool' : 'chrome--publication'}`}>
      <InternalLink to="/" className="wordmark">
        li<span>/</span>code
      </InternalLink>
      <nav className="chrome-nav" aria-label="Primary navigation" ref={nav} data-more={moreMarker}>
        {destinations.map(({path, label, section}) => (
          <InternalLink
            key={path}
            to={path}
            className={active === section ? 'chrome-nav-link on' : 'chrome-nav-link'}
            ariaCurrent={active === section}
          >
            {label}
          </InternalLink>
        ))}
        <button type="button" className="chrome-nav-link chrome-nav-button" onClick={() => setTeamSoon(true)}>
          Team
        </button>
      </nav>
      <div className="chrome-tools">
        <InternalLink
          to="/settings"
          className={active === 'settings' ? 'chrome-nav-link chrome-nav-icon on' : 'chrome-nav-link chrome-nav-icon'}
          ariaCurrent={active === 'settings'}
          label="Settings"
        >
          <GearIcon size={16} />
        </InternalLink>
        <AccountControl />
      </div>
      {teamSoon && <SoonToast message={TEAM_SOON} onDismiss={hideTeamSoon} />}
    </header>
  )
}
