export type Side = 'old' | 'new'

export interface CitedLine {
  path: string
  side: Side
  line: number
}

export interface CaseIntroduction {
  question: string | null
  heading: string
  situation: string
  area: string
  context: string | null
  language: string
  file_count: number
  changed_lines: number
  project: string
  version_context: string | null
  original_title: string
}

export interface CaseLink {
  key: string
  title: string
  url: string
}

export interface CatalogJourney extends JourneySummary {
  cases: CaseLink[]
}

export interface JourneysResponse {
  journeys: CatalogJourney[]
}

export interface Specimen {
  key: string
  url: string
  introduction: CaseIntroduction
  path: string
  patch: string
  shown_lines: number
  additions: number
  deletions: number
}

export interface HomeResponse {
  specimen: Specimen
  in_progress: OtherJourney[]
  call_count: number
  journey: JourneySummary
  other_journeys: OtherJourney[]
  topics: TopicLabel[]
}

export interface CallEntry {
  kind: 'call'
  id: string
  title: string
  journey: string
  direction: string
  url: string
  at: string
}

export interface HistoryResponse {
  entries: CallEntry[]
}

export interface SettingsResponse {
  calls: number
}

export type JourneyStepState = 'done' | 'next'

export interface JourneyStep {
  key: string
  position: number
  title: string
  topic: string
  url: string
  state: JourneyStepState
}

export interface JourneyProgress {
  total: number
  completed: number
  finished: boolean
  streak: number
  next: {key: string; position: number; title: string; url: string} | null
  steps: JourneyStep[]
}

/** The parts of one codebase that every case of a journey reuses. */
export interface Service {
  repository: string
  parts: Array<{name: string; signature: string}>
}

export interface Journey {
  key: string
  title: string
  page_title: string
  language: string
  language_page: {label: string; url: string} | null
  destination: string
  introduction: string
  url: string
  service: Service | null
}

export interface JourneySummary extends Journey {
  progress: JourneyProgress
}

/** The journey to take after a finished one. */
export interface FollowingJourney {
  title: string
  destination: string
  url: string
}

/** `following` is null until the journey is finished, and again once every journey is. */
export interface JourneyStanding {
  progress: JourneyProgress
  following: FollowingJourney | null
}

export interface JourneyResponse extends JourneyStanding {
  journey: Journey
}

export type ViewKind = 'code' | 'library' | 'session' | 'prose' | 'tests'

export interface JourneyView {
  key: string
  label: string
  path: string
  language: string
  source: string
  kind: ViewKind
}

export interface JourneyCase {
  key: string
  position: number
  title: string
  page_title: string
  topic: string
  situation: string
  repository: string
  language: string
  introduction: CaseIntroduction
  directions: JourneyDirection[]
  illustration: JourneyIllustration | null
  views: JourneyView[]
  patch: string
  file_count: number
  additions: number
  deletions: number
}

export type ProvenanceKind = 'adapted' | 'authored'

export interface JourneyDirection {
  key: string
  label: string
  detail: string
}

export type UnwindCite = ({kind: 'diff'} & CitedLine) | {kind: 'view'; view: string; line: number}

export interface IllustrationStep {
  title: string
  text: string
  cite: UnwindCite
  lit: string[]
  warn: string[]
}

export interface IllustrationScene {
  key: string
  label: string
  hide: string[]
  steps: IllustrationStep[]
}

export interface JourneyIllustration {
  label: string
  svg: string
  scenes: IllustrationScene[]
}

export type SourceKind = 'issue' | 'pull_request' | 'release_notes' | 'advisory' | 'documentation'

export type UnwindOutcome =
  | 'merged'
  | 'merged_then_fixed'
  | 'merged_then_reverted'
  | 'revised_before_merge'
  | 'closed_by_maintainer'
  | 'superseded'
  | 'abandoned'
  | 'authored'

export interface UnwindSource {
  label: string
  url: string
  quote: string
  kind: SourceKind
}

export type EventKind = 'reviewed' | 'merged' | 'released' | 'broke' | 'disclosed' | 'reverted'

export interface UnwindEvent {
  date: string | null
  kind: EventKind | null
  tab: string | null
  title: string
  text: string
  aside: string | null
  cites: UnwindCite[]
  sources: UnwindSource[]
  scene: IllustrationScene | null
}

export interface JourneyUnwind {
  heading: string
  outcome: UnwindOutcome
  checked_through: string | null
  illustration: string | null
  events: UnwindEvent[]
}

export interface JourneyAttempt {
  id: string
  seen: boolean
  direction: string
  direction_label: string
  note: string | null
  echo: string
  taken: {key: string; label: string; heading: string}
  unwind: JourneyUnwind
  provenance: {kind: ProvenanceKind; label: string; note: string; link_label: string; link_url: string}
  lesson: string
  report: CaseReport | null
}

export type ReportReason = 'record_wrong' | 'too_much_context' | 'other'

export interface CaseReport {
  reason: ReportReason
  note: string | null
}

export interface OtherJourney {
  key: string
  title: string
  url: string
  completed: number
  total: number
}

export interface AboutJourney {
  key: string
  title: string
  url: string
  cases: CaseLink[]
}

export interface SitePageSegment {
  text: string
  href: string | null
}

export type SitePageBlock = {kind: 'paragraph'; segments: SitePageSegment[]} | {kind: 'code'; label: string; code: string}

export interface SitePageSection {
  heading: string | null
  anchor: string | null
  blocks: SitePageBlock[]
}

export interface SitePageResponse {
  page_title: string
  heading: string
  author: string | null
  updated: string | null
  sections: SitePageSection[]
}

export interface LanguageJourney extends AboutJourney {
  destination: string
}

export interface LanguageGroup {
  heading: string
  text: string | null
  journeys: LanguageJourney[]
}

export interface LanguageResponse {
  page_title: string
  heading: string
  sections: SitePageSection[]
  groups: LanguageGroup[]
}

export interface AboutResponse {
  page: SitePageResponse
  journeys: AboutJourney[]
}

export interface CaseResponse extends JourneyStanding {
  journey: Journey
  case: JourneyCase
  attempt: JourneyAttempt | null
}

export type TopicGroup = 'repositories' | 'codecourt' | 'more' | 'added'

export interface TopicLabel {
  key: string
  label: string
}

export interface OfferedTopic extends TopicLabel {
  group: TopicGroup
}

export interface ResolvedTopic extends TopicLabel {
  suggestion: TopicLabel | null
}

export type AddAnswer = {kind: 'added'; topic: TopicLabel} | {kind: 'refused'; message: string} | {kind: 'suggested'; suggestion: TopicLabel}

export interface TopicsResponse {
  topics: OfferedTopic[]
  selected: string[]
  save_cap: number
  source: 'github' | 'codecourt'
  github_connected: boolean
  dependencies_pending: boolean
}
