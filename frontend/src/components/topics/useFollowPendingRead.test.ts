import {renderHook} from '@testing-library/react'
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest'
import {FOLLOW_INTERVAL_MS, FOLLOW_LIMIT, useFollowPendingRead} from './useFollowPendingRead'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('following a dependency read still in progress', () => {
  it('asks again every two seconds while the read is pending', () => {
    const refresh = vi.fn()
    renderHook(() => useFollowPendingRead(true, refresh))
    vi.advanceTimersByTime(FOLLOW_INTERVAL_MS * 3)
    expect(refresh).toHaveBeenCalledTimes(3)
  })

  it('stops after twenty seconds even if the read never finishes', () => {
    const refresh = vi.fn()
    renderHook(() => useFollowPendingRead(true, refresh))
    vi.advanceTimersByTime(FOLLOW_INTERVAL_MS * (FOLLOW_LIMIT + 5))
    expect(refresh).toHaveBeenCalledTimes(FOLLOW_LIMIT)
  })

  it('asks nothing once the read is done', () => {
    const refresh = vi.fn()
    const {rerender} = renderHook(({pending}) => useFollowPendingRead(pending, refresh), {initialProps: {pending: true}})
    vi.advanceTimersByTime(FOLLOW_INTERVAL_MS)
    rerender({pending: false})
    vi.advanceTimersByTime(FOLLOW_INTERVAL_MS * 5)
    expect(refresh).toHaveBeenCalledTimes(1)
  })
})
