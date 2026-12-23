import {describe, expect, it} from 'vitest'
import {
  X_LINK_LENGTH,
  X_POST_LIMIT,
  challengePage,
  destinationUrl,
  postText,
  sharedUrl,
  sitePage,
  journeyPage,
} from './shareLink'

const ORIGIN = 'https://codecourt.example.test'

describe('the shared page', () => {
  it('names the case and says nothing about the answer', () => {
    const page = challengePage('/items/django-message-header-parser', 'When should authentication survive a redirect?')
    expect(page.text).toBe('When should authentication survive a redirect? I made my call on CodeCourt. Make yours.')
    expect(page.kind).toBe('challenge')
  })

  it('drops the backticks authored journey questions use', () => {
    const page = challengePage('/cases/fire-and-forget-audit', 'The answer now returns before `audit.write` completes. Is that safe?')
    expect(page.text).toContain('before audit.write completes')
  })

  it('shortens a long question so the whole post fits X', () => {
    const page = challengePage('/items/x', 'Why '.repeat(120).trim() + '?')
    expect(page.text.length + 1 + X_LINK_LENGTH).toBeLessThanOrEqual(X_POST_LIMIT)
    expect(page.text).toContain('… I made my call on CodeCourt. Make yours.')
  })

  it('announces a finished journey with no score', () => {
    const page = journeyPage('/journeys/cancel-cleanly', 'Cancel cleanly', 5, 'Python')
    expect(postText(page)).toBe('I finished the Cancel cleanly journey on CodeCourt, 5 cases in Python.')
    expect(page).not.toHaveProperty('score')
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
    const url = new URL(destinationUrl(ORIGIN, page, 'linkedin'))
    expect(url.origin + url.pathname).toBe('https://www.linkedin.com/sharing/share-offsite/')
    expect(url.searchParams.get('url')).toBe(sharedUrl(ORIGIN, page, 'linkedin'))
    expect([...url.searchParams.keys()]).toEqual(['url'])
  })

  it('open X with the encoded text and address', () => {
    const url = new URL(destinationUrl(ORIGIN, page, 'x'))
    expect(url.origin + url.pathname).toBe('https://x.com/intent/post')
    expect(url.searchParams.get('text')).toBe(page.text)
    expect(url.searchParams.get('url')).toBe(sharedUrl(ORIGIN, page, 'x'))
  })

  it('put a finished journey under the journey campaign', () => {
    const journey = journeyPage('/journeys/cancel-cleanly', 'Cancel cleanly', 5, 'Python')
    expect(new URL(sharedUrl(ORIGIN, journey, 'native')).searchParams.get('utm_campaign')).toBe('journey')
  })
})

describe('sharing CodeCourt itself', () => {
  it('posts the headline its preview shows and links the homepage under the site campaign', () => {
    const page = sitePage()
    expect(page.text).toBe(
      'AI writes the code. You still answer for it. Keep your judgment sharp on real changes from Requests, Django and Kubernetes.',
    )
    expect(page.title).toBe('CodeCourt · AI writes the code. You still answer for it.')
    const url = new URL(sharedUrl(ORIGIN, page, 'x'))
    expect(url.pathname).toBe('/')
    expect(Object.fromEntries(url.searchParams)).toEqual({utm_source: 'x', utm_medium: 'share', utm_campaign: 'site'})
  })

  it('fits the whole post within X', () => {
    expect(sitePage().text.length + 1 + X_LINK_LENGTH).toBeLessThanOrEqual(X_POST_LIMIT)
  })
})
