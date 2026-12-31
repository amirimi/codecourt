import {getClient} from '@sentry/react'
import type {ErrorEvent} from '@sentry/react'
import {describe, expect, it} from 'vitest'
import {ApiError, IdentityChanged} from './api'
import {GSI_SCRIPT} from './identity/oneTap'
import {expected, scrubAddress, scrubBreadcrumb, scrubEvent, startMonitoring} from './monitoring'

function event(lineno = 3): ErrorEvent {
  return {
    type: undefined,
    user: {id: 'owner-1', email: 'a@example.test', ip_address: '203.0.113.9'},
    request: {
      url: 'https://codecourt.example/cases/x?utm_source=x#top',
      headers: {'User-Agent': 'Browser/1', Referer: 'https://codecourt.example/cases/x?reason=private', Cookie: 'codecourt_session=s'},
    },
    exception: {values: [{type: 'TypeError', value: 'x is undefined', stacktrace: {frames: [{filename: 'app.js', lineno}]}}]},
    breadcrumbs: [
      {category: 'console', message: 'private console text'},
      {category: 'ui.click', message: 'button[aria-label="Account: a@example.test"]'},
      {category: 'navigation', data: {from: '/cases/x?signin=1', to: '/history?x=1'}},
    ],
  }
}

describe('error reports carry the failure and nothing about the person', () => {
  it('removes queries and fragments from addresses', () => {
    expect(scrubAddress('https://codecourt.example/cases/x?utm_source=x#top')).toBe('https://codecourt.example/cases/x')
    expect(scrubAddress('/archive?stack=1')).toBe('/archive')
  })

  it('keeps the error, the page and the browser, and drops the user, cookies, referrer and DOM text', () => {
    const scrubbed = scrubEvent(event(), {originalException: new TypeError('x is undefined')}, new Set())
    expect(scrubbed?.user).toBeUndefined()
    expect(scrubbed?.request).toEqual({url: 'https://codecourt.example/cases/x', headers: {'User-Agent': 'Browser/1'}})
    expect(scrubbed?.breadcrumbs).toEqual([{category: 'navigation', data: {from: '/cases/x', to: '/history'}}])
    const text = JSON.stringify(scrubbed)
    for (const secret of ['owner-1', 'a@example.test', '203.0.113.9', 'private', 'codecourt_session']) {
      expect(text).not.toContain(secret)
    }
  })

  it('reports one failure once per page load', () => {
    const seen = new Set<string>()
    const hint = {originalException: new TypeError('x is undefined')}
    expect(scrubEvent(event(), hint, seen)).not.toBeNull()
    expect(scrubEvent(event(), hint, seen)).toBeNull()
    expect(scrubEvent(event(4), hint, seen)).not.toBeNull()
  })

  it('drops failures the page already handles', () => {
    expect(expected(new ApiError(401, 'Sign in', null))).toBe(true)
    expect(expected(new ApiError(503, 'Down', null))).toBe(false)
    expect(expected(new IdentityChanged())).toBe(true)
    expect(expected(new DOMException('aborted', 'AbortError'))).toBe(true)
    expect(scrubEvent(event(), {originalException: new ApiError(409, 'Conflict', null)}, new Set())).toBeNull()
  })

  it("drops errors thrown inside Google's sign-in script and keeps ours when that script called us", () => {
    const thrownIn = (...filenames: string[]): ErrorEvent => ({
      type: undefined,
      exception: {values: [{type: 'Error', value: 'pa', stacktrace: {frames: filenames.map((filename) => ({filename, lineno: 1}))}}]},
    })
    const ours = 'https://codecourt.example/assets/index.js'
    const hint = {originalException: new Error('pa')}
    expect(scrubEvent(thrownIn(ours, GSI_SCRIPT), hint, new Set())).toBeNull()
    expect(scrubEvent(thrownIn(GSI_SCRIPT, ours), hint, new Set())).not.toBeNull()
    expect(scrubEvent({type: undefined, message: 'no exception'}, hint, new Set())).not.toBeNull()
  })

  it('drops console and click breadcrumbs entirely', () => {
    expect(scrubBreadcrumb({category: 'console', message: 'x'})).toBeNull()
    expect(scrubBreadcrumb({category: 'ui.click', message: 'x'})).toBeNull()
  })

  it('starts nothing when the page carries no DSN', () => {
    startMonitoring()
    expect(getClient()).toBeUndefined()
  })
})
