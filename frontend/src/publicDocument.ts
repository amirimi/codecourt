/**
 * The page as the server wrote it, which stays readable until a screen has something to show. The stylesheet hides
 * `#root` while that document is there, so a visitor meets one page and one heading at a time. If the bundle, the
 * session or the content never arrives, the public text and its links are still what they see.
 */

function publicDocument() {
  return document.querySelector<HTMLElement>('body > .prerender')
}

export function publicDocumentShown() {
  return publicDocument() !== null
}

/** Give the page to the app. Someone reading by keyboard keeps a place in it. */
export function takeOver() {
  const shown = publicDocument()
  if (shown === null) return
  const reading = shown.contains(document.activeElement)
  shown.remove()
  if (reading) focusMain()
}

export function focusMain() {
  const main = document.querySelector('main')
  if (!(main instanceof HTMLElement)) return
  main.tabIndex = -1
  main.focus({preventScroll: true})
  main.removeAttribute('tabindex')
}
