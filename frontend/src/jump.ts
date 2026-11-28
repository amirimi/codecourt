/**
 * Bringing a referenced file, view or line into sight. A reference changes the view first, so the target is found
 * only after the next render. Focus moves with it, and a cited line flashes so the eye lands on it.
 */

import {reducedMotion} from './motion'

const FLASH_MS = 1_500

export function lineAnchor(path: string, side: 'old' | 'new', line: number) {
  return `line-${side}-${line}-${path.replace(/[^A-Za-z0-9]/g, '-')}`
}

/** A file's anchor, distinct for every distinct path. */
export function fileAnchor(path: string) {
  return `file-${encodeURIComponent(path)}`
}

export function viewLineAnchor(view: string, line: number) {
  return `view-${view.replace(/[^A-Za-z0-9]/g, '-')}-line-${line}`
}

function movedOn(origin: Element | null) {
  const current = document.activeElement
  return current !== null && current !== origin && current !== document.body
}

/**
 * Remember where focus is when an action starts. When the action lands, its jump runs only if the person has not
 * moved on to something else while it was in flight, such as opening the editor during a run.
 */
export function holdFocus() {
  const origin = document.activeElement
  return {
    movedOn: () => movedOn(origin),
    reveal: (id: string) => {
      if (!movedOn(origin)) revealElement(id)
    },
  }
}

/**
 * Scroll to and focus a target once the view has rendered. If the person moves focus to something else in the
 * meantime, such as the editor, the jump is dropped. Focus that a re-render dropped to the page does not count.
 */
export function revealElement(id: string, flash = false) {
  const focusedWhenAsked = document.activeElement
  window.requestAnimationFrame(() =>
    window.requestAnimationFrame(() => {
      if (movedOn(focusedWhenAsked)) return
      const element = document.getElementById(id)
      if (!element) return
      let block: ScrollLogicalPosition = 'nearest'
      if (flash) block = 'center'
      let behavior: ScrollBehavior = 'smooth'
      if (reducedMotion()) behavior = 'auto'
      element.scrollIntoView({block, behavior})
      if (element.tabIndex < 0 && !element.hasAttribute('tabindex')) element.setAttribute('tabindex', '-1')
      element.focus({preventScroll: true})
      if (!flash) return
      const row = element.closest('tr') ?? element
      row.classList.add('is-flashing')
      window.setTimeout(() => row.classList.remove('is-flashing'), FLASH_MS)
    }),
  )
}

/** Scroll a target to the middle of its scroller once the view has rendered, leaving focus where it is. */
export function bringIntoView(id: string) {
  window.requestAnimationFrame(() =>
    window.requestAnimationFrame(() => {
      let behavior: ScrollBehavior = 'smooth'
      if (reducedMotion()) behavior = 'auto'
      document.getElementById(id)?.scrollIntoView({block: 'center', behavior})
    }),
  )
}

/** Select a view, then scroll its panel, or a target inside it, into sight. */
export function jumpTo(selectView: (view: string) => void, view: string, targetId: string, flash = false) {
  selectView(view)
  revealElement(targetId, flash)
}
