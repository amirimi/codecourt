import {Navigate, useParams, useSearchParams} from 'react-router-dom'
import {useIdentity} from '../../identity/IdentityProvider'
import {safeNext, welcomePath, welcomeSteps} from '../../identity/welcome'
import {GitHubStep} from './GitHubStep'
import {TopicsStep} from './TopicsStep'

/**
 * The wizard after a first sign-in. A guest has nothing to set up and goes where the wizard would have returned it.
 * A step this account does not see sends it to its first step.
 */
export function WelcomeScreen() {
  const {step} = useParams()
  const [params] = useSearchParams()
  const {me} = useIdentity()
  const next = safeNext(params.get('next'))
  if (me.account === null) return <Navigate to={next} replace />
  const steps = welcomeSteps(me.account, me.github_available)
  const current = steps.find((candidate) => candidate === step)
  if (current === undefined) return <Navigate to={welcomePath(steps[0], next)} replace />
  switch (current) {
    case 'github':
      return <GitHubStep account={me.account} steps={steps} next={next} />
    case 'topics':
      return <TopicsStep account={me.account} steps={steps} next={next} />
    default: {
      const unhandled: never = current
      throw new Error(`Unknown welcome step ${unhandled}`)
    }
  }
}
