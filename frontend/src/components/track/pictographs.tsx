import {
  ArrowSwitchIcon,
  BeakerIcon,
  BookIcon,
  ChecklistIcon,
  CodeIcon,
  FileCodeIcon,
  FileDiffIcon,
  FilterIcon,
  GitMergeIcon,
  GitPullRequestClosedIcon,
  GitPullRequestIcon,
  HistoryIcon,
  HourglassIcon,
  type Icon,
  IssueOpenedIcon,
  ShieldIcon,
  SkipIcon,
  TagIcon,
  ToolsIcon,
  UndoIcon,
} from '@primer/octicons-react'
import type {SourceKind, TrackView, UnwindCite, UnwindOutcome} from '../../types'

/**
 * The page's pictographs, each chosen from data the case already has. One pictograph means one thing everywhere, so
 * a reader learns it once and stops reading the word beside it.
 */

/** The kind of move a direction makes. Startup allows only these four keys, so any other is a bug. */
export function directionIcon(key: string): Icon {
  switch (key) {
    case 'carry':
      return GitMergeIcon
    case 'narrow':
      return FilterIcon
    case 'keep':
      return HistoryIcon
    case 'hold':
      return HourglassIcon
    default:
      throw new Error(`Direction ${key} has no pictograph.`)
  }
}

export function sourceIcon(kind: SourceKind): Icon {
  switch (kind) {
    case 'issue':
      return IssueOpenedIcon
    case 'pull_request':
      return GitPullRequestIcon
    case 'release_notes':
      return TagIcon
    case 'advisory':
      return ShieldIcon
    case 'documentation':
      return BookIcon
  }
}

export function outcomeIcon(outcome: UnwindOutcome): Icon {
  switch (outcome) {
    case 'merged':
      return GitMergeIcon
    case 'merged_then_fixed':
      return ToolsIcon
    case 'merged_then_reverted':
      return UndoIcon
    case 'closed_by_maintainer':
      return GitPullRequestClosedIcon
    case 'superseded':
      return ArrowSwitchIcon
    case 'abandoned':
      return SkipIcon
    case 'authored':
      return CodeIcon
  }
}

export const CHANGE_ICON = FileDiffIcon

/** A context view's pictograph: a checklist for prose, a beaker for tests, and a code file for anything else. */
export function viewIcon(view: Pick<TrackView, 'language' | 'path'>): Icon {
  if (view.language === 'markdown') return ChecklistIcon
  if (/(^|\/)tests?[/_.]|_test\.|\.test\./.test(view.path)) return BeakerIcon
  return FileCodeIcon
}

export function citeIcon(cite: UnwindCite, views: TrackView[]): Icon {
  switch (cite.kind) {
    case 'diff':
      return CHANGE_ICON
    case 'view': {
      const view = views.find((candidate) => candidate.key === cite.view)
      if (!view) return FileCodeIcon
      return viewIcon(view)
    }
  }
}

/** A pictograph that stands for its words: named for screen readers and shown as a tooltip. */
export function Pictograph({icon: Glyph, label}: {icon: Icon; label: string}) {
  return (
    <span className="pictograph" role="img" aria-label={label} title={label}>
      <Glyph size={16} aria-hidden="true" />
    </span>
  )
}

/** A pictograph beside the words it repeats, hidden from screen readers so they hear the words once. */
export function Glyph({icon: Shown}: {icon: Icon}) {
  return (
    <span className="glyph" aria-hidden="true">
      <Shown size={16} />
    </span>
  )
}
