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
  content: string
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

export interface ReviewCard {
  slug: string
  repository: string
  version_context: string | null
  title: string
  purpose: string
  language: string
  topics: string[]
  tier: string
  file_count: number
  additions: number
  deletions: number
  response_count: number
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
  show_shortcut_hint: boolean
  reveal_url: string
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
  argument_for: string | null
  argument_against: string | null
  silence: string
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

export interface RevealResponse {
  item: RevealItem
  judgment: Judgment
  diagnosis: Diagnosis | null
  motif_history: MotifHistory
  stats: Stats
  carry_url: string
  show_manifest_prompt: boolean
  completed_items: number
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
  pending_change: PendingChangeReference | null
}

export interface PendingChangeReference {
  title: string
  provenance_label: string
  purpose: string
  url: string
  kept_count: number
}

export interface HomeResponse {
  waiting: ReviewCard | null
  remaining_count: number
  item_count: number
  reviewed_count: number
  response_count: number
  last_carry: CarryRecord | null
  archive_url: string
  pending_change: PendingChangeReference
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
  stack_filter: {count: number; selected: boolean; href: string} | null
  active_filters: Array<{facet: string; value: string; href: string}>
  scope: Scope
  start_url: string | null
  reviewed_all: boolean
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
}

export interface TeamMotifRow {
  motif_key: string
  name: string
  surfaced: number
  observations: number
  engineers_missing: number
  engineer_count: number
}

export interface TeamResponse {
  name: string
  engineer_count: number
  call_count: number
  since: string | null
  coverage: {
    both: number
    tool_only: number
    humans_only: number
    neither: number
    problem_calls: number
  }
  motifs: TeamMotifRow[]
  clean_precision: {blocked: number; clean_calls: number; rate: number | null}
}

export interface StackState {
  configured: boolean
  dependencies: string[]
  dependency_count: number
  matched_packages: string[]
  matched_package_count: number
  item_count: number
  run_url: string
}

export interface ManifestResult {
  dependency_count: number
  matched_package_count: number
  matched_packages: string[]
  item_count: number
  run_url: string
}

export type Expectation = 'cancelled' | 'keeps_running' | 'unsure'
export type CheckKey = 'normal' | 'cancel'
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
  key: CheckKey
  label: string
  exercises: string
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
  ownership: string
  requirement: {id: string; text: string; source: string}
  comparison_label: string
  predictions: Array<{key: Expectation; label: string}>
  confidence_labels: Record<string, string>
  checks: CaseCheck[]
  views: CaseCodeView[]
  limitations: string[]
  proposed_source: string
  base_source: string
  rehearsal: {motif_name: string; archive_url: string}
}

export interface ObservedVersion {
  status: 'observed'
  request: 'completed' | 'cancelled' | 'raised'
  value?: string
  error?: string
  worker_at_request_end: string
  worker: string
  worker_received_cancellation: boolean
  tasks_alive_before_cleanup: number
  trace_before_cleanup: string[]
  cleanup: {tasks_cancelled: number; tasks_still_pending: number}
}

export type VersionObservation =
  | ObservedVersion
  | {status: 'incomplete'; reason: string}
  | {status: 'error'; error: string}

export type RunOutcome =
  | {status: 'completed'; versions: {proposed: VersionObservation; comparison: VersionObservation}}
  | {status: 'harness_failure'; kind: string; detail: string; exit_status: number | null; stderr: string}

export interface Interpretation {
  status: ClaimStatus
  reason: string
  versions_differ: boolean | null
  requirement: RequirementRelation
  scope: string
}

export interface InvestigationRun {
  seq: number
  number: number
  id: string
  check: CheckKey
  check_label: string
  at: string
  duration_ms: number
  snapshot_short: string
  edited: boolean
  environment_label: string
  stale_reasons: string[]
  command: string
  limits: Record<string, number>
  outcome: RunOutcome
  interpretation: Interpretation
  kept_as: string | null
}

