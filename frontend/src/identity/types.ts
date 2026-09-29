export type OwnerKind = 'guest' | 'account'

export interface Work {
  practice_calls: number
  investigations: number
  kept_checks: number
}

export interface Me {
  owner: {ref: string; kind: OwnerKind}
  account: {email: string | null; name: string | null} | null
  csrf_token: string
  sign_in_available: boolean
  guest_work: Work | null
  edited_code_execution: boolean
  notice: 'session_ended' | null
}

export type ClaimMode = 'none' | 'declined' | 'attached' | 'merged' | 'already_claimed' | 'claimed_elsewhere'

export interface Claim {
  mode: ClaimMode
  moved: Work | null
  dropped_practice_calls: number
  dropped_carries: number
  guest_owner_ref: string | null
}

export type SignInOutcome =
  | {status: 'none'}
  | {status: 'cancelled'}
  | {status: 'failed'}
  | {status: 'signed_in'; email: string | null; claim: Claim}

export interface Notice {
  variant: 'success' | 'info' | 'warning' | 'critical'
  title: string
  description: string
}

export function hasWork(work: Work | null) {
  return work !== null && work.practice_calls + work.investigations + work.kept_checks > 0
}
