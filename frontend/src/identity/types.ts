export type OwnerKind = 'guest' | 'account'

export interface Work {
  practice_calls: number
  investigations: number
  kept_checks: number
}

export type Provider = 'google' | 'github'

export interface GitHubConnection {
  login: string | null
  fetched_at: string | null
  public_repos: number | null
  repositories: number
  languages: string[]
}

export interface Account {
  email: string | null
  name: string | null
  picture_url: string | null
  providers: Provider[]
  github: GitHubConnection | null
  onboarded: boolean
}

export interface Me {
  owner: {ref: string; kind: OwnerKind}
  account: Account | null
  csrf_token: string
  sign_in_available: boolean
  github_available: boolean
  one_tap_client_id: string | null
  guest_work: Work | null
  notice: 'session_ended' | null
}

export type ClaimMode = 'none' | 'declined' | 'attached' | 'merged' | 'already_claimed' | 'claimed_elsewhere' | 'over_limit'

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
  | {status: 'connected'; login: string}
  | {status: 'connect_refused'; reason: 'taken' | 'other_connected'}

export interface Notice {
  variant: 'success' | 'info' | 'warning' | 'critical'
  title: string
  description: string
}

/** How the header and Settings name an account: its email, else its GitHub login, else its name. */
export function accountLabel(account: Account) {
  if (account.email) return account.email
  if (account.github?.login) return `@${account.github.login}`
  return account.name ?? 'Your account'
}

export function hasWork(work: Work | null) {
  return work !== null && work.practice_calls + work.investigations + work.kept_checks > 0
}
