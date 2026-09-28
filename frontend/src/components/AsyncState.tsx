import {Spinner, Stack} from '@primer/react'
import {useLocation} from 'react-router-dom'
import {InternalLink} from './InternalLink'
import {routeRegisterClass} from '../layout'

export function Loading({label = 'Loading'}: {label?: string}) {
  const location = useLocation()
  return (
    <main className={`async-state ${routeRegisterClass(location.pathname)}`} aria-busy="true">
      <Stack align="center" gap="condensed">
        <Spinner size="large" />
        <p>{label}…</p>
      </Stack>
    </main>
  )
}

export function Failure({error}: {error: Error}) {
  const location = useLocation()
  return (
    <main className={`async-state ${routeRegisterClass(location.pathname)}`} role="alert">
      <Stack align="center" gap="condensed">
        <p className="eyebrow">REQUEST FAILED</p>
        <h1 className="display display-medium">That view could not be loaded.</h1>
        <p>{error.message}</p>
        <WayOut />
      </Stack>
    </main>
  )
}

export function WayOut() {
  return (
    <p className="way-out">
      <InternalLink to="/">Home</InternalLink> · <InternalLink to="/archive">Practice</InternalLink> ·{' '}
      <InternalLink to="/investigate">Investigate</InternalLink> · <InternalLink to="/history">History</InternalLink>
    </p>
  )
}
