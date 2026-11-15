import type {RunLimits} from './runtime/controller'
import type {RuntimeRecord} from './runtime/protocol'

export type Decision = 'merge' | 'request_changes' | 'need_context'
export type CarryOutcome = 'found' | 'looked_nothing' | 'not_now'
export type Side = 'old' | 'new'

export interface CitedLine {
  path: string
  side: Side
  line: number
}

export interface ContextCardMeta {
  key: string
  label: string
}

export interface ContextCard extends ContextCardMeta {
  path: string
  language: string
  from_line: number
  lines_url: string
  source: string
}

export interface Finding {
  key: string
  label: string
  detail: string
}

export interface MotifHit {
  pattern: string
  weight: 'likely' | 'subtle'
}

export interface Motif {
  key: string
  name: string
  move: string
  move_note: string
  command: string
  hits: MotifHit[]
}

export interface ReviewItem {
  slug: string
  repository: string
  version_context: string | null
  title: string
  purpose: string
  language: string
  tier: 'VERBATIM' | 'EXCERPTED'
  findings: Finding[]
  silence: string
  introduction: CaseIntroduction
  context_cards: ContextCardMeta[]
  patch: string
  file_count: number
  additions: number
  deletions: number
}

export interface Judgment {
  id: string
  decision: Decision
  decision_label: string
  reason: string | null
  confidence: number | null
  confidence_label: string | null
  findings_read: boolean
  time_to_judgment_ms: number
  opened_contexts: string[]
  selected_lines: CitedLine[]
}

export interface Scope {
  query: string
  active: boolean
  item_count: number
  archive_url: string
}

export interface Stats {
  response_count: number
  enough_responses: boolean
  counts: Record<Decision, number>
  percentages: Record<Decision, number | null>
  labels: Record<Decision, string>
}

export interface CaseIntroduction {
  question: string | null
  heading: string
  situation: string
  area: string
  background: string | null
  language: string
  file_count: number
  changed_lines: number
  project: string
  version_context: string | null
  original_title: string
}

export interface ReviewCard {
  slug: string
  introduction: CaseIntroduction
  reviewed: boolean
  url: string
}

export interface ItemReference {
  slug: string
  repository: string
  title: string
}

export interface ItemResponse {
  item: ReviewItem
  judgment: Judgment | null
  outcome_url: string
  confidence_labels: Record<string, string>
  scope: Scope
}

export interface RevealItem {
  slug: string
  repository: string
  title: string
  language: string
  patch: string
  file_count: number
  additions: number
  deletions: number
  classification: 'defect' | 'clean' | 'rejected' | 'unresolved'
  outcome: string
  motif: Motif
  difficulty_tier: number
  explanation: string
  commit_url: string
  provenance_label: string
  outcome_url: string
  outcome_link_label: string
  comparison_note: string
  correction: string | null
  argument_for: string | null
  argument_against: string | null
  silence: string
  context_cards: ContextCardMeta[]
}

export interface Diagnosis {
  reason: string
  held: string
  missed: string
  finding_note: string | null
}

export interface MotifHistory {
  observations: number
  surfaced: number
}

export interface RelatedCase {
  key: string
  title: string
  provenance: string
  url: string
}

export interface RevealResponse {
  related_cases: RelatedCase[]
  item: RevealItem
  judgment: Judgment
  diagnosis: Diagnosis | null
  report: CaseReport | null
  motif_history: MotifHistory
  stats: Stats
  carry_url: string
  next_item: ItemReference | null
  next_url: string
  scope: Scope
}

export interface CarryRecord {
  motif_key: string
  motif_name: string
  outcome: CarryOutcome
  outcome_label: string
  item_slug: string
  created_at: string
}

export interface CarryResponse {
  item: ItemReference
  motif: Motif
  carry: CarryRecord | null
  outcome_labels: Record<CarryOutcome, string>
  next_item: ItemReference | null
  next_url: string
  scope: Scope
  related_cases: RelatedCase[]
}

export interface FacetOption {
  value: string
  label: string
  count: number
  selected: boolean
  href: string
}

export interface FacetGroup {
  key: string
  label: string
  options: FacetOption[]
}

export interface ArchiveItem extends ReviewCard {
  motif: string
}

export interface ArchiveResponse {
  items: ArchiveItem[]
  item_count: number
  reviewed_count: number
  response_count: number
  facets: FacetGroup[]
  active_filters: Array<{facet: string; value: string; href: string}>
  scope: Scope
  start_url: string | null
  reviewed_all: boolean
  tracks: TrackSummary[]
}

export interface CarriedMotif {
  motif_key: string
  name: string
  outcome: CarryOutcome | null
  outcome_label: string
}

