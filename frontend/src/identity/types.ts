export type OwnerKind = 'guest' | 'account'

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
  notice: 'session_ended' | null
}

export type SignInOutcome =
  | {status: 'none'}
  | {status: 'cancelled'}
  | {status: 'failed'}
  | {status: 'signed_in'; email: string | null}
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
