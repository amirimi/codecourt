import {act, renderHook} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import {useSaveLatest} from './useSaveLatest'

interface Answer {
  succeed: () => void
  fail: () => void
}

function sender() {
  const answers: Answer[] = []
  const send = vi.fn(
    (_value: string) =>
      new Promise<void>((resolve, reject) => {
        answers.push({succeed: resolve, fail: () => reject(new Error('refused'))})
      }),
  )
  return {send, answers}
}

async function answering(run: () => void) {
  await act(async () => {
    run()
  })
}

describe('saving the latest value', () => {
  it('sends a change at once', () => {
    const {send} = sender()
    const {result} = renderHook(() => useSaveLatest(send))
    act(() => result.current.save('first'))
    expect(send).toHaveBeenCalledTimes(1)
    expect(send).toHaveBeenCalledWith('first')
  })

  it('holds only the latest value while a request is in flight, and sends it when that request answers', async () => {
    const {send, answers} = sender()
    const {result} = renderHook(() => useSaveLatest(send))
    act(() => {
      for (const value of ['one', 'two', 'three', 'four', 'five']) result.current.save(value)
    })
    expect(send.mock.calls).toEqual([['one']])
    await answering(() => answers[0].succeed())
    expect(send.mock.calls).toEqual([['one'], ['five']])
    await answering(() => answers[1].succeed())
    expect(send).toHaveBeenCalledTimes(2)
    expect(result.current.failed).toBe(false)
  })

  it('reports a failure, and trying again sends the latest value and clears it', async () => {
    const {send, answers} = sender()
    const {result} = renderHook(() => useSaveLatest(send))
    act(() => result.current.save('first'))
    await answering(() => answers[0].fail())
    expect(result.current.failed).toBe(true)
    act(() => result.current.retry())
    expect(send).toHaveBeenLastCalledWith('first')
    await answering(() => answers[1].succeed())
    expect(result.current.failed).toBe(false)
  })

  it('clears a failure when a later change is saved', async () => {
    const {send, answers} = sender()
    const {result} = renderHook(() => useSaveLatest(send))
    act(() => result.current.save('first'))
    await answering(() => answers[0].fail())
    act(() => result.current.save('second'))
    expect(send).toHaveBeenLastCalledWith('second')
    await answering(() => answers[1].succeed())
    expect(result.current.failed).toBe(false)
  })

  it('sends the waiting value after a failure, and ends clear when it succeeds', async () => {
    const {send, answers} = sender()
    const {result} = renderHook(() => useSaveLatest(send))
    act(() => {
      result.current.save('first')
      result.current.save('second')
    })
    await answering(() => answers[0].fail())
    expect(send).toHaveBeenLastCalledWith('second')
    await answering(() => answers[1].succeed())
    expect(result.current.failed).toBe(false)
  })

  it('finishes sending after the screen that started it has gone', async () => {
    const {send, answers} = sender()
    const {result, unmount} = renderHook(() => useSaveLatest(send))
    act(() => {
      result.current.save('first')
      result.current.save('second')
    })
    unmount()
    await answering(() => answers[0].succeed())
    expect(send).toHaveBeenLastCalledWith('second')
  })
})