export interface MotifRow {
  motif_key: string
  name: string
  surfaced: number
  observations: number
  enough: boolean
}

export interface ConfidenceLevel {
  level: number
  label: string
  calls: number
  matched: number
}

export interface PatternsResponse {
  history_count: number
  carried: CarriedMotif[]
  carry_count: number
  found_count: number
  motif_count: number
  motifs: MotifRow[]
  precision: {
    blocked: number
    clean_count: number
    enough: boolean
    personal: number | null
    median: number | null
  } | null
  confidence: {levels: ConfidenceLevel[]; call_count: number; enough: boolean}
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
  rehearsal: {motif_name: string; archive_url: string}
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

export interface PracticeInProgress {
  kind: 'practice'
  slug: string
  title: string
  repository: string
  provenance: string
  outcome_type: string
  stage_label: string
  url: string
}

export interface PracticeEntry {
  kind: 'practice'
  slug: string
  title: string
  repository: string
  provenance: string
  outcome_type: string
  call: string
  outcome: string
  carried: string | null
  url: string
  at: string
}

export interface CaseEntry {
  key: string
  title: string
  purpose: string
  question: string
  provenance: string
  repository: string
  language: string
  motif_name: string
  start_url: string
  latest: InvestigationSummary | null
  investigation_count: number
}

export interface Specimen {
  slug: string
  introduction: CaseIntroduction
  path: string
  patch: string
  shown_lines: number
  additions: number
  deletions: number
}

export interface HomeResponse {
  specimen: Specimen | null
  continue: Array<InvestigationSummary | PracticeInProgress>
  practice: {
    waiting: ReviewCard | null
    remaining_count: number
    item_count: number
    reviewed_count: number
    response_count: number
    archive_url: string
  }
  investigate: CaseEntry[]
  kept_count: number
  investigation_count: number
  last_carry: CarryRecord | null
  track: TrackSummary
  other_tracks: OtherTrack[]
  topics: TopicLabel[]
}

export interface HistoryResponse {
  investigations: InvestigationSummary[]
  kept_count: number
  practice: PracticeEntry[]
  practice_in_progress: PracticeInProgress | null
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
  activity: {practice_calls: number; investigations: number; kept_checks: number}
}

export type TrackStepState = 'done' | 'next' | 'open'

export interface TrackStep {
  key: string
  position: number
  title: string
  topic: string
  url: string
  state: TrackStepState
}

export interface TrackProgress {
  total: number
  completed: number
  finished: boolean
  streak: number
  next: {key: string; position: number; title: string; url: string} | null
  steps: TrackStep[]
}

export interface Track {
  key: string
  title: string
  repository: string
  language: string
  destination: string
  introduction: string
  url: string
  service: Array<{name: string; signature: string}>
  next_step: {label: string; url: string; note: string}
}

export interface TrackSummary extends Track {
  progress: TrackProgress
}

export interface TrackResponse {
  track: Track
  progress: TrackProgress
}

export type ViewKind = 'code' | 'library' | 'session' | 'prose' | 'tests'

export interface TrackView {
  key: string
  label: string
  path: string
  language: string
  source: string
  kind: ViewKind
}

export interface TrackCase {
  key: string
  position: number
  title: string
  topic: string
  situation: string
  repository: string
  language: string
  introduction: CaseIntroduction
  directions: TrackDirection[]
  illustration: TrackIllustration | null
  views: TrackView[]
  patch: string
  file_count: number
  additions: number
  deletions: number
}

export type ProvenanceKind = 'adapted' | 'authored'

export interface TrackDirection {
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

export interface TrackIllustration {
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

export interface TrackUnwind {
  heading: string
  outcome: UnwindOutcome
  checked_through: string | null
  illustration: string | null
  events: UnwindEvent[]
}

export interface TrackAttempt {
  id: string
  seen: boolean
  direction: string
  direction_label: string
  note: string | null
  echo: string
  unwind: TrackUnwind
  provenance: {kind: ProvenanceKind; label: string; note: string; link_label: string; link_url: string}
  lesson: string
  report: CaseReport | null
}

export type ReportReason = 'record_wrong' | 'several_answers' | 'too_much_context' | 'other'

export interface CaseReport {
  reason: ReportReason
  note: string | null
}

export type ReportTarget = {judgment_id: string} | {attempt_id: string}

export interface OtherTrack {
  key: string
  title: string
  url: string
  completed: number
  total: number
}

export interface CaseResponse {
  track: Track
  case: TrackCase
  attempt: TrackAttempt | null
  progress: TrackProgress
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
