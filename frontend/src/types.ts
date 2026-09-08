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
}

export interface HomeResponse {
  waiting: ReviewCard | null
  remaining_count: number
  item_count: number
  reviewed_count: number
  response_count: number
  last_carry: CarryRecord | null
  archive_url: string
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
