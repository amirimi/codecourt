import type {RunLimits} from './runtime/controller'
import type {RuntimeRecord} from './runtime/protocol'

export type Decision = 'merge' | 'request_changes' | 'need_context'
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

export interface JourneysResponse {
  journeys: JourneySummary[]
}

export interface PatternsResponse {
  investigation: InvestigationPatterns
}

export interface InvestigationPatterns {
  investigation_count: number
  predictions: number
  uncertain: number
  skipped: number
  revised: number
  calls: number
  calls_needing_reaffirmation: number
  kept: number
  prediction_matched_first_settling_run: number
  prediction_differed_from_first_settling_run: number
}

export type ClaimStatus = 'supported' | 'contradicted' | 'unresolved'
export type RequirementRelation = 'meets' | 'differs' | 'no_bearing'

export interface CaseCodeView {
  key: string
  label: string
  path: string
  language: string
  source: string
}

export interface CaseCheck {
  key: string
  label: string
  exercises: string
  settles: boolean
}

export interface PredictionOption {
  key: string
  label: string
  uncertain: boolean
}

export interface InvestigationCase {
  key: string
  title: string
  challenge_url: string
  repository: string
  provenance_label: string
  provenance_note: string
  purpose: string
  language: string
  reviewed_path: string
  function: string
  question: string
  claim: string
  assumption: string
  requirement: {id: string; text: string; source: string}
  comparison_label: string
  comparison_short: string
  predictions: PredictionOption[]
  confidence_labels: Record<string, string>
  checks: CaseCheck[]
  views: CaseCodeView[]
  limitations: string[]
  proposed_source: string
  base_source: string
}

export type VersionObservation = {status: 'observed' | 'incomplete' | 'error'} & Record<string, unknown>

export interface TableRow {
  label: string
  proposed: string
  comparison: string
}

export type RunOutcome =
  | {
      status: 'completed'
      versions: {proposed: VersionObservation; comparison: VersionObservation}
      table: TableRow[]
      trace: {proposed: string[]; comparison: string[]}
    }
  | {status: 'harness_failure'; kind: string; detail: string; exit_status: number | null; stderr: string}

export interface Interpretation {
  status: ClaimStatus
  reason: string
  versions_differ: boolean | null
  requirement: RequirementRelation
  scope: string
}

/** Where a run executed, what bounded it, and how far LiCode can vouch for it, worded by the server. */
export interface ExecutionView {
  where: 'browser' | 'server'
  label: string
  limits: string[]
  command: string | null
  note: string | null
}

export interface InvestigationRun {
  seq: number
  number: number
  id: string
  check: string
  check_label: string
  settles: boolean
  at: string
  duration_ms: number
  snapshot_short: string
  snapshot: string
  edited: boolean
  executed_source: string
  execution: ExecutionView
  stale_reasons: string[]
  outcome: RunOutcome
  interpretation: Interpretation
  kept_as: string | null
}

interface SnapshotBound {
  seq: number
  snapshot: string
  on_current_snapshot: boolean
  at: string
}

export type PredictionRecord =
  | (SnapshotBound & {skipped: true})
  | (SnapshotBound & {
      skipped: false
      expectation: string
      label: string
      confidence: number | null
      confidence_label: string | null
      note: string | null
    })

export interface RevisionRecord extends SnapshotBound {
  after_run: number
  expectation: string
  label: string
  confidence: number | null
  confidence_label: string | null
  note: string | null
}

export interface ReviewCallRecord {
  seq: number
  decision: Decision
  label: string
  note: string | null
  snapshot: string
  covers_current: boolean
  reasons: string[]
  basis: 'recorded' | 'inferred' | 'unknown'
  evidence_runs: number[]
  at: string
}

export interface CallState {
  status: 'none' | 'current' | 'needs_reaffirmation'
  call: number | null
  newer_evidence_runs: number[]
}

export interface Investigation {
  id: string
  case_key: string
  created_at: string
  last_seq: number
  url: string
  view: {seq: number; identity: {snapshot: string; comparison: string; fixture: string; environment: {implementation: string; python: string; platform: string}}}
  current: {
    snapshot: string
    snapshot_short: string
    snapshot_label: string
    fixture_short: string
    edited: boolean
    source: string
    environment: {implementation: string; python: string; platform: string; label: string}
  }
  change: {patch: string; file_count: number; additions: number; deletions: number} | null
  prediction: PredictionRecord | null
  revisions: RevisionRecord[]
  edits: Array<{seq: number; snapshot: string; restored: boolean; at: string}>
  runs: InvestigationRun[]
  decisions: ReviewCallRecord[]
  call: CallState
  kept: Array<{id: string; run: number; at: string; url: string}>
  earlier: InvestigationSummary[]
}

export interface WorkbenchResponse {
  case: InvestigationCase
  investigation: Investigation
  event?: {id: string; seq: number; kind: string}
}

export type InvestigationCommand =
  | {kind: 'predict'; expectation: string; confidence: number | null; note: string | null}
  | {kind: 'skip_prediction'}
  | {kind: 'revise'; expectation: string; confidence: number | null; note: string | null}
  | {kind: 'edit'; source: string}
  | {kind: 'decide'; decision: Decision; note: string | null}
  | {kind: 'keep'; run: number}

