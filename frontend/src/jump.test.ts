import {afterEach, describe, expect, it, vi} from 'vitest'
import {jumpTo, lineAnchor} from './jump'

afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('jumping to a reference', () => {
  it('names each cited line with a stable id', () => {
    expect(lineAnchor('internal/xds/cache.go', 'new', 42)).toBe('line-new-42-internal-xds-cache-go')
  })

  it('selects the view, then scrolls the target into sight, focuses it and flashes its row', async () => {
    vi.useFakeTimers()
    document.body.innerHTML = '<table><tbody><tr><td><span id="target">42</span></td></tr></tbody></table>'
    const target = document.getElementById('target')!
    target.scrollIntoView = vi.fn()
    const selected: string[] = []
    jumpTo((view) => selected.push(view), 'change', 'target', true)
    expect(selected).toEqual(['change'])
    await vi.advanceTimersByTimeAsync(40)
    expect(target.scrollIntoView).toHaveBeenCalled()
    expect(document.activeElement).toBe(target)
    expect(target.closest('tr')?.classList.contains('is-flashing')).toBe(true)
    await vi.advanceTimersByTimeAsync(1_600)
    expect(target.closest('tr')?.classList.contains('is-flashing')).toBe(false)
  })
})
