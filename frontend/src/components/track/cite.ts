import type {TrackCase, UnwindCite} from '../../types'

/** How a citation reads on the page, as a link to the line it names in the change or in a context view. */

export function citeText(cite: UnwindCite, trackCase: TrackCase) {
  switch (cite.kind) {
    case 'diff':
      if (cite.side === 'old') return `${cite.path}:${cite.line} before`
      return `${cite.path}:${cite.line}`
    case 'view':
      return `${viewLabel(cite.view, trackCase)} line ${cite.line}`
  }
}

export function citeName(cite: UnwindCite, trackCase: TrackCase) {
  switch (cite.kind) {
    case 'diff':
      return `Show ${citeText(cite, trackCase)} in the change`
    case 'view':
      return `Show line ${cite.line} of ${viewLabel(cite.view, trackCase)}`
  }
}

function viewLabel(key: string, trackCase: TrackCase) {
  return trackCase.views.find((view) => view.key === key)?.label ?? key
}

export function citeKey(cite: UnwindCite) {
  switch (cite.kind) {
    case 'diff':
      return `${cite.path}-${cite.side}-${cite.line}`
    case 'view':
      return `${cite.view}-${cite.line}`
  }
}
