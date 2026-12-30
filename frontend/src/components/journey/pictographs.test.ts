import {
  AlertIcon,
  BeakerIcon,
  ChecklistIcon,
  CodeReviewIcon,
  FileCodeIcon,
  GitMergeIcon,
  HourglassIcon,
  PackageIcon,
  TagIcon,
  TerminalIcon,
  UndoIcon,
} from '@primer/octicons-react'
import {describe, expect, it} from 'vitest'
import {directionIcon, eventIcon, outcomeIcon, viewIcon} from './pictographs'

describe('pictographs', () => {
  it('gives each view kind its own pictograph, so a caller and a library never look alike', () => {
    expect(viewIcon('prose')).toBe(ChecklistIcon)
    expect(viewIcon('tests')).toBe(BeakerIcon)
    expect(viewIcon('code')).toBe(FileCodeIcon)
    expect(viewIcon('library')).toBe(PackageIcon)
    expect(viewIcon('session')).toBe(TerminalIcon)
  })

  it('names what happened on each kind of event', () => {
    expect(eventIcon('released')).toBe(TagIcon)
    expect(eventIcon('broke')).toBe(AlertIcon)
    expect(eventIcon('reverted')).toBe(UndoIcon)
  })

  it('tells a change revised in its review from one that merged as shown', () => {
    expect(outcomeIcon('revised_before_merge')).toBe(CodeReviewIcon)
    expect(outcomeIcon('merged')).toBe(GitMergeIcon)
  })

  it('names each kind of move and refuses a key startup never allows', () => {
    expect(directionIcon('carry')).toBe(GitMergeIcon)
    expect(directionIcon('hold')).toBe(HourglassIcon)
    expect(() => directionIcon('ship')).toThrow('Direction ship has no pictograph.')
  })
})
