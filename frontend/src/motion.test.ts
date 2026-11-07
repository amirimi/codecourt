import {afterEach, describe, expect, it, vi} from 'vitest'
import {SWAP_MS, swap, topsOf} from './motion'

function placed(top: number) {
  const element = document.createElement('div')
  let current = top
  element.getBoundingClientRect = () => ({top: current}) as DOMRect
  const animate = vi.fn()
  element.animate = animate
  return {element, animate, moveTo: (next: number) => (current = next)}
}

function prefersReducedMotion(reduce: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({matches: reduce}) as unknown as typeof window.matchMedia
}

afterEach(() => vi.restoreAllMocks())

describe('the swap after a call', () => {
  it('slides each block from where it was, dims the code on its way down, and fades Unwind in from the call', () => {
    prefersReducedMotion(false)
    const intro = placed(100)
    const code = placed(200)
    const call = placed(700)
    const before = topsOf([intro.element, code.element, call.element])
    code.moveTo(900)
    call.moveTo(300)
    const unwind = placed(380)
    const column = document.createElement('div')
    column.append(unwind.element)

    vi.useFakeTimers()
    swap(before, {code: code.element, entering: unwind.element, enteringFrom: 756})
    expect(column).toHaveClass('is-swapping')
    vi.advanceTimersByTime(SWAP_MS)
    expect(column).not.toHaveClass('is-swapping')
    vi.useRealTimers()

    expect(intro.animate).not.toHaveBeenCalled()
    expect(call.animate).toHaveBeenCalledWith(
      [{transform: 'translateY(400px)'}, {transform: 'translateY(0)'}],
      expect.objectContaining({duration: SWAP_MS}),
    )
    const [codeFrames] = code.animate.mock.calls[0]
    expect(codeFrames[0]).toEqual({transform: 'translateY(-700px)', opacity: 1})
    expect(codeFrames[1]).toEqual({opacity: 0.25, offset: 0.45})
    const [unwindFrames] = unwind.animate.mock.calls[0]
    expect(unwindFrames[0]).toEqual({transform: 'translateY(376px)', opacity: 0})
    expect(unwindFrames[unwindFrames.length - 1]).toEqual({transform: 'translateY(0)', opacity: 1})
  })

  it('moves nothing when the reader asks for reduced motion', () => {
    prefersReducedMotion(true)
    const code = placed(200)
    const before = topsOf([code.element])
    code.moveTo(900)
    const unwind = placed(380)
    swap(before, {code: code.element, entering: unwind.element, enteringFrom: 756})
    expect(code.animate).not.toHaveBeenCalled()
    expect(unwind.animate).not.toHaveBeenCalled()
  })
})
