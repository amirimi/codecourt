import type {ReactNode} from 'react'
import {ErrorBoundary} from '@sentry/react'
import {Failure} from './AsyncState'

function crashed(error: unknown) {
  if (error instanceof Error) return error
  return new Error('This page stopped working. Reload it to continue.')
}

/** A screen that crashes while rendering shows the failure page, and the crash is reported once if monitoring is on. */
export function CrashBoundary({children}: {children: ReactNode}) {
  return <ErrorBoundary fallback={({error}) => <Failure error={crashed(error)} />}>{children}</ErrorBoundary>
}
