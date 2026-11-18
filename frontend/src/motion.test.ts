import {afterEach, describe, expect, it, vi} from 'vitest'
import {SUBMIT_MS, submissionPause} from './motion'

function prefersReducedMotion(reduce: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({matches: reduce}) as unknown as typeof window.matchMedia
}

afterEach(() => {
  vi.useRealTimers()
})

describe('the submission', () => {
  it('plays for about 600 ms', async () => {
    vi.useFakeTimers()
    prefersReducedMotion(false)
    let done = false
    void submissionPause().then(() => {
      done = true
    })
    await vi.advanceTimersByTimeAsync(SUBMIT_MS - 1)
    expect(done).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    expect(done).toBe(true)
    expect(SUBMIT_MS).toBeLessThanOrEqual(600)
  })

  it('plays nothing for a reader who prefers reduced motion', async () => {
    vi.useFakeTimers()
    prefersReducedMotion(true)
    let done = false
    void submissionPause().then(() => {
      done = true
    })
    await vi.advanceTimersByTimeAsync(0)
    expect(done).toBe(true)
  })
})
