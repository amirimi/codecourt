import {IconButton} from '@primer/react'
import {GearIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'
import {isToolRoute} from '../layout'
import {InternalLink} from './InternalLink'

const destinations = [
  {path: '/', label: 'Today'},
  {path: '/checks', label: 'Checks'},
  {path: '/patterns', label: 'Patterns'},
  {path: '/team', label: 'Team'},
]

export function AppHeader() {
  const navigate = useNavigate()
  const location = useLocation()
  const tool = isToolRoute(location.pathname)

  return (
    <header className={`chrome ${tool ? 'chrome--tool' : 'chrome--publication'}`}>
      <InternalLink to="/" className="wordmark">
        li<span>/</span>code
      </InternalLink>
      <nav className="chrome-nav" aria-label="Primary navigation">
        {destinations.map(({path, label}) => (
          <InternalLink
            key={path}
            to={path}
            className={location.pathname === path ? 'chrome-nav-link on' : 'chrome-nav-link'}
          >
            {label}
          </InternalLink>
        ))}
        <IconButton
          size="small"
          variant="invisible"
          icon={GearIcon}
          aria-label="Settings"
          onClick={() => navigate('/settings')}
        />
      </nav>
    </header>
  )
}
