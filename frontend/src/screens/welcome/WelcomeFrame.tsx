import type {ReactNode} from 'react'
import {PageLayout} from '@primer/react'
import {CheckIcon} from '@primer/octicons-react'
import {PublicationLayout} from '../../components/PageShell'
import type {WelcomeStep} from '../../identity/welcome'

const STEP_LABELS: Record<WelcomeStep, string> = {github: 'GitHub', topics: 'Topics'}

type StepState = 'done' | 'current' | 'next'

function stateOf(position: number, current: number): StepState {
  if (position < current) return 'done'
  if (position === current) return 'current'
  return 'next'
}

function ProgressStep({label, state}: {label: string; state: StepState}) {
  let ariaCurrent: 'step' | undefined
  if (state === 'current') ariaCurrent = 'step'
  return (
    <li className="welcome-progress-step" data-state={state} aria-current={ariaCurrent}>
      <span className="welcome-progress-label">
        {state === 'done' && <CheckIcon size={12} aria-label="Done" />}
        {label}
      </span>
    </li>
  )
}

/** Sign-in, then each step this account sees. Sign-in is always behind the person, so the bar starts with progress. */
function WelcomeProgress({steps, current}: {steps: WelcomeStep[]; current: WelcomeStep}) {
  const index = steps.indexOf(current)
  return (
    <ol className="welcome-progress" aria-label="Setup">
      <ProgressStep label="Signed in" state="done" />
      {steps.map((step, position) => (
        <ProgressStep key={step} label={STEP_LABELS[step]} state={stateOf(position, index)} />
      ))}
    </ol>
  )
}

interface Props {
  steps: WelcomeStep[]
  current: WelcomeStep
  title: string
  lede: ReactNode
  actions: ReactNode
  children?: ReactNode
}

/** One step of the wizard: where it stands, one headline and line, the step's content, and a row of actions. */
export function WelcomeFrame({steps, current, title, lede, actions, children}: Props) {
  return (
    <PublicationLayout width="medium">
      <PageLayout.Content>
        <div className="welcome">
          <WelcomeProgress steps={steps} current={current} />
          <div className="welcome-step" key={current}>
            <header className="welcome-head">
              <h1 className="display display-large">{title}</h1>
              <p className="lede">{lede}</p>
            </header>
            {children}
          </div>
          <div className="welcome-actions">{actions}</div>
        </div>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
