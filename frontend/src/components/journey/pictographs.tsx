import {
  AlertIcon,
  ArrowSwitchIcon,
  BeakerIcon,
  BookIcon,
  ChecklistIcon,
  CodeIcon,
  CodeReviewIcon,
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
  PackageIcon,
  ShieldIcon,
  SkipIcon,
  TagIcon,
  TerminalIcon,
  ToolsIcon,
  UndoIcon,
} from '@primer/octicons-react'
import type {EventKind, SourceKind, JourneyView, UnwindCite, UnwindOutcome, ViewKind} from '../../types'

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
    case 'revised_before_merge':
      return CodeReviewIcon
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

/** A context view's pictograph, from the kind the server read off its path and first line. */
export function viewIcon(kind: ViewKind): Icon {
  switch (kind) {
    case 'code':
      return FileCodeIcon
    case 'library':
      return PackageIcon
    case 'session':
      return TerminalIcon
    case 'prose':
      return ChecklistIcon
    case 'tests':
      return BeakerIcon
  }
}

/** What happened on a dated event, shown on its tab. A tag means a release here and on a release-notes link. */
export function eventIcon(kind: EventKind): Icon {
  switch (kind) {
    case 'reviewed':
      return CodeReviewIcon
    case 'merged':
      return GitMergeIcon
    case 'released':
      return TagIcon
    case 'broke':
      return AlertIcon
    case 'disclosed':
      return ShieldIcon
    case 'reverted':
      return UndoIcon
  }
}

export function citeIcon(cite: UnwindCite, views: JourneyView[]): Icon {
  switch (cite.kind) {
    case 'diff':
      return CHANGE_ICON
    case 'view': {
      const view = views.find((candidate) => candidate.key === cite.view)
      if (!view) return FileCodeIcon
      return viewIcon(view.kind)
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
