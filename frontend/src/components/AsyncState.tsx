import {Spinner} from '@primer/react'

export function Loading({label = 'Loading'}: {label?: string}) {
  return (
    <main className="async-state" aria-busy="true">
      <Spinner size="large" />
      <p>{label}…</p>
    </main>
  )
}

export function Failure({error}: {error: Error}) {
  return (
    <main className="async-state" role="alert">
      <p className="eyebrow">REQUEST FAILED</p>
      <h1>That view could not be loaded.</h1>
      <p>{error.message}</p>
    </main>
  )
}
