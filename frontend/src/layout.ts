const toolRoutes = [/^\/items\/[^/]+(?:\/why)?\/?$/, /^\/investigate\/[^/]+\/?$/, /^\/checks\/[^/]+\/?$/]

export function isToolRoute(pathname: string) {
  return toolRoutes.some((route) => route.test(pathname))
}

export function routeRegisterClass(pathname: string) {
  if (isToolRoute(pathname)) return 'register-tool'
  return 'register-publication'
}
