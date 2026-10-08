/**
 * What a share sends: a LiCode address, tagged for attribution, and a line of text. A challenge quotes the case's
 * question and never an answer. A finished track names the track, and the score appears only when the learner asks.
 * Sharing LiCode itself sends the homepage with the site's pitch.
 */

export type ShareKind = 'challenge' | 'track' | 'site'
export type Destination = 'linkedin' | 'x' | 'copy' | 'native'

export interface SharePage {
  kind: ShareKind
  path: string
  title: string
  text: string
  score: string | null
}

export const X_POST_LIMIT = 280
export const X_LINK_LENGTH = 23
const CHALLENGE_TAIL = ' I made my call on LiCode. Make yours.'
const SITE_POST =
  "Don't rubber-stamp AI slop. Take your review judgment back on real changes from prominent open-source projects."
const ELLIPSIS = '…'

function fitted(question: string) {
  const room = X_POST_LIMIT - X_LINK_LENGTH - 1 - CHALLENGE_TAIL.length
  if (question.length <= room) return question
  return `${question.slice(0, room - ELLIPSIS.length).trimEnd()}${ELLIPSIS}`
}

export function challengePage(path: string, question: string): SharePage {
  const plain = question.replaceAll('`', '')
  return {kind: 'challenge', path, title: plain, text: `${fitted(plain)}${CHALLENGE_TAIL}`, score: null}
}

export function trackPage(path: string, title: string, cases: number, language: string, firstTryCorrect: number): SharePage {
  return {
    kind: 'track',
    path,
    title: `${title} on LiCode`,
    text: `I finished the ${title} track on LiCode, ${cases} cases in ${language}.`,
    score: `${firstTryCorrect} of ${cases} right first time.`,
  }
}

export function sitePage(): SharePage {
  return {kind: 'site', path: '/', title: 'LiCode', text: SITE_POST, score: null}
}

export function postText(page: SharePage, withScore: boolean) {
  if (withScore && page.score !== null) return `${page.text} ${page.score}`
  return page.text
}

export function sharedUrl(origin: string, page: SharePage, destination: Destination) {
  const url = new URL(page.path, origin)
  url.searchParams.set('utm_source', destination)
  url.searchParams.set('utm_medium', 'share')
  url.searchParams.set('utm_campaign', page.kind)
  return url.toString()
}

export function destinationUrl(origin: string, page: SharePage, destination: 'linkedin' | 'x', withScore: boolean) {
  const shared = sharedUrl(origin, page, destination)
  switch (destination) {
    case 'linkedin': {
      const url = new URL('https://www.linkedin.com/sharing/share-offsite/')
      url.searchParams.set('url', shared)
      return url.toString()
    }
    case 'x': {
      const url = new URL('https://x.com/intent/post')
      url.searchParams.set('text', postText(page, withScore))
      url.searchParams.set('url', shared)
      return url.toString()
    }
  }
}
