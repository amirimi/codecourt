import {act, fireEvent, render, screen} from '@testing-library/react'
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest'
import {IdentityContext, type Identity} from '../../identity/IdentityProvider'
import type {Notice} from '../../identity/types'
import {IdentityNotice, NOTICE_MS} from './IdentityNotice'

vi.mock('@primer/react', async () => {
  const React = await import('react')
  return {
    Banner: ({title}: {title: string}) => React.createElement('div', null, title),
  }
})

function show(notice: Notice) {
  const dismissNotice = vi.fn()
  const identity = {notice, dismissNotice} as unknown as Identity
  render(
    <IdentityContext.Provider value={identity}>
      <IdentityNotice />
    </IdentityContext.Provider>,
  )
  return dismissNotice
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('the account notice', () => {
  it('closes a sign-in confirmation by itself', () => {
    const dismiss = show({variant: 'success', title: 'Signed in.', description: ''})
    act(() => vi.advanceTimersByTime(NOTICE_MS - 1))
    expect(dismiss).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(1))
    expect(dismiss).toHaveBeenCalledOnce()
  })

  it('waits while the reader is pointing at it, and closes after they leave', () => {
    const dismiss = show({variant: 'info', title: 'Sign-in was cancelled.', description: ''})
    fireEvent.mouseEnter(screen.getByText('Sign-in was cancelled.').closest('.identity-notice')!)
    act(() => vi.advanceTimersByTime(NOTICE_MS * 2))
    expect(dismiss).not.toHaveBeenCalled()
    fireEvent.mouseLeave(screen.getByText('Sign-in was cancelled.').closest('.identity-notice')!)
    act(() => vi.advanceTimersByTime(NOTICE_MS))
    expect(dismiss).toHaveBeenCalledOnce()
  })

  it('keeps a warning or a failure until it is dismissed', () => {
    const dismiss = show({variant: 'critical', title: 'Sign-in did not complete.', description: ''})
    act(() => vi.advanceTimersByTime(NOTICE_MS * 3))
    expect(dismiss).not.toHaveBeenCalled()
  })
})
