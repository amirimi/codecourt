import type {Account} from './types'

/**
 * The wizard that follows a first sign-in: connect GitHub when the account signed up with Google, then choose topics,
 * then return to the page sign-in started from. Each step's address carries that page as `next`.
 */

export type WelcomeStep = 'github' | 'topics'

export const WELCOME_STEPS: readonly WelcomeStep[] = ['github', 'topics']
export const RETURN_LIMIT = 2000

const ROOT = '/welcome'
const ORIGIN = 'https://licode.invalid'
const CASE_PAGE = /^\/(cases|items|investigate)\//

function hasControlCharacter(value: string) {
  return [...value].some((character) => {
    const code = character.charCodeAt(0)
    return code < 32 || code === 127
  })
}

/** A same-origin page to return to, as the server's `safe_return_path` accepts one. Anything else means Home. */
export function safeNext(value: string | null): string {
  if (value === null) return '/'
  if (!value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/'
  if (hasControlCharacter(value)) return '/'
  const url = new URL(value, ORIGIN)
  if (url.origin !== ORIGIN) return '/'
  if (url.pathname.startsWith('/api/') || isWelcome(url.pathname)) return '/'
  return `${url.pathname}${url.search}`
}

/** The wizard marks a connected GitHub as a finished step, so its pages need no notice saying so. */
export function isWelcome(path: string) {
  const pathname = new URL(path, ORIGIN).pathname
  return pathname === ROOT || pathname.startsWith(`${ROOT}/`)
}

/** The steps an account sees, fixed by how it signed up so connecting GitHub never changes the count mid-way. */
export function welcomeSteps(account: Account, githubAvailable: boolean): WelcomeStep[] {
  if (githubAvailable && account.providers[0] !== 'github') return ['github', 'topics']
  return ['topics']
}

/** A step's address. A return page that would push it past what sign-in accepts is dropped, so the wizard ends Home. */
export function welcomePath(step: WelcomeStep, next: string): string {
  const base = `${ROOT}/${step}`
  if (next === '/') return base
  const path = `${base}?next=${encodeURIComponent(next)}`
  if (path.length > RETURN_LIMIT) return base
  return path
}

export function welcomeEntry(account: Account, githubAvailable: boolean, returnTo: string): string {
  return welcomePath(welcomeSteps(account, githubAvailable)[0], safeNext(returnTo))
}

export function destinationLabel(next: string): string {
  if (next === '/') return 'Go to Home'
  if (CASE_PAGE.test(next)) return 'Back to the case'
  return 'Continue'
}
