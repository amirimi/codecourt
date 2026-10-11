import {describe, expect, it} from 'vitest'
import {
  X_LINK_LENGTH,
  X_POST_LIMIT,
  challengePage,
  destinationUrl,
  postText,
  sharedUrl,
  sitePage,
  trackPage,
} from './shareLink'

const ORIGIN = 'https://licode.example.test'

describe('the shared page', () => {
  it('names the case and says nothing about the answer', () => {
    const page = challengePage('/items/django-message-header-parser', 'When should authentication survive a redirect?')
    expect(page.text).toBe('When should authentication survive a redirect? I made my call on LiCode. Make yours.')
    expect(page.kind).toBe('challenge')
  })

  it('drops the backticks authored track questions use', () => {
    const page = challengePage('/tracks/cancel-cleanly/fire-and-forget-audit', 'The answer now returns before `audit.write` completes. Is that safe?')
    expect(page.text).toContain('before audit.write completes')
  })

  it('shortens a long question so the whole post fits X', () => {
    const page = challengePage('/items/x', 'Why '.repeat(120).trim() + '?')
    expect(page.text.length + 1 + X_LINK_LENGTH).toBeLessThanOrEqual(X_POST_LIMIT)
    expect(page.text).toContain('… I made my call on LiCode. Make yours.')
  })

  it('announces a finished track and adds the score only when asked', () => {
    const page = trackPage('/tracks/cancel-cleanly', 'Cancel cleanly', 5, 'Python', 4)
    expect(postText(page, false)).toBe('I finished the Cancel cleanly track on LiCode, 5 cases in Python.')
    expect(postText(page, true)).toBe('I finished the Cancel cleanly track on LiCode, 5 cases in Python. 4 of 5 right first time.')
  })
})

describe('shared addresses', () => {
  const page = challengePage('/items/django-message-header-parser', 'When should authentication survive a redirect?')

  it('carry the source, medium and campaign for attribution', () => {
    const url = new URL(sharedUrl(ORIGIN, page, 'copy'))
    expect(url.origin + url.pathname).toBe(`${ORIGIN}/items/django-message-header-parser`)
    expect(Object.fromEntries(url.searchParams)).toEqual({utm_source: 'copy', utm_medium: 'share', utm_campaign: 'challenge'})
  })

  it('open LinkedIn with the encoded address only', () => {
    const url = new URL(destinationUrl(ORIGIN, page, 'linkedin', false))
    expect(url.origin + url.pathname).toBe('https://www.linkedin.com/sharing/share-offsite/')
    expect(url.searchParams.get('url')).toBe(sharedUrl(ORIGIN, page, 'linkedin'))
    expect([...url.searchParams.keys()]).toEqual(['url'])
  })

  it('open X with the encoded text and address', () => {
    const url = new URL(destinationUrl(ORIGIN, page, 'x', false))
    expect(url.origin + url.pathname).toBe('https://x.com/intent/post')
    expect(url.searchParams.get('text')).toBe(page.text)
    expect(url.searchParams.get('url')).toBe(sharedUrl(ORIGIN, page, 'x'))
  })

  it('put a finished track under the track campaign', () => {
    const track = trackPage('/tracks/cancel-cleanly', 'Cancel cleanly', 5, 'Python', 5)
    expect(new URL(sharedUrl(ORIGIN, track, 'native')).searchParams.get('utm_campaign')).toBe('track')
  })
})

describe('sharing LiCode itself', () => {
  it('posts the pitch and links the homepage under the site campaign', () => {
    const page = sitePage()
    expect(page.text).toBe(
      "Don't rubber-stamp AI slop. Take your review judgment back on real changes from prominent open-source projects.",
    )
    expect(page.title).toBe('LiCode')
    const url = new URL(sharedUrl(ORIGIN, page, 'x'))
    expect(url.pathname).toBe('/')
    expect(Object.fromEntries(url.searchParams)).toEqual({utm_source: 'x', utm_medium: 'share', utm_campaign: 'site'})
  })

  it('fits the whole post within X', () => {
    expect(sitePage().text.length + 1 + X_LINK_LENGTH).toBeLessThanOrEqual(X_POST_LIMIT)
  })
})
