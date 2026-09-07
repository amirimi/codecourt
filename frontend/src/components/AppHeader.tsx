import {Button, Stack, Text} from '@primer/react'
import {GearIcon, GraphIcon, ListUnorderedIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'
import {isToolRoute} from '../layout'

const destinations = [
  {path: '/archive', label: 'Archive', icon: ListUnorderedIcon},
  {path: '/personal', label: 'Personal', icon: GraphIcon},
  {path: '/settings', label: 'Settings', icon: GearIcon},
]

export function AppHeader() {
  const navigate = useNavigate()
  const location = useLocation()
  const tool = isToolRoute(location.pathname)

  return (
    <header className={`site-header ${tool ? 'site-header--tool' : 'site-header--publication'}`}>
      <Stack direction="horizontal" align="center" justify="space-between" gap="normal">
        <Button variant="invisible" onClick={() => navigate('/')} aria-label="LiCode home">
          <Text className="wordmark">LiCode</Text>
        </Button>
        <Stack as="nav" direction="horizontal" gap="none" aria-label="Primary navigation">
          {destinations.map(({path, label, icon: Icon}) => (
            <Button
              key={path}
              leadingVisual={Icon}
              variant="invisible"
              aria-label={label}
              aria-current={location.pathname === path ? 'page' : undefined}
              onClick={() => navigate(path)}
            >
              <span className="site-nav-label">{label}</span>
            </Button>
          ))}
        </Stack>
      </Stack>
    </header>
  )
}
