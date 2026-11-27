const toolRoutes = [/^\/cases\/[^/]+\/?$/]

export type Section = 'journeys' | 'history' | 'settings'

const sections: Array<{section: Section; pattern: RegExp}> = [
  {section: 'journeys', pattern: /^\/(?:journeys|cases)(?:\/|$)/},
  {section: 'history', pattern: /^\/history(?:\/|$)/},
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
