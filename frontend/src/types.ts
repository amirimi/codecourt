export type Decision = 'merge' | 'request_changes' | 'need_context'
export type Side = 'old' | 'new'

export interface CitedLine {
  path: string
  side: Side
  line: number
}

export interface ContextCardMeta {
  key: string
  label: string
  essential: boolean
}

export interface ContextCard extends ContextCardMeta {
  content: string
}

export interface ReviewItem {
  slug: string
  repository: string
  version_context: string | null
  title: string
  purpose: string
  language: string
  tier: 'VERBATIM' | 'EXCERPTED'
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

export interface ItemResponse {
  item: ReviewItem
  judgment: Judgment | null
  show_shortcut_hint: boolean
  reveal_url: string
  scope: Scope
}

export interface ReflectionResponse {
  item: Pick<ReviewItem, 'slug' | 'repository' | 'title'>
  judgment: Judgment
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
  motif: string
  difficulty_tier: number
  explanation: string
  commit_url: string
  provenance_label: string
  outcome_url: string
  outcome_link_label: string
  comparison_note: string
  argument_for: string | null
  argument_against: string | null
}

export interface RevealResponse {
  item: RevealItem
  judgment: Judgment
  stats: Stats
  next_item: Pick<ReviewItem, 'slug' | 'repository' | 'title'> | null
  next_url: string
  show_manifest_prompt: boolean
  completed_items: number
  scope: Scope
}

export interface HomeResponse {
  featured: ReviewCard
  corpus: ReviewCard[]
  facets: FacetGroup[]
  stack_filter: {count: number; selected: boolean; href: string} | null
  item_count: number
  reviewed_count: number
  response_count: number
  start_url: string | null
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

export interface PatternRow {
  label: string
  surfaced: number
  observations: number
  signal: string
}

export interface PersonalResponse {
  history_count: number
  clean_count: number
  motif_map: PatternRow[]
  topic_map: PatternRow[]
  precision: {personal: number; median: number; clean_count: number} | null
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
