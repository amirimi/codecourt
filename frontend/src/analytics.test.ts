import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest'
import {flushPending, scrub, journeyEvent} from './analytics'

const BASE = {website: 'w', hostname: 'licode.example.test', language: 'en', screen: '1x1', title: 'LiCode', referrer: ''}

describe('scrubbing what the tracker sends', () => {
  it('hides a kept check id and drops its query', () => {
    expect(scrub('event', {...BASE, url: '/checks/abc123?run=2'})).toEqual({...BASE, url: '/checks/:id'})
  })

  it('keeps the UTM tags of a shared link and nothing else', () => {
    const sent = scrub('event', {...BASE, url: '/items/x?topic=security&utm_source=x&utm_medium=share&utm_campaign=challenge'})
    expect(sent).toEqual({...BASE, url: '/items/x?utm_source=x&utm_medium=share&utm_campaign=challenge'})
  })

  it('drops an investigation id and run from the address', () => {
    expect(scrub('event', {...BASE, url: '/investigate/case?investigation=1f2e&run=3'})).toEqual({...BASE, url: '/investigate/case'})
  })

  it('strips the query from the referrer when it is a LiCode page', () => {
    const sent = scrub('event', {...BASE, url: '/', referrer: 'https://licode.example.test/checks/abc?run=1'})
    expect(sent).toEqual({...BASE, url: '/', referrer: 'https://licode.example.test/checks/:id'})
  })

  it('cleans a LiCode referrer that the tracker sends as a bare path after a route change', () => {
    const sent = scrub('event', {...BASE, url: 'https://licode.example.test/archive', referrer: '/checks/abc?run=1'})
    expect(sent).toEqual({...BASE, url: 'https://licode.example.test/archive', referrer: '/checks/:id'})
  })

  it('leaves another site\'s referrer untouched', () => {
    const sent = scrub('event', {...BASE, url: '/', referrer: 'https://news.ycombinator.com/item?id=1'})
    expect(sent).toEqual({...BASE, url: '/', referrer: 'https://news.ycombinator.com/item?id=1'})
  })

  it('cancels a payload it cannot read instead of throwing', () => {
    expect(scrub('event', {...BASE, url: '/', referrer: 'not a url'})).toBe(false)
  })

  it('passes a known event with its allowed properties', () => {
    const payload = {...BASE, url: '/', name: 'share', data: {kind: 'site', destination: 'x'}}
    expect(scrub('event', payload)).toEqual(payload)
  })

  it('passes an onboarding step with its action, and never the return page or the chosen topics', () => {
    const payload = {...BASE, url: '/welcome/topics', name: 'onboarding', data: {step: 'topics', action: 'skip'}}
    expect(scrub('event', payload)).toEqual(payload)
    expect(scrub('event', {...BASE, url: '/welcome/topics?next=%2Fcases%2Fx'})).toEqual({...BASE, url: '/welcome/topics'})
    expect(scrub('event', {...payload, data: {step: 'topics', action: 'continue', topics: 'python'}})).toBe(false)
  })

  it('cancels an unknown event or any property outside its list', () => {
    expect(scrub('event', {...BASE, url: '/', name: 'mystery', data: {}})).toBe(false)
    expect(scrub('event', {...BASE, url: '/', name: 'answer', data: {kind: 'journey', email: 'a@b.c'}})).toBe(false)
  })
})

describe('recording an event', () => {
  const calls: Array<[string, Record<string, string>]> = []

  beforeEach(() => {
    calls.length = 0
  })

  afterEach(() => {
    delete window.umami
  })

  it('does nothing when the tracker never loads', () => {
    journeyEvent({name: 'answer', kind: 'journey'})
    expect(() => flushPending()).not.toThrow()
  })

  it('sends straight away once the tracker is there', () => {
    window.umami = {track: vi.fn((name: string, data: Record<string, string>) => void calls.push([name, data]))}
    journeyEvent({name: 'share', kind: 'challenge', destination: 'copy-link'})
    expect(calls).toEqual([['share', {kind: 'challenge', destination: 'copy-link'}]])
  })

  it('holds an event made before the tracker loads and sends it once it does', () => {
    journeyEvent({name: 'visit-from-share', campaign: 'site'})
    window.umami = {track: vi.fn((name: string, data: Record<string, string>) => void calls.push([name, data]))}
    flushPending()
    flushPending()
    expect(calls).toEqual([['visit-from-share', {campaign: 'site'}]])
  })
})
