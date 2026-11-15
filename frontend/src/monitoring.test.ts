import {getClient} from '@sentry/react'
import type {ErrorEvent} from '@sentry/react'
import {describe, expect, it} from 'vitest'
import {ApiError, IdentityChanged} from './api'
import {expected, scrubAddress, scrubBreadcrumb, scrubEvent, startMonitoring} from './monitoring'

function event(lineno = 3): ErrorEvent {
  return {
    type: undefined,
    user: {id: 'owner-1', email: 'a@example.test', ip_address: '203.0.113.9'},
    request: {
      url: 'https://licode.example/checks/0f3a?utm_source=x#top',
      headers: {'User-Agent': 'Browser/1', Referer: 'https://licode.example/cases/x?reason=private', Cookie: 'licode_session=s'},
    },
    exception: {values: [{type: 'TypeError', value: 'x is undefined', stacktrace: {frames: [{filename: 'app.js', lineno}]}}]},
    breadcrumbs: [
      {category: 'console', message: 'private console text'},
      {category: 'ui.click', message: 'button[aria-label="Account: a@example.test"]'},
      {category: 'navigation', data: {from: '/checks/abc', to: '/history?x=1'}},
    ],
  }
}

describe('error reports carry the failure and nothing about the person', () => {
  it('removes queries, fragments and private ids from addresses', () => {
    expect(scrubAddress('https://licode.example/checks/0f3a?utm_source=x#top')).toBe('https://licode.example/checks/:id')
    expect(scrubAddress('/archive?stack=1')).toBe('/archive')
  })

  it('keeps the error, the page and the browser, and drops the user, cookies, referrer and DOM text', () => {
    const scrubbed = scrubEvent(event(), {originalException: new TypeError('x is undefined')}, new Set())
    expect(scrubbed?.user).toBeUndefined()
    expect(scrubbed?.request).toEqual({url: 'https://licode.example/checks/:id', headers: {'User-Agent': 'Browser/1'}})
    expect(scrubbed?.breadcrumbs).toEqual([{category: 'navigation', data: {from: '/checks/:id', to: '/history'}}])
    const text = JSON.stringify(scrubbed)
    for (const secret of ['owner-1', 'a@example.test', '203.0.113.9', 'private', 'licode_session']) {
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

  it('drops console and click breadcrumbs entirely', () => {
    expect(scrubBreadcrumb({category: 'console', message: 'x'})).toBeNull()
    expect(scrubBreadcrumb({category: 'ui.click', message: 'x'})).toBeNull()
  })

  it('starts nothing when the page carries no DSN', () => {
    startMonitoring()
    expect(getClient()).toBeUndefined()
  })
})
