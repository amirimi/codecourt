const toolRoute = /^\/items\/[^/]+(?:\/why)?\/?$/

export function isToolRoute(pathname: string) {
  return toolRoute.test(pathname)
}

export function routeRegisterClass(pathname: string) {
  if (isToolRoute(pathname)) return 'register-tool'
  return 'register-publication'
}
