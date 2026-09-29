import {QueryClient} from '@tanstack/react-query'

/**
 * Server state for the whole page. Nothing refetches in the background or retries by itself, so the workbench
 * never changes what an engineer is reviewing unless they act, and no command is ever sent twice.
 */
export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false},
      mutations: {retry: 0},
    },
  })
}