export type PendingAction = InvestigationCommand | {kind: 'run'; check: string}

export interface RunPreparation {
  check: string
  script: string
  script_sha256: string
  runtime: RuntimeRecord
  limits: RunLimits
}

export interface CheckSummary {
  id: string
  case_key: string
  title: string
  provenance: string
  check_label: string
  status: ClaimStatus
  reason: string
  kept_at: string
  stale_reasons: string[]
  url: string
}

export type InvestigationStage = 'not_started' | 'predicting' | 'choosing_evidence' | 'deciding' | 'keeping' | 'kept'

export interface InvestigationSummary {
  kind: 'investigation'
  id: string
  case_key: string
  title: string
  provenance: string
  outcome_type: string
  stage: InvestigationStage
  stage_label: string
  unfinished: boolean
  details: string[]
  url: string
  started_at: string
  last_activity: string
  kept: CheckSummary[]
}

export interface CaseEntry {
  key: string
  title: string
  purpose: string
  question: string
  provenance: string
  repository: string
  language: string
  start_url: string
  latest: InvestigationSummary | null
  investigation_count: number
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
  continue: InvestigationSummary[]
  in_progress: OtherJourney[]
  investigation_count: number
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
  entries: Array<CallEntry | (InvestigationSummary & {at: string})>
}

export interface Reproduction {
  seq: number
  at: string
  reproduced: boolean | null
  differences: string[]
  place: string
  detail: string | null
}

interface RecordedCall {
  decision: Decision
  label: string
  note: string | null
  snapshot?: string
  at: string
}

export interface RetainedRecord {
  format: string
  id: string
  kept_at: string
  case: {key: string; title: string; repository: string; provenance: string; provenance_note: string}
  claim: {question: string; text: string; assumption?: string; ownership?: string; scope: string}
  requirement: {id: string; text: string; source: string; basis: string}
  prediction:
    | {skipped: true; meaning: string; snapshot?: string; at: string}
    | {
        skipped?: undefined
        recorded: string
        snapshot?: string
        expectation: string
        label: string
        confidence: number | null
        confidence_label: string | null
        note: string | null
        at: string
      }
  revisions: Array<{after_run: number; snapshot?: string; expectation: string; label: string; confidence_label: string | null; note: string | null; at: string}>
  snapshot: {identity: string; reviewed_path: string; function: string; files: Record<string, string>; edited: boolean; source: string}
  comparison: {identity: string; label: string; source: string}
  test: {check: string; label: string; exercises: string; harness_sha256: string; regression_test: string}
  command?: {argv: string[]; limits: Record<string, number>; note: string}
  execution?: {where: 'browser'; runtime: RuntimeRecord; label: string; script_sha256: string; limits: RunLimits; note: string}
  environment: {implementation: string; python: string; platform: string; runtime?: string}
  observation: {
    provenance: string
    run: number
    run_id: string
    executed_at: string
    duration_ms: number
    exit_status: number
    document: {check: string; environment: Record<string, string>; versions: {proposed: VersionObservation; comparison: VersionObservation}}
  }
  interpretation: Interpretation
  decision: RecordedCall | null
  calls_on_other_code?: Array<{label: string; snapshot: string; reasons: string[]; at: string}>
  limitations: string[]
  reproduction: {file: string; command: string; script: string; script_sha256: string}
}

export type CallBindingStatus = 'none' | 'covers' | 'other_code' | 'other_context' | 'same_code_unknown_context' | 'unknown'

export interface CheckDetail extends CheckSummary {
  record: RetainedRecord
  execution: ExecutionView
  limits: RunLimits
  table: TableRow[]
  comparison_short: string
  call_binding: {status: CallBindingStatus; snapshot: string | null; reasons: string[]}
  current_snapshot_short: string
  reproductions: Reproduction[]
  investigation_url: string
  downloads: {record: string; script: string}
}

export interface SettingsResponse {
  activity: {calls: number; investigations: number; kept_checks: number}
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

export interface Journey {
  key: string
  title: string
  page_title: string
  repository: string
  language: string
  destination: string
  introduction: string
  url: string
  service: Array<{name: string; signature: string}>
  next_step: {label: string; url: string; note: string}
}

export interface JourneySummary extends Journey {
  entry_url: string
  progress: JourneyProgress
}

export interface JourneyResponse {
  journey: Journey
  progress: JourneyProgress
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
  checks_url: string | null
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
  cases: Array<{key: string; title: string; url: string}>
}

export interface SitePageSegment {
  text: string
  href: string | null
}

export interface SitePageSection {
  heading: string | null
  paragraphs: SitePageSegment[][]
}

export interface SitePageResponse {
  page_title: string
  heading: string
  updated: string | null
  sections: SitePageSection[]
}

export interface AboutResponse {
  journeys: AboutJourney[]
}

export interface CaseResponse {
  journey: Journey
  case: JourneyCase
  attempt: JourneyAttempt | null
  progress: JourneyProgress
}

export type TopicGroup = 'repositories' | 'licode' | 'more' | 'added'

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
  source: 'github' | 'licode'
  github_connected: boolean
  dependencies_pending: boolean
}
