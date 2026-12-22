import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest'
import {flushPending, installAnalytics, journeyEvent, scrub} from './analytics'
import {SHARE_KINDS, SHARE_SOURCES} from './components/share/shareLink'

const BASE = {website: 'w', hostname: 'codecourt.example.test', language: 'en', screen: '1x1', title: 'CodeCourt', referrer: ''}

describe('scrubbing what the tracker sends', () => {
  it('keeps the UTM tags of a shared link and nothing else', () => {
    const sent = scrub('event', {...BASE, url: '/items/x?topic=security&utm_source=x&utm_medium=share&utm_campaign=challenge'})
    expect(sent).toEqual({...BASE, url: '/items/x?utm_source=x&utm_medium=share&utm_campaign=challenge'})
  })

  it('drops every other query parameter from the address', () => {
    expect(scrub('event', {...BASE, url: '/cases/case?signin=1&note=private'})).toEqual({...BASE, url: '/cases/case'})
  })

  it('strips the query from the referrer when it is a CodeCourt page', () => {
    const sent = scrub('event', {...BASE, url: '/', referrer: 'https://codecourt.example.test/cases/abc?signin=1'})
    expect(sent).toEqual({...BASE, url: '/', referrer: 'https://codecourt.example.test/cases/abc'})
  })

  it('cleans a CodeCourt referrer that the tracker sends as a bare path after a route change', () => {
    const sent = scrub('event', {...BASE, url: 'https://codecourt.example.test/archive', referrer: '/cases/abc?signin=1'})
    expect(sent).toEqual({...BASE, url: 'https://codecourt.example.test/archive', referrer: '/cases/abc'})
  })

  it('keeps only the origin of another site, and nothing from an address that is not on the web', () => {
    const sent = scrub('event', {...BASE, url: '/', referrer: 'https://mail.example.test/inbox/ada?id=1#thread'})
    expect(sent).toEqual({...BASE, url: '/', referrer: 'https://mail.example.test'})
    expect(scrub('event', {...BASE, url: '/', referrer: 'android-app://com.example.app/ada'})).toEqual({...BASE, url: '/', referrer: ''})
  })

  it('keeps every tag a product share can carry', () => {
    for (const source of SHARE_SOURCES) {
      for (const campaign of SHARE_KINDS) {
        const url = `/?utm_source=${source}&utm_medium=share&utm_campaign=${campaign}`
        expect(scrub('event', {...BASE, url})).toEqual({...BASE, url})
      }
    }
  })

  it('keeps the launch post and an AI product that names only itself', () => {
    for (const query of ['utm_source=linkedin&utm_medium=social&utm_campaign=review-launch', 'utm_source=chatgpt.com']) {
      expect(scrub('event', {...BASE, url: `/cases/x?${query}`})).toEqual({...BASE, url: `/cases/x?${query}`})
    }
  })

  it.each([
    'utm_source=x&utm_source=x&utm_medium=share&utm_campaign=site',
    'utm_source=x&utm_medium=share',
    'utm_source=ada%40example.test',
    'utm_source=x&utm_medium=share&utm_campaign=ada%40example.test',
    'utm_source=x&utm_medium=share&utm_campaign=ghp_0123456789abcdef',
    'utm_source=x&utm_medium=social&utm_campaign=review-launch',
    'utm_source=chatgpt.com&utm_medium=referral',
    `utm_source=${'x'.repeat(5000)}`,
    'utm_source=%E0%A4%A',
  ])('sends the page view without the tags it does not know: %s', (query) => {
    expect(scrub('event', {...BASE, url: `/cases/x?${query}#note`})).toEqual({...BASE, url: '/cases/x'})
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

  it('cancels an event whose value is not one the site writes', () => {
    const share = {...BASE, url: '/', name: 'visit-from-share'}
    expect(scrub('event', {...share, data: {campaign: 'ada@example.test'}})).toBe(false)
    expect(scrub('event', {...share, data: {}})).toBe(false)
    expect(scrub('event', {...BASE, url: '/', name: 'journey-finished', data: {journey: 'Ada Lovelace'}})).toBe(false)
  })

  it('passes the start of practice only without a property', () => {
    const payload = {...BASE, url: '/cases/x', name: 'practice-start'}
    expect(scrub('event', {...payload, data: {}})).toEqual({...payload, data: {}})
    expect(scrub('event', {...payload, data: {answer: 'merge'}})).toBe(false)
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

describe('a visit that starts from a shared link', () => {
  const calls: Array<[string, Record<string, string>]> = []

  function visit(query: string) {
    calls.length = 0
    window.history.replaceState({}, '', `/${query}`)
    window.umami = {track: (name, data) => void calls.push([name, data])}
    installAnalytics()
    return calls
  }

  afterEach(() => {
    delete window.umami
    window.history.replaceState({}, '', '/')
  })

  it('is counted once, under the kind of page that was shared', () => {
    expect(visit('?utm_source=copy&utm_medium=share&utm_campaign=challenge')).toEqual([['visit-from-share', {campaign: 'challenge'}]])
  })

  it.each([
    '?utm_medium=share&utm_campaign=site',
    '?utm_source=x&utm_medium=share&utm_campaign=made-up',
    '?utm_source=linkedin&utm_medium=social&utm_campaign=review-launch',
    '?utm_source=chatgpt.com',
    '',
  ])('is not counted as a share for %s', (query) => {
    expect(visit(query)).toEqual([])
  })
})
