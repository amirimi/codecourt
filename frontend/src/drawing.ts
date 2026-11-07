import type {IllustrationScene} from './types'

/**
 * A curator's drawing on the page. The server sends only checked drawing markup. Each copy on the page prefixes every
 * id, so the before and after scenes beside the code and the after-call scene inside Unwind never share one. The
 * curator's id stays on each part as `data-part`, which is what a step names.
 */

const MARKER = /^url\(#(.+)\)$/

export function mountDrawing(svg: string, prefix: string): Element | null {
  const parsed = new DOMParser().parseFromString(svg, 'image/svg+xml')
  const root = parsed.documentElement
  if (root.localName !== 'svg' || parsed.getElementsByTagName('parsererror').length > 0) return null
  for (const element of root.querySelectorAll('[id]')) {
    element.setAttribute('data-part', element.id)
    element.id = `${prefix}-${element.id}`
  }
  for (const element of root.querySelectorAll('[marker-end]')) {
    const reference = element.getAttribute('marker-end') ?? ''
    element.setAttribute('marker-end', reference.replace(MARKER, `url(#${prefix}-$1)`))
  }
  root.setAttribute('aria-hidden', 'true')
  root.setAttribute('focusable', 'false')
  return document.importNode(root, true)
}

/** Give every part exactly the state one step names: lit, marked failing, or hidden by its scene. */
export function showStep(root: Element, scene: IllustrationScene, index: number) {
  const step = scene.steps[index]
  for (const part of root.querySelectorAll('[data-part]')) {
    const name = part.getAttribute('data-part') ?? ''
    part.classList.toggle('is-hidden', scene.hide.includes(name))
    part.classList.toggle('is-lit', step.lit.includes(name))
    part.classList.toggle('is-warn', step.warn.includes(name))
  }
}