export type PredictionRecord =
  | {skipped: true; seq: number; at: string}
  | {
      skipped: false
      seq: number
      expectation: Expectation
      label: string
      confidence: number | null
      confidence_label: string | null
      note: string | null
      at: string
    }

export interface RevisionRecord {
  seq: number
  after_run: number
  expectation: Expectation
  label: string
  confidence: number | null
  confidence_label: string | null
  note: string | null
  at: string
}

export interface ReviewCallRecord {
  seq: number
  decision: Decision
  label: string
  note: string | null
  at: string
}

export interface Investigation {
  id: string
  case_key: string
  created_at: string
  last_seq: number
  current: {
    snapshot: string
    snapshot_short: string
    fixture_short: string
    edited: boolean
    source: string
    environment: {implementation: string; python: string; platform: string; label: string}
  }
  change: {patch: string; file_count: number; additions: number; deletions: number} | null
  prediction: PredictionRecord | null
  revisions: RevisionRecord[]
  edits: Array<{seq: number; snapshot_short: string; restored: boolean; at: string}>
  runs: InvestigationRun[]
  decisions: ReviewCallRecord[]
  kept: Array<{id: string; run: number; at: string}>
}

export interface WorkbenchResponse {
  case: InvestigationCase
  investigation: Investigation
  event?: {id: string; seq: number; kind: string}
}

export type InvestigationCommand =
  | {kind: 'predict'; expectation: Expectation; confidence: number | null; note: string | null}
  | {kind: 'skip_prediction'}
  | {kind: 'revise'; expectation: Expectation; confidence: number | null; note: string | null}
  | {kind: 'edit'; source: string}
  | {kind: 'run'; check: CheckKey}
  | {kind: 'decide'; decision: Decision; note: string | null}
  | {kind: 'keep'; run: number}

export interface CheckSummary {
  id: string
  title: string
  provenance: string
  check_label: string
  status: ClaimStatus
  reason: string
  kept_at: string
  stale_reasons: string[]
  url: string
}

export interface Reproduction {
  seq: number
  at: string
  reproduced: boolean | null
  differences: string[]
  environment_label: string | null
  detail: string | null
}

export interface RetainedRecord {
  format: string
  id: string
  kept_at: string
  case: {key: string; title: string; repository: string; provenance: string; provenance_note: string}
  claim: {question: string; text: string; ownership: string; scope: string}
  requirement: {id: string; text: string; source: string; basis: string}
  prediction:
    | {skipped: true; meaning: string; at: string}
    | {
        skipped?: undefined
        recorded: string
        expectation: Expectation
        label: string
        confidence: number | null
        confidence_label: string | null
        note: string | null
        at: string
      }
  revisions: Array<{after_run: number; expectation: Expectation; label: string; confidence_label: string | null; note: string | null; at: string}>
  snapshot: {identity: string; reviewed_path: string; function: string; files: Record<string, string>; edited: boolean; source: string}
  comparison: {identity: string; label: string; source: string}
  test: {check: CheckKey; label: string; exercises: string; harness_sha256: string; regression_test: string}
  command: {argv: string[]; limits: Record<string, number>; note: string}
  environment: {implementation: string; python: string; platform: string}
  observation: {
    provenance: string
    run: number
    run_id: string
    executed_at: string
    duration_ms: number
    exit_status: number
    document: {check: CheckKey; environment: Record<string, string>; versions: {proposed: VersionObservation; comparison: VersionObservation}}
  }
  interpretation: Omit<Interpretation, 'scope'> & {scope: string}
  decision: {decision: Decision; label: string; note: string | null; at: string} | null
  limitations: string[]
  reproduction: {file: string; command: string; script: string; script_sha256: string}
}

export interface CheckDetail extends CheckSummary {
  record: RetainedRecord
  current_snapshot_short: string
  reproductions: Reproduction[]
  investigation_url: string
  downloads: {record: string; script: string}
}
