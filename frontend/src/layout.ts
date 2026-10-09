const toolRoutes = [/^\/items\/[^/]+\/?$/, /^\/tracks\/[^/]+\/[^/]+\/?$/, /^\/investigate\/[^/]+\/?$/, /^\/checks\/[^/]+\/?$/]

export type Section = 'home' | 'practice' | 'investigate' | 'history' | 'settings'

const sections: Array<{section: Section; pattern: RegExp}> = [
  {section: 'home', pattern: /^\/$/},
  {section: 'practice', pattern: /^\/(?:archive|items|tracks)(?:\/|$)/},
  {section: 'investigate', pattern: /^\/investigate(?:\/|$)/},
  {section: 'history', pattern: /^\/(?:history|patterns|checks)(?:\/|$)/},
  {section: 'settings', pattern: /^\/settings(?:\/|$)/},
]

export function isToolRoute(pathname: string) {
  return toolRoutes.some((route) => route.test(pathname))
}

export function routeRegisterClass(pathname: string) {
  if (isToolRoute(pathname)) return 'register-tool'
  return 'register-publication'
}

export function activeSection(pathname: string): Section | null {
  return sections.find((entry) => entry.pattern.test(pathname))?.section ?? null
}
