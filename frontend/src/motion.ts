/**
 * The one motion on a journey case: keeping a call swaps Unwind into the code's place. Every block is measured before
 * the page reorders and again after, then slides from where it was to where it is, so the reader sees the code move
 * below rather than vanish. Unwind fades in from where the call was, stacked above the code only while the motion runs,
 * so nothing it holds covers a dialog afterwards. Nothing moves for a reader who asks for reduced motion, and nothing
 * else on the page animates.
 */

export const SWAP_MS = 420
const SWAP_EASING = 'cubic-bezier(.2,.7,.2,1)'
const UNWIND_FROM_CALL = 56
const STACKED = 'is-swapping'

export interface SwapTargets {
  code: HTMLElement
  entering: HTMLElement
  enteringFrom: number
}

export function reducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

export function topsOf(elements: HTMLElement[]) {
  return new Map(elements.map((element) => [element, element.getBoundingClientRect().top]))
}

export function unwindStart(callTop: number) {
  return callTop + UNWIND_FROM_CALL
}

function offset(from: number, element: HTMLElement) {
  return `translateY(${from - element.getBoundingClientRect().top}px)`
}

function slide(element: HTMLElement, from: number) {
  const start = offset(from, element)
  if (start === 'translateY(0px)') return
  element.animate([{transform: start}, {transform: 'translateY(0)'}], {duration: SWAP_MS, easing: SWAP_EASING})
}

function slideDimmed(element: HTMLElement, from: number) {
  element.animate(
    [{transform: offset(from, element), opacity: 1}, {opacity: 0.25, offset: 0.45}, {transform: 'translateY(0)', opacity: 1}],
    {duration: SWAP_MS, easing: SWAP_EASING},
  )
}

function fadeIn(element: HTMLElement, from: number) {
  element.animate(
    [{transform: offset(from, element), opacity: 0}, {opacity: 1, offset: 0.6}, {transform: 'translateY(0)', opacity: 1}],
    {duration: SWAP_MS, easing: SWAP_EASING},
  )
}

/** Slide every measured block from its old top, dimming the code on its way down, and bring Unwind in. */
export function swap(before: Map<HTMLElement, number>, {code, entering, enteringFrom}: SwapTargets) {
  if (reducedMotion()) return
  const column = entering.parentElement
  column?.classList.add(STACKED)
  window.setTimeout(() => column?.classList.remove(STACKED), SWAP_MS)
  for (const [element, from] of before) {
    if (element === code) slideDimmed(element, from)
    else slide(element, from)
  }
  fadeIn(entering, enteringFrom)
}
