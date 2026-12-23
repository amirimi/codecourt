import {GearIcon, HistoryIcon} from '@primer/octicons-react'
import {useLocation} from 'react-router-dom'
import {activeSection, isToolRoute, type Section} from '../layout'
import {InternalLink} from './InternalLink'
import {useMoreToTheRight} from '../useMoreToTheRight'
import {AccountControl} from './account/AccountControl'
import {useIdentity} from '../identity/IdentityProvider'

/** The places a person deliberately goes. The logo is the only way Home, and the account menu holds the rest. */
const destinations: Array<{path: string; label: string; section: Section}> = [
  {path: '/journeys', label: 'Journeys', section: 'journeys'},
]

function iconClass(on: boolean) {
  if (on) return 'chrome-nav-link chrome-nav-icon on'
  return 'chrome-nav-link chrome-nav-icon'
}

export function AppHeader() {
  const location = useLocation()
  const tool = isToolRoute(location.pathname)
  const active = activeSection(location.pathname)
  const {row: nav, more} = useMoreToTheRight()
  const {me} = useIdentity()
  let moreMarker: string | undefined
  if (more) moreMarker = ''

  return (
    <header className={`chrome ${tool ? 'chrome--tool' : 'chrome--publication'}`}>
      <InternalLink to="/" className="home-link" label="CodeCourt home">
        <svg width="135" height="20" aria-hidden="true">
          <use href="/logo.svg#logo" />
        </svg>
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
      </nav>
      <div className="chrome-tools">
        {me.account === null && (
          <>
            <InternalLink to="/history" className={iconClass(active === 'history')} ariaCurrent={active === 'history'} label="History">
              <HistoryIcon size={16} />
            </InternalLink>
            <InternalLink to="/settings" className={iconClass(active === 'settings')} ariaCurrent={active === 'settings'} label="Settings">
              <GearIcon size={16} />
            </InternalLink>
          </>
        )}
        <AccountControl />
      </div>
    </header>
  )
}
