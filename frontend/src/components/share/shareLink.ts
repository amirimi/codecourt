import {plainText} from '../../inlineCode'

/**
 * What a share sends: a CodeCourt address, tagged for attribution, and a line of text. A challenge quotes the case's
 * question and never an answer. A finished journey names the journey and how many cases it holds, and never a score.
 * Sharing CodeCourt itself sends the homepage with the headline its preview shows.
 */

export const SHARE_KINDS = ['challenge', 'journey', 'site'] as const
export const SHARE_SOURCES = ['linkedin', 'x', 'copy', 'native'] as const
export const SHARE_MEDIUM = 'share'
export type ShareKind = (typeof SHARE_KINDS)[number]
export type Destination = (typeof SHARE_SOURCES)[number]

export interface SharePage {
  kind: ShareKind
  path: string
  title: string
  text: string
}

export const X_POST_LIMIT = 280
export const X_LINK_LENGTH = 23
const CHALLENGE_TAIL = ' I made my call on CodeCourt. Make yours.'
const SITE_TITLE = 'CodeCourt · AI writes the code. You still answer for it.'
const SITE_POST =
  'AI writes the code. You still answer for it. Keep your judgment sharp on real open-source changes.'
const ELLIPSIS = '…'

function fitted(question: string) {
  const room = X_POST_LIMIT - X_LINK_LENGTH - 1 - CHALLENGE_TAIL.length
  if (question.length <= room) return question
  return `${question.slice(0, room - ELLIPSIS.length).trimEnd()}${ELLIPSIS}`
}

export function challengePage(path: string, question: string): SharePage {
  const plain = plainText(question)
  return {kind: 'challenge', path, title: plain, text: `${fitted(plain)}${CHALLENGE_TAIL}`}
}

export function journeyPage(path: string, title: string, cases: number, language: string): SharePage {
  return {
    kind: 'journey',
    path,
    title: `${title} on CodeCourt`,
    text: `I finished the ${title} journey on CodeCourt, ${cases} cases in ${language}.`,
  }
}

export function sitePage(): SharePage {
  return {kind: 'site', path: '/', title: SITE_TITLE, text: SITE_POST}
}

export function postText(page: SharePage) {
  return page.text
}

export function sharedUrl(origin: string, page: SharePage, destination: Destination) {
  const url = new URL(page.path, origin)
  url.searchParams.set('utm_source', destination)
  url.searchParams.set('utm_medium', SHARE_MEDIUM)
  url.searchParams.set('utm_campaign', page.kind)
  return url.toString()
}

export function destinationUrl(origin: string, page: SharePage, destination: 'linkedin' | 'x') {
  const shared = sharedUrl(origin, page, destination)
  switch (destination) {
    case 'linkedin': {
      const url = new URL('https://www.linkedin.com/sharing/share-offsite/')
      url.searchParams.set('url', shared)
      return url.toString()
    }
    case 'x': {
      const url = new URL('https://x.com/intent/post')
      url.searchParams.set('text', postText(page))
      url.searchParams.set('url', shared)
      return url.toString()
    }
  }
}
