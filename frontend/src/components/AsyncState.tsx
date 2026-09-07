import {Spinner, Stack} from '@primer/react'

export function Loading({label = 'Loading'}: {label?: string}) {
  return (
    <main className="async-state" aria-busy="true">
      <Stack align="center" gap="condensed">
        <Spinner size="large" />
        <p>{label}…</p>
      </Stack>
    </main>
  )
}

export function Failure({error}: {error: Error}) {
  return (
    <main className="async-state" role="alert">
      <Stack align="center" gap="condensed">
        <p className="eyebrow">REQUEST FAILED</p>
        <h1 className="display display-medium">That view could not be loaded.</h1>
        <p>{error.message}</p>
      </Stack>
    </main>
  )
}
