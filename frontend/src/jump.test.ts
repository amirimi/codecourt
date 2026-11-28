import {afterEach, describe, expect, it, vi} from 'vitest'
import {fileAnchor, holdFocus, jumpTo, lineAnchor, revealElement} from './jump'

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
  it('leaves focus where the person moved it while the jump was waiting for the view to render', async () => {
    vi.useFakeTimers()
    document.body.innerHTML = '<section id="checks" tabindex="-1"></section><textarea id="editor"></textarea>'
    const checks = document.getElementById('checks')!
    checks.scrollIntoView = vi.fn()
    revealElement('checks')
    document.getElementById('editor')!.focus()
    await vi.advanceTimersByTimeAsync(40)
    expect(document.activeElement?.id).toBe('editor')
    expect(checks.scrollIntoView).not.toHaveBeenCalled()
  })
  it('still jumps when a re-render dropped focus to the page rather than the person moving it', async () => {
    vi.useFakeTimers()
    document.body.innerHTML = '<button id="submit">Submit</button><section id="call"></section>'
    const call = document.getElementById('call')!
    call.scrollIntoView = vi.fn()
    document.getElementById('submit')!.focus()
    revealElement('call')
    document.getElementById('submit')!.remove()
    await vi.advanceTimersByTimeAsync(40)
    expect(document.activeElement).toBe(call)
  })
  it('drops the jump an action asks for when it lands after the person moved on, and runs it otherwise', async () => {
    vi.useFakeTimers()
    document.body.innerHTML = '<button id="skip">Skip</button><section id="checks"></section><textarea id="editor"></textarea>'
    const checks = document.getElementById('checks')!
    checks.scrollIntoView = vi.fn()
    document.getElementById('skip')!.focus()
    const movedAway = holdFocus()
    document.getElementById('editor')!.focus()
    movedAway.reveal('checks')
    await vi.advanceTimersByTimeAsync(40)
    expect(document.activeElement?.id).toBe('editor')

    document.getElementById('skip')!.focus()
    const stayed = holdFocus()
    document.getElementById('skip')!.remove()
    stayed.reveal('checks')
    await vi.advanceTimersByTimeAsync(40)
    expect(document.activeElement).toBe(checks)
  })
})

describe('file anchors', () => {
  it('keep paths apart that differ only in punctuation', () => {
    expect(fileAnchor('src/foo-bar.ts')).not.toBe(fileAnchor('src/foo_bar.ts'))
  })
})
