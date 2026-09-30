import {createContext, useContext, useEffect, useState, useSyncExternalStore, type ReactNode} from 'react'
import {Outlet} from 'react-router-dom'
import {browserDeps} from './browserDeps'
import {RuntimeController, type RunLimits, type RunOutcome} from './controller'

const RuntimeContext = createContext<RuntimeController | null>(null)

/** Loads Python for the Investigate pages once they have rendered. Leaving them removes the runner. */
export function RuntimeProvider({children}: {children: ReactNode}) {
  const [controller] = useState(() => new RuntimeController(browserDeps()))
  useEffect(() => {
    controller.start()
    return () => controller.dispose()
  }, [controller])
  return <RuntimeContext.Provider value={controller}>{children}</RuntimeContext.Provider>
}

export function RuntimeLayout() {
  return (
    <RuntimeProvider>
      <Outlet />
    </RuntimeProvider>
  )
}

export function useRuntime() {
  const controller = useContext(RuntimeContext)
  if (controller === null) throw new Error('useRuntime needs a RuntimeProvider.')
  const state = useSyncExternalStore(
    (listener) => controller.subscribe(listener),
    () => controller.getState(),
  )
  return {
    state,
    run: (script: string, limits: RunLimits, signal?: AbortSignal): Promise<RunOutcome> => controller.run(script, limits, signal),
    stop: () => controller.stop(),
    retry: () => controller.retry(),
  }
}
