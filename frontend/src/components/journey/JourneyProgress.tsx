import {CheckIcon, FlameIcon} from '@primer/octicons-react'
import {Pictograph} from './pictographs'
import {plainText} from '../../inlineCode'
import type {JourneyProgress, JourneyStepState} from '../../types'

export function completedLabel(progress: JourneyProgress) {
  return `${progress.completed}/${progress.total} completed`
}

export function streakLabel(days: number) {
  if (days < 1) return null
  return `${days}-day streak`
}

interface Props {
  progress: JourneyProgress
  arriving: string | null
  size?: 'large' | 'small'
}

function stateLabel(state: JourneyStepState) {
  switch (state) {
    case 'done':
      return 'completed'
    case 'next':
      return 'next'
  }
}

function stepClass(key: string, arriving: string | null) {
  if (key === arriving) return 'journey-step is-arriving'
  return 'journey-step'
}

/** The positions after the learner's last reached challenge, which a journey counts but never names. */
function ahead(progress: JourneyProgress) {
  return Array.from({length: progress.total - progress.steps.length}, (_, index) => progress.steps.length + index + 1)
}

/**
 * Where the learner stands in a journey: one mark per case, filled once its feedback has been seen. The marks carry
 * the eye. The count and the streak sit beneath them in the metadata voice. A step that has just been completed
 * fills in, unless the reader prefers reduced motion.
 */
export function JourneyProgressLine({progress, arriving, size = 'large'}: Props) {
  const count = completedLabel(progress)
  const streak = streakLabel(progress.streak)
  return (
    <div className={`journey-progress journey-progress--${size}`}>
      <ol className="journey-steps" aria-label={`Journey progress, ${count}`}>
        {progress.steps.map((step) => (
          <li
            key={step.key}
            className={stepClass(step.key, arriving)}
            data-state={step.state}
            aria-label={`Case ${step.position}, ${stateLabel(step.state)}`}
            title={plainText(step.title)}
          >
            <span className="journey-step-mark" aria-hidden="true" />
          </li>
        ))}
        {ahead(progress).map((position) => (
          <li key={position} className="journey-step" data-state="ahead" aria-label={`Case ${position}, not reached`}>
            <span className="journey-step-mark" aria-hidden="true" />
          </li>
        ))}
      </ol>
      <p className="journey-tally">
        <span className="journey-count">
          <Pictograph icon={CheckIcon} label={count} />
          <span aria-hidden="true">
            {progress.completed}/{progress.total}
          </span>
        </span>
        {streak && (
          <span className="journey-streak">
            <Pictograph icon={FlameIcon} label={streak} />
            <span aria-hidden="true">{progress.streak}</span>
          </span>
        )}
      </p>
    </div>
  )
}
