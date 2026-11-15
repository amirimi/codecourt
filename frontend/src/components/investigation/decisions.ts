import type {Decision} from '../../types'

export const decisions: Array<{value: Decision; label: string}> = [
  {value: 'merge', label: 'Merge'},
  {value: 'request_changes', label: 'Request changes'},
  {value: 'need_context', label: 'Need more context'},
]

export function decisionLabel(decision: Decision | null) {
  return decisions.find((option) => option.value === decision)?.label ?? ''
}
