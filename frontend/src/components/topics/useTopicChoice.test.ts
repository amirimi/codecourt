import {act, renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {ApiError, requestJson} from '../../api'
import type {OfferedTopic} from '../../types'
import {useTopicChoice} from './useTopicChoice'

vi.mock('../../api', async (original) => ({...(await original<typeof import('../../api')>()), requestJson: vi.fn()}))

const sent = vi.mocked(requestJson)
const LISTED: OfferedTopic[] = [{key: 'go', label: 'Go', group: 'repositories'}]

afterEach(() => sent.mockReset())

describe('choosing topics on a page', () => {
  it('follows what the server selects until the person changes something', () => {
    const {result, rerender} = renderHook(({initial}) => useTopicChoice(initial, LISTED), {initialProps: {initial: [] as string[]}})
    rerender({initial: ['go', 'python']})
    expect([...result.current.selected]).toEqual(['go', 'python'])
    expect(result.current.chosen).toBeNull()
    act(() => result.current.toggle('go'))
    rerender({initial: ['go', 'python', 'llm']})
    expect([...result.current.selected]).toEqual(['python'])
    expect([...(result.current.chosen ?? [])]).toEqual(['python'])
  })

  it('can hold what the server selected as the choice, and stops following it', () => {
    const {result, rerender} = renderHook(({initial}) => useTopicChoice(initial, LISTED), {initialProps: {initial: ['python', 'go']}})
    act(() => result.current.hold())
    rerender({initial: ['go', 'python']})
    expect([...result.current.selected]).toEqual(['python', 'go'])
    act(() => result.current.toggle('go'))
    act(() => result.current.hold())
    expect([...result.current.selected]).toEqual(['python'])
  })

  it('keeps a removed saved topic after the list stops offering it, so one press brings it back', () => {
    const saved: OfferedTopic = {key: 'php', label: 'PHP', group: 'added'}
    const {result, rerender} = renderHook(({listed}) => useTopicChoice(['php'], listed), {initialProps: {listed: [...LISTED, saved]}})
    act(() => result.current.toggle('php'))
    rerender({listed: LISTED})
    expect(result.current.offered).toEqual([...LISTED, saved])
    expect(result.current.selected.has('php')).toBe(false)
    act(() => result.current.toggle('php'))
    expect(result.current.selected.has('php')).toBe(true)
  })

  it('keeps what the server selected first, then new choices in the order they were made', () => {
    const {result} = renderHook(() => useTopicChoice(['go', 'python'], LISTED))
    act(() => result.current.toggle('llm'))
    act(() => result.current.toggle('go'))
    act(() => result.current.toggle('go'))
    expect([...result.current.selected]).toEqual(['python', 'llm', 'go'])
  })

  it('keeps a typed topic chosen under Added by you, once, unless the list already offers it', async () => {
    sent.mockResolvedValue({key: 'php', label: 'PHP', suggestion: null})
    const {result} = renderHook(() => useTopicChoice([], LISTED))
    await act(async () => {
      expect(await result.current.add('PHP', false)).toEqual({kind: 'added', topic: {key: 'php', label: 'PHP'}})
    })
    await act(async () => {
      await result.current.add('php', false)
    })
    expect(sent).toHaveBeenCalledWith('/api/account/topics/resolve', {method: 'POST', body: JSON.stringify({text: 'PHP'})})
    expect(result.current.offered).toEqual([...LISTED, {key: 'php', label: 'PHP', group: 'added'}])
    expect(result.current.selected.has('php')).toBe(true)
    sent.mockResolvedValue({key: 'go', label: 'Go', suggestion: null})
    await act(async () => {
      await result.current.add('golang', false)
    })
    expect(result.current.offered.filter((topic) => topic.key === 'go')).toHaveLength(1)
  })

  it('answers a typo with its suggestion and adds nothing until the person decides', async () => {
    sent.mockResolvedValue({key: 'kubernetez', label: 'kubernetez', suggestion: {key: 'kubernetes', label: 'Kubernetes'}})
    const {result} = renderHook(() => useTopicChoice([], LISTED))
    await act(async () => {
      expect(await result.current.add('kubernetez', false)).toEqual({
        kind: 'suggested',
        suggestion: {key: 'kubernetes', label: 'Kubernetes'},
      })
    })
    expect(result.current.selected.size).toBe(0)
    await act(async () => {
      expect(await result.current.add('kubernetez', true)).toEqual({kind: 'added', topic: {key: 'kubernetez', label: 'kubernetez'}})
    })
    expect(result.current.selected.has('kubernetez')).toBe(true)
  })

  it('passes on why the server refused a typed topic', async () => {
    sent.mockRejectedValue(new ApiError(422, 'Use letters, digits and hyphens, such as machine-learning.', null))
    const {result} = renderHook(() => useTopicChoice([], LISTED))
    await act(async () => {
      expect(await result.current.add('Not A Tag', false)).toEqual({
        kind: 'refused',
        message: 'Use letters, digits and hyphens, such as machine-learning.',
      })
    })
  })
})
