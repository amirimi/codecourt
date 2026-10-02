/**
 * Bringing a referenced file, view or line into sight. A reference changes the view first, so the target is found
 * only after the next render. Focus moves with it, and a cited line flashes so the eye lands on it.
 */

const FLASH_MS = 1_500

export function lineAnchor(path: string, side: 'old' | 'new', line: number) {
  return `line-${side}-${line}-${path.replace(/[^A-Za-z0-9]/g, '-')}`
}

function reducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

export function revealElement(id: string, flash = false) {
  window.requestAnimationFrame(() =>
    window.requestAnimationFrame(() => {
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

/** Select a view, then scroll its panel, or a target inside it, into sight. */
export function jumpTo(selectView: (view: string) => void, view: string, targetId: string, flash = false) {
  selectView(view)
  revealElement(targetId, flash)
}
