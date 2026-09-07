import {Button} from '@primer/react'
import {CodeReviewIcon, GearIcon, GraphIcon, ListUnorderedIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'

const destinations = [
  {path: '/archive', label: 'Archive', icon: ListUnorderedIcon},
  {path: '/personal', label: 'Personal', icon: GraphIcon},
  {path: '/settings', label: 'Settings', icon: GearIcon},
]

export function AppHeader() {
  const navigate = useNavigate()
  const location = useLocation()
  const tool = location.pathname.startsWith('/items/')

  return (
    <header className={`site-header ${tool ? 'site-header--tool' : 'site-header--publication'}`}>
      <Button
        variant="invisible"
        leadingVisual={CodeReviewIcon}
        onClick={() => navigate('/weekly')}
        aria-label="LiCode weekly feed"
      >
        LiCode
      </Button>
      <nav aria-label="Primary navigation">
        {destinations.map(({path, label, icon: Icon}) => (
          <Button
            key={path}
            leadingVisual={Icon}
            variant="invisible"
            aria-current={location.pathname === path ? 'page' : undefined}
            onClick={() => navigate(path)}
          >
            {label}
          </Button>
        ))}
      </nav>
    </header>
  )
}
