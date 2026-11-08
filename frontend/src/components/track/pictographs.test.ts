import {BeakerIcon, ChecklistIcon, FileCodeIcon, GitMergeIcon, HourglassIcon} from '@primer/octicons-react'
import {describe, expect, it} from 'vitest'
import {directionIcon, viewIcon} from './pictographs'

describe('pictographs', () => {
  it('picks a view’s pictograph from its language and path', () => {
    expect(viewIcon({language: 'markdown', path: 'notes/requirements.md'})).toBe(ChecklistIcon)
    expect(viewIcon({language: 'python', path: 'tests/test_requests.py'})).toBe(BeakerIcon)
    expect(viewIcon({language: 'python', path: 'requests/sessions.py'})).toBe(FileCodeIcon)
  })

  it('names each kind of move and refuses a key startup never allows', () => {
    expect(directionIcon('carry')).toBe(GitMergeIcon)
    expect(directionIcon('hold')).toBe(HourglassIcon)
    expect(() => directionIcon('ship')).toThrow('Direction ship has no pictograph.')
  })
})
