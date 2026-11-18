import type {JourneyCase, UnwindCite} from '../../types'

/** How a citation reads on the page, as a link to the line it names in the change or in a context view. */

function fileName(path: string) {
  return path.slice(path.lastIndexOf('/') + 1)
}

/** The short form beside a citation's pictograph: the file or view and the line. */
export function citeText(cite: UnwindCite, journeyCase: JourneyCase) {
  switch (cite.kind) {
    case 'diff':
      if (cite.side === 'old') return `${fileName(cite.path)}:${cite.line} before`
      return `${fileName(cite.path)}:${cite.line}`
    case 'view':
      return `${viewLabel(cite.view, journeyCase)}:${cite.line}`
  }
}

function fullText(cite: UnwindCite, journeyCase: JourneyCase) {
  switch (cite.kind) {
    case 'diff':
      if (cite.side === 'old') return `${cite.path}:${cite.line} before`
      return `${cite.path}:${cite.line}`
    case 'view':
      return `${viewLabel(cite.view, journeyCase)} line ${cite.line}`
  }
}

export function citeName(cite: UnwindCite, journeyCase: JourneyCase) {
  switch (cite.kind) {
    case 'diff':
      return `Show ${fullText(cite, journeyCase)} in the change`
    case 'view':
      return `Show line ${cite.line} of ${viewLabel(cite.view, journeyCase)}`
  }
}

function viewLabel(key: string, journeyCase: JourneyCase) {
  return journeyCase.views.find((view) => view.key === key)?.label ?? key
}

export function citeKey(cite: UnwindCite) {
  switch (cite.kind) {
    case 'diff':
      return `${cite.path}-${cite.side}-${cite.line}`
    case 'view':
      return `${cite.view}-${cite.line}`
  }
}
