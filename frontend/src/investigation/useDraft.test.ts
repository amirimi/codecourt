import {act, renderHook, type RenderHookResult} from '@testing-library/react'
import {afterEach, describe, expect, it} from 'vitest'
import {moveOwnerDrafts, ownerDrafts, forgetOwnerDrafts} from './draftStore'
import {useDraft, type Draft, type Submission} from './useDraft'

const ORIGINAL = 'def get(key):\n    return key\n'
const A = 'def get(key):\n    return key.strip()\n'
const B = 'def get(key):\n    return key.lower()\n'

const ALICE = 'owner-alice'
const BOB = 'owner-bob'

interface Props {
  owner: string
  id: string | null
  source: string | null
}

type Mounted = RenderHookResult<Draft, Props>

function mount(id: string | null, source: string | null, owner = ALICE): Mounted {
  return renderHook(({owner, id, source}: Props) => useDraft(owner, id, source), {initialProps: {owner, id, source}})
}

function storedText(id: string, owner = ALICE) {
  const raw = window.localStorage.getItem(`licode.draft.${owner}.${id}`)
  if (raw === null) return null
  return JSON.parse(raw).text
}

function typeAndSubmit(mounted: Mounted, text: string): Submission {
  act(() => mounted.result.current.open(ORIGINAL))
  act(() => mounted.result.current.change(text))
  const submission = mounted.result.current.submission()
  if (submission === null) throw new Error('The editor is not open.')
  return submission
}

afterEach(() => window.localStorage.clear())

describe('a completed save clears only the draft it saved', () => {
  it('keeps text typed while the save was pending in the editor, in storage and after a reload', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    act(() => mounted.result.current.change(B))
    mounted.rerender({owner: ALICE, id: 'X', source: A})
    act(() => mounted.result.current.saved(submission))
    expect(mounted.result.current.editing).toBe(true)
    expect(mounted.result.current.text).toBe(B)
    expect(storedText('X')).toBe(B)

    act(() => mounted.result.current.close())
    expect(mounted.result.current.stored?.text).toBe(B)
    act(() => mounted.result.current.resume())
    expect(mounted.result.current.text).toBe(B)

    mounted.unmount()
    const reloaded = mount('X', A)
    expect(reloaded.result.current.stored?.text).toBe(B)
  })

  it('closes the editor and clears the draft when nothing was typed after saving', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    mounted.rerender({owner: ALICE, id: 'X', source: A})
    act(() => mounted.result.current.saved(submission))
    expect(mounted.result.current.editing).toBe(false)
    expect(mounted.result.current.stored).toBeNull()
    expect(storedText('X')).toBeNull()
  })

  it('keeps text typed back to the replaced code as unsaved work against the new snapshot', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    act(() => mounted.result.current.change(ORIGINAL))
    expect(storedText('X')).toBeNull()
    mounted.rerender({owner: ALICE, id: 'X', source: A})
    act(() => mounted.result.current.saved(submission))
    expect(mounted.result.current.editing).toBe(true)
    expect(storedText('X')).toBe(ORIGINAL)
  })

  it('keeps text typed after closing the editor during the save', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    act(() => mounted.result.current.close())
    act(() => mounted.result.current.resume())
    act(() => mounted.result.current.change(B))
    act(() => mounted.result.current.close())
    mounted.rerender({owner: ALICE, id: 'X', source: A})
    act(() => mounted.result.current.saved(submission))
    expect(mounted.result.current.stored?.text).toBe(B)
    expect(storedText('X')).toBe(B)
  })

  it('leaves the draft of the investigation now open alone when a late save lands', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    window.localStorage.setItem('licode.draft.Y', JSON.stringify({text: 'draft for Y', savedAt: '2026-09-29T10:00:00Z'}))
    mounted.rerender({owner: ALICE, id: 'Y', source: 'source of Y'})
    act(() => mounted.result.current.saved(submission))
    expect(storedText('Y')).toBe('draft for Y')
    expect(mounted.result.current.stored?.text).toBe('draft for Y')
    expect(storedText('X')).toBeNull()
  })

  it('keeps a newer draft of the saved investigation when its save lands after leaving it', () => {
    const mounted = mount('X', ORIGINAL)
    const submission = typeAndSubmit(mounted, A)
    act(() => mounted.result.current.change(B))
    mounted.rerender({owner: ALICE, id: 'Y', source: 'source of Y'})
    act(() => mounted.result.current.saved(submission))
    expect(storedText('X')).toBe(B)
    mounted.rerender({owner: ALICE, id: 'X', source: A})
    expect(mounted.result.current.stored?.text).toBe(B)
    expect(mounted.result.current.editing).toBe(false)
  })
})

describe('drafts belong to the owner who wrote them', () => {
  it('never shows one owner the draft another wrote for the same investigation', () => {
    const alice = mount('X', ORIGINAL, ALICE)
    typeAndSubmit(alice, A)
    alice.unmount()

    const bob = mount('X', ORIGINAL, BOB)
    expect(bob.result.current.stored).toBeNull()
    bob.rerender({owner: ALICE, id: 'X', source: ORIGINAL})
    expect(bob.result.current.stored?.text).toBe(A)
  })

  it('closes an open editor when the owner changes, keeping the text for its owner', () => {
    const mounted = mount('X', ORIGINAL, ALICE)
    typeAndSubmit(mounted, A)
    mounted.rerender({owner: BOB, id: 'X', source: ORIGINAL})
    expect(mounted.result.current.editing).toBe(false)
    expect(storedText('X', ALICE)).toBe(A)
    expect(storedText('X', BOB)).toBeNull()
  })

  it('ignores a late save completion for an owner that is no longer shown', () => {
    const mounted = mount('X', ORIGINAL, ALICE)
    const submission = typeAndSubmit(mounted, A)
    window.localStorage.setItem(`licode.draft.${BOB}.X`, JSON.stringify({text: 'bob draft', savedAt: '2026-09-29T10:00:00Z'}))
    mounted.rerender({owner: BOB, id: 'X', source: ORIGINAL})
    act(() => mounted.result.current.saved(submission))
    expect(storedText('X', BOB)).toBe('bob draft')
    expect(mounted.result.current.stored?.text).toBe('bob draft')
    expect(storedText('X', ALICE)).toBeNull()
  })

  it('adopts a draft written before drafts had owners when its investigation opens', () => {
    window.localStorage.setItem('licode.draft.X', JSON.stringify({text: 'older draft', savedAt: '2026-01-01T00:00:00Z'}))
    const mounted = mount('X', ORIGINAL, ALICE)
    expect(mounted.result.current.stored?.text).toBe('older draft')
    expect(window.localStorage.getItem('licode.draft.X')).toBeNull()
    expect(storedText('X', ALICE)).toBe('older draft')
  })

  it("moves a merged guest's drafts to the account without overwriting the account's own", () => {
    window.localStorage.setItem(`licode.draft.${ALICE}.X`, JSON.stringify({text: 'guest X', savedAt: 'a'}))
    window.localStorage.setItem(`licode.draft.${ALICE}.Y`, JSON.stringify({text: 'guest Y', savedAt: 'a'}))
    window.localStorage.setItem(`licode.draft.${BOB}.Y`, JSON.stringify({text: 'account Y', savedAt: 'b'}))
    moveOwnerDrafts(ALICE, BOB)
    expect(ownerDrafts(ALICE)).toEqual([])
    expect(storedText('X', BOB)).toBe('guest X')
    expect(storedText('Y', BOB)).toBe('account Y')
    forgetOwnerDrafts(BOB)
    expect(ownerDrafts(BOB)).toEqual([])
  })
})
