/** Addresses that name something private, and what analytics and error reports show in their place. */
const PRIVATE_PATHS: Array<[RegExp, string]> = [[/^\/checks\/[^/]+/, '/checks/:id']]

export function cleanPath(path: string) {
  for (const [pattern, replacement] of PRIVATE_PATHS) {
    if (pattern.test(path)) return path.replace(pattern, replacement)
  }
  return path
}
