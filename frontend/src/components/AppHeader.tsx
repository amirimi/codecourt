import {Button, Stack, Text} from '@primer/react'
import {GearIcon, GraphIcon, ListUnorderedIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'

const destinations = [
  {path: '/archive', label: 'Archive', icon: ListUnorderedIcon},
  {path: '/personal', label: 'Personal', icon: GraphIcon},
  {path: '/settings', label: 'Settings', icon: GearIcon},
]

const toolRoute = /^\/items\/[^/]+$/

export function AppHeader() {
  const navigate = useNavigate()
  const location = useLocation()
  const tool = toolRoute.test(location.pathname)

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
              aria-current={location.pathname === path ? 'page' : undefined}
              onClick={() => navigate(path)}
            >
              {label}
            </Button>
          ))}
        </Stack>
      </Stack>
    </header>
  )
}
