import {SHARE_KINDS, SHARE_MEDIUM, SHARE_SOURCES, type Destination, type ShareKind} from './components/share/shareLink'

/**
 * Page views and seven named events for the self-hosted Umami instance. The server adds the tracker only when analytics
 * is configured, so everything here does nothing in local runs and tests. Every payload passes through `scrub` first,
 * which removes every query parameter except a known set of campaign tags, cuts another site's address to its origin, and
 * cancels anything it doesn't recognise. No event carries who someone is or what they answered.
 */

export type AnalyticsEvent =
  | {name: 'sign-in'; method: 'redirect' | 'one_tap'}
  | {name: 'practice-start'}
  | {name: 'answer'; kind: 'journey'}
  | {name: 'journey-finished'; journey: string}
  | {name: 'share'; kind: ShareKind; destination: 'linkedin' | 'x' | 'copy-link' | 'copy-post' | 'native'}
  | {name: 'visit-from-share'; campaign: ShareKind}
  | {name: 'onboarding'; step: 'github' | 'topics'; action: 'continue' | 'skip'}

type EventName = AnalyticsEvent['name']
type Accepts = (value: unknown) => boolean

function oneOf(...accepted: readonly string[]): Accepts {
  return (value) => typeof value === 'string' && accepted.includes(value)
}

const JOURNEY_KEY = /^[a-z0-9-]{1,80}$/
const isJourneyKey: Accepts = (value) => typeof value === 'string' && JOURNEY_KEY.test(value)

const ALLOWED: Record<EventName, Record<string, Accepts>> = {
  'sign-in': {method: oneOf('redirect', 'one_tap')},
  'practice-start': {},
  answer: {kind: oneOf('journey')},
  'journey-finished': {journey: isJourneyKey},
  share: {kind: oneOf(...SHARE_KINDS), destination: oneOf('linkedin', 'x', 'copy-link', 'copy-post', 'native')},
  'visit-from-share': {campaign: oneOf(...SHARE_KINDS)},
  onboarding: {step: oneOf('github', 'topics'), action: oneOf('continue', 'skip')},
}

const CAMPAIGN_PARAMETERS = ['utm_source', 'utm_medium', 'utm_campaign'] as const
const REFERRING_PRODUCTS: readonly string[] = ['chatgpt.com']
const LAUNCH = {source: 'linkedin', medium: 'social', campaign: 'review-launch'}
const SCRUB_FUNCTION = 'codeCourtScrub'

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
    codeCourtScrub?: (type: string, payload: Payload) => Payload | false
  }
}

type Attribution =
  | {kind: 'share'; source: Destination; campaign: ShareKind}
  | {kind: 'launch'}
  | {kind: 'product'; source: string}

/**
 * Where a visit says it came from, when an address carries exactly one known set of campaign tags. Anyone can write a
 * tag, so a partial, repeated or unknown one counts as no tag at all.
 */
export function attributionOf(parameters: URLSearchParams): Attribution | null {
  if (CAMPAIGN_PARAMETERS.some((name) => parameters.getAll(name).length > 1)) return null
  const [given, medium, campaign] = CAMPAIGN_PARAMETERS.map((name) => parameters.get(name))
  if (given !== null && REFERRING_PRODUCTS.includes(given) && medium === null && campaign === null) return {kind: 'product', source: given}
  if (given === LAUNCH.source && medium === LAUNCH.medium && campaign === LAUNCH.campaign) return {kind: 'launch'}
  const source = SHARE_SOURCES.find((known) => known === given)
  const kind = SHARE_KINDS.find((known) => known === campaign)
  if (medium !== SHARE_MEDIUM || source === undefined || kind === undefined) return null
  return {kind: 'share', source, campaign: kind}
}

function attributionQuery(attribution: Attribution | null) {
  if (attribution === null) return ''
  switch (attribution.kind) {
    case 'share':
      return `?utm_source=${attribution.source}&utm_medium=${SHARE_MEDIUM}&utm_campaign=${attribution.campaign}`
    case 'launch':
      return `?utm_source=${LAUNCH.source}&utm_medium=${LAUNCH.medium}&utm_campaign=${LAUNCH.campaign}`
    case 'product':
      return `?utm_source=${attribution.source}`
  }
}

function cleanAddress(address: string) {
  const url = new URL(address, 'https://codecourt.invalid')
  const path = `${url.pathname}${attributionQuery(attributionOf(url.searchParams))}`
  if (address.startsWith('/')) return path
  return `${url.origin}${path}`
}

/** A CodeCourt page keeps its path. Any other site keeps only its origin, and an address that is not on the web is dropped. */
function cleanReferrer(referrer: string, hostname: unknown) {
  if (referrer === '') return ''
  if (referrer.startsWith('/')) return new URL(referrer, 'https://codecourt.invalid').pathname
  const url = new URL(referrer)
  if (url.hostname === hostname) return `${url.origin}${url.pathname}`
  if (url.protocol === 'https:' || url.protocol === 'http:') return url.origin
  return ''
}

function knownEvent(name: string): name is EventName {
  return Object.hasOwn(ALLOWED, name)
}

function allowedData(name: string, data: Record<string, unknown> | undefined) {
  if (!knownEvent(name)) return false
  const accepted = ALLOWED[name]
  const given = data ?? {}
  return Object.keys(given).length === Object.keys(accepted).length
    && Object.entries(accepted).every(([property, accepts]) => accepts(given[property]))
}

function cleaned(payload: Payload): Payload | false {
  if (payload.name !== undefined && !allowedData(payload.name, payload.data)) return false
  const result: Payload = {...payload}
  if (typeof payload.url === 'string') result.url = cleanAddress(payload.url)
  if (typeof payload.referrer === 'string') result.referrer = cleanReferrer(payload.referrer, payload.hostname)
  return result
}

/**
 * Runs before every send. Returning false cancels it. The tracker sends a CodeCourt referrer as a bare path after a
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
export function journeyEvent(event: AnalyticsEvent) {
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
  const attribution = attributionOf(new URLSearchParams(window.location.search))
  if (attribution?.kind === 'share') journeyEvent({name: 'visit-from-share', campaign: attribution.campaign})
}
