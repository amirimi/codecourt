import {Button, Stack} from '@primer/react'
import type {RuntimeState} from '../../runtime/controller'

const MEGABYTE = 1_000_000

export function runtimeReady(state: RuntimeState) {
  return state.stage === 'ready'
}

export function runtimeLine(state: RuntimeState): string | null {
  switch (state.stage) {
    case 'idle':
      return 'Preparing Python…'
    case 'downloading':
      return `Preparing Python… ${(state.received / MEGABYTE).toFixed(1)} of ${(state.total / MEGABYTE).toFixed(1)} MB`
    case 'verifying':
      return 'Preparing Python… checking the files'
    case 'starting':
      return 'Preparing Python… starting the interpreter'
    case 'ready':
    case 'running':
      return null
    case 'unsupported':
      return 'Checks run in your browser and need JavaScript Promise Integration (Chrome or Edge 137, Firefox 153, Safari 27 or later). This browser cannot run them.'
    case 'failed':
      return `LiCode could not prepare Python. ${state.detail}`
  }
}

/** One line saying what stands between the engineer and a run, with Retry when preparing Python failed. */
export function RuntimeStatus({state, onRetry}: {state: RuntimeState; onRetry: () => void}) {
  const line = runtimeLine(state)
  if (line === null) return null
  return (
    <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap" className="runtime-status">
      <p className="note" role="status">
        {line}
      </p>
      {state.stage === 'failed' && (
        <Button size="small" onClick={onRetry}>
          Retry
        </Button>
      )}
    </Stack>
  )
}
