/**
 * The parts of the document that belong to one address: its description, canonical, robots, previews, structured data and
 * the outcome a case carries for search. The server writes them for a direct visit. After a move inside the app they are
 * taken from the server's own page for the new address, so both ways in end with the same document.
 */

const OWNED_IN_HEAD = [
  'meta[name="description"]',
  'meta[name="robots"]',
  'meta[property^="og:"]',
  'meta[name^="twitter:"]',
  'link[rel="canonical"]',
  'link[rel="alternate"]',
  'script[type="application/ld+json"]',
].join(', ')
const OUTCOME = 'body > .gated'

/** Remove what the address just left had declared. */
export function clearRouteMetadata() {
  for (const element of document.head.querySelectorAll(OWNED_IN_HEAD)) element.remove()
  for (const element of document.querySelectorAll(OUTCOME)) element.remove()
}

function adopt(page: Document) {
  clearRouteMetadata()
  for (const element of page.head.querySelectorAll(OWNED_IN_HEAD)) document.head.append(document.importNode(element, true))
  for (const element of page.querySelectorAll(OUTCOME)) document.body.append(document.importNode(element, true))
}

/**
 * Declare what the server declares for an address. The request carries no cookie, because the page is the same for
 * everyone. A newer move aborts it, and a page that can't be read leaves the document declaring nothing.
 */
export async function adoptRouteMetadata(path: string, signal: AbortSignal) {
  try {
    const response = await fetch(path, {credentials: 'omit', headers: {Accept: 'text/html'}, signal})
    if (!response.headers.get('content-type')?.startsWith('text/html')) return
    const html = await response.text()
    if (signal.aborted) return
    adopt(new DOMParser().parseFromString(html, 'text/html'))
  } catch {
    return
  }
}
