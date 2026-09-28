const toolRoutes = [/^\/items\/[^/]+(?:\/why)?\/?$/, /^\/investigate\/[^/]+\/?$/, /^\/checks\/[^/]+\/?$/]

export type Section = 'home' | 'practice' | 'investigate' | 'history' | 'team' | 'settings'

const sections: Array<{section: Section; pattern: RegExp}> = [
  {section: 'home', pattern: /^\/$/},
  {section: 'practice', pattern: /^\/(?:archive|items)(?:\/|$)/},
  {section: 'investigate', pattern: /^\/investigate(?:\/|$)/},
  {section: 'history', pattern: /^\/(?:history|patterns|checks)(?:\/|$)/},
  {section: 'team', pattern: /^\/team\/?$/},
  {section: 'settings', pattern: /^\/settings\/?$/},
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
