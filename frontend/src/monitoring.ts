/**
 * Crash and error reports for Sentry. The server writes the page's DSN into the page only when monitoring is
 * configured, so local runs and tests start nothing. Reports go to LiCode's own `/api/monitoring`, which forwards
 * them, so the page never contacts Sentry itself. Every event passes `scrubEvent` first. It drops expected failures
 * and repeats, and keeps the error and its place in the code, never who someone is or what they wrote.
 */

import * as Sentry from '@sentry/react'
import type {Breadcrumb, ErrorEvent, EventHint} from '@sentry/react'
import {ApiError, IdentityChanged} from './api'
import {cleanPath} from './privacy'

const TUNNEL = '/api/monitoring'
const KEPT_HEADERS = ['User-Agent']
const DROPPED_INTEGRATIONS = ['Breadcrumbs', 'BrowserSession']
const DROPPED_BREADCRUMBS = ['console', 'ui.click', 'ui.input']

function meta(name: string) {
  return document.querySelector<HTMLMetaElement>(`meta[name="${name}"]`)?.content ?? null
}

/** The address without its query or fragment, and with any private path replaced. */
export function scrubAddress(address: string) {
  const url = new URL(address, 'https://licode.invalid')
  const path = cleanPath(url.pathname)
  if (address.startsWith('/')) return path
  return `${url.origin}${path}`
}

/** Failures the page already handles and shows: refusals, sign-in prompts, aborted requests, an identity change. */
export function expected(error: unknown) {
  if (error instanceof ApiError) return error.status < 500
  if (error instanceof IdentityChanged) return true
  return error instanceof DOMException && error.name === 'AbortError'
}

export function signature(event: ErrorEvent) {
  const parts = (event.exception?.values ?? []).map((value) => {
    const frames = value.stacktrace?.frames ?? []
    const innermost = frames[frames.length - 1]
    return `${value.type}:${value.value}:${innermost?.filename}:${innermost?.lineno}`
  })
  if (parts.length === 0) parts.push(event.message ?? '')
  return parts.join('|')
}

export function scrubBreadcrumb(crumb: Breadcrumb): Breadcrumb | null {
  if (crumb.category && DROPPED_BREADCRUMBS.includes(crumb.category)) return null
  const data = crumb.data
  if (data) {
    for (const key of ['url', 'from', 'to']) {
      const value = data[key]
      if (typeof value === 'string') data[key] = scrubAddress(value)
    }
  }
  return crumb
}

export function scrubEvent(event: ErrorEvent, hint: EventHint, seen: Set<string>): ErrorEvent | null {
  if (expected(hint.originalException)) return null
  const key = signature(event)
  if (seen.has(key)) return null
  seen.add(key)
  delete event.user
  if (event.request) {
    const headers: Record<string, string> = {}
    for (const name of KEPT_HEADERS) {
      const value = event.request.headers?.[name]
      if (value) headers[name] = value
    }
    let url: string | undefined
    if (event.request.url) url = scrubAddress(event.request.url)
    event.request = {url, headers}
  }
  if (event.breadcrumbs) {
    event.breadcrumbs = event.breadcrumbs.map(scrubBreadcrumb).filter((crumb): crumb is Breadcrumb => crumb !== null)
  }
  return event
}

export function startMonitoring() {
  const dsn = meta('licode-monitoring-dsn')
  if (!dsn) return
  const seen = new Set<string>()
  Sentry.init({
    dsn,
    release: meta('licode-release') ?? undefined,
    environment: meta('licode-environment') ?? undefined,
    tunnel: TUNNEL,
    sendDefaultPii: false,
    integrations: (defaults) => [
      ...defaults.filter((integration) => !DROPPED_INTEGRATIONS.includes(integration.name)),
      Sentry.breadcrumbsIntegration({console: false, dom: false}),
    ],
    beforeSend: (event, hint) => scrubEvent(event, hint, seen),
    beforeBreadcrumb: (crumb) => scrubBreadcrumb(crumb),
  })
}
