/**
 * Page views and five named events for the self-hosted Umami instance. The server adds the tracker only when analytics
 * is configured, so everything here does nothing in local runs and tests. Every payload passes through `scrub` first,
 * which removes private identifiers and every query parameter except the UTM tags, and cancels anything it doesn't
 * recognise. No event carries who someone is or what they answered.
 */

export type AnalyticsEvent =
  | {name: 'sign-in'; method: 'redirect' | 'one_tap'}
  | {name: 'answer'; kind: 'practice' | 'track'}
  | {name: 'track-finished'; track: string}
  | {name: 'share'; kind: 'challenge' | 'track' | 'site'; destination: 'linkedin' | 'x' | 'copy-link' | 'copy-post' | 'native'}
  | {name: 'visit-from-share'; campaign: string}

type EventName = AnalyticsEvent['name']

const ALLOWED: Record<EventName, readonly string[]> = {
  'sign-in': ['method'],
  answer: ['kind'],
  'track-finished': ['track'],
  share: ['kind', 'destination'],
  'visit-from-share': ['campaign'],
}

const KEPT_PARAMETERS = ['utm_source', 'utm_medium', 'utm_campaign']
const PRIVATE_PATHS: Array<[RegExp, string]> = [[/^\/checks\/[^/]+/, '/checks/:id']]
const SCRUB_FUNCTION = 'licodeScrub'

interface Tracker {
  track: (name: string, data: Record<string, string>) => void
}

interface Payload {
  url?: string
  referrer?: string
  name?: string
  data?: Record<string, unknown>
  [field: string]: unknown
}

declare global {
  interface Window {
    umami?: Tracker
    licodeScrub?: (type: string, payload: Payload) => Payload | false
  }
}

function cleanPath(path: string) {
  for (const [pattern, replacement] of PRIVATE_PATHS) {
    if (pattern.test(path)) return path.replace(pattern, replacement)
  }
  return path
}

function cleanAddress(address: string) {
  const url = new URL(address, 'https://licode.invalid')
  const kept = new URLSearchParams()
  for (const name of KEPT_PARAMETERS) {
    const value = url.searchParams.get(name)
    if (value !== null) kept.set(name, value)
  }
  let query = ''
  if (kept.size > 0) query = `?${kept.toString()}`
  const path = `${cleanPath(url.pathname)}${query}`
  if (address.startsWith('/')) return path
  return `${url.origin}${path}`
}

function knownEvent(name: string): name is EventName {
  return Object.hasOwn(ALLOWED, name)
}

function allowedData(name: string, data: Record<string, unknown> | undefined) {
  if (!knownEvent(name)) return false
  return Object.keys(data ?? {}).every((key) => ALLOWED[name].includes(key))
}

function ownPage(referrer: string, hostname: unknown) {
  if (referrer.startsWith('/')) return true
  return new URL(referrer).hostname === hostname
}

function cleaned(payload: Payload): Payload | false {
  if (payload.name !== undefined && !allowedData(payload.name, payload.data)) return false
  const result: Payload = {...payload}
  if (typeof payload.url === 'string') result.url = cleanAddress(payload.url)
  if (typeof payload.referrer === 'string' && payload.referrer !== '' && ownPage(payload.referrer, payload.hostname)) {
    result.referrer = cleanAddress(payload.referrer)
  }
  return result
}

/**
 * Runs before every send. Returning false cancels it. The tracker sends a LiCode referrer as a bare path after a
 * route change, and any payload this can't read is cancelled rather than sent unscrubbed.
 */
export function scrub(_type: string, payload: Payload): Payload | false {
  try {
    return cleaned(payload)
  } catch {
    return false
  }
}

const pending: AnalyticsEvent[] = []

function send(event: AnalyticsEvent, tracker: Tracker) {
  const {name, ...data} = event
  tracker.track(name, data)
}

/** Record an event now, or once the tracker has loaded. Without a tracker it is dropped. */
export function trackEvent(event: AnalyticsEvent) {
  if (window.umami) {
    send(event, window.umami)
    return
  }
  pending.push(event)
}

export function flushPending() {
  const tracker = window.umami
  if (!tracker) {
    pending.length = 0
    return
  }
  for (const event of pending.splice(0)) send(event, tracker)
}

/** Expose `scrub` to the tracker, and send what was recorded before it loaded. */
export function installAnalytics() {
  window[SCRUB_FUNCTION] = scrub
  window.addEventListener('load', flushPending, {once: true})
  const campaign = new URLSearchParams(window.location.search)
  if (campaign.get('utm_medium') === 'share') trackEvent({name: 'visit-from-share', campaign: campaign.get('utm_campaign') ?? 'unknown'})
}
