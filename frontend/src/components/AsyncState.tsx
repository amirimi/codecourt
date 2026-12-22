import {useState} from 'react'
import {createPortal} from 'react-dom'
import {Button, Spinner, Stack} from '@primer/react'
import {useLocation} from 'react-router-dom'
import {InternalLink} from './InternalLink'
import {routeRegisterClass} from '../layout'
import {publicDocumentShown} from '../publicDocument'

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

function Retry() {
  return <Button onClick={() => window.location.reload()}>Try again</Button>
}

/** What went wrong, above the page the server wrote, which stays readable. */
function PublicFailure({error}: {error: Error}) {
  return createPortal(
    <div className="public-failure" role="alert">
      <p>This page could not be made interactive. {error.message}</p>
      <Retry />
    </div>,
    document.body,
  )
}

export function Failure({error}: {error: Error}) {
  const location = useLocation()
  const [overPublicPage] = useState(publicDocumentShown)
  if (overPublicPage) return <PublicFailure error={error} />
  return (
    <main className={`async-state ${routeRegisterClass(location.pathname)}`} role="alert">
      <Stack align="center" gap="condensed">
        <p className="eyebrow">Request failed</p>
        <h1 className="display display-medium">That view could not be loaded.</h1>
        <p>{error.message}</p>
        <Retry />
        <WayOut />
      </Stack>
    </main>
  )
}

export function WayOut() {
  return (
    <p className="way-out">
      <InternalLink to="/">Home</InternalLink> · <InternalLink to="/journeys">Journeys</InternalLink> ·{' '}
      <InternalLink to="/history">History</InternalLink>
    </p>
  )
}
