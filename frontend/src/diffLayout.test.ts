import {act, renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {useDiffLayout} from './diffLayout'

function screenWidth(narrow: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: narrow,
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('the diff layout', () => {
  it('starts unified, remembers a switch to split, and reads it back on the next page', () => {
    screenWidth(false)
    const first = renderHook(() => useDiffLayout())
    expect(first.result.current.layout).toBe('unified')
    act(() => first.result.current.choose('split'))
    expect(first.result.current.layout).toBe('split')
    expect(renderHook(() => useDiffLayout()).result.current.layout).toBe('split')
  })

  it('shows unified below 768px whatever was chosen, and offers no split there', () => {
    window.localStorage.setItem('codecourt.diff-view-type', 'split')
    screenWidth(true)
    const {result} = renderHook(() => useDiffLayout())
    expect(result.current.layout).toBe('unified')
    expect(result.current.splitAvailable).toBe(false)
  })
})
