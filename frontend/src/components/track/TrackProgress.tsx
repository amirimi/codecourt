import {CheckIcon, FlameIcon} from '@primer/octicons-react'
import {Pictograph} from './pictographs'
import type {TrackProgress, TrackStepState} from '../../types'

export function completedLabel(progress: TrackProgress) {
  return `${progress.completed}/${progress.total} completed`
}

export function streakLabel(days: number) {
  if (days < 1) return null
  return `${days}-day streak`
}

interface Props {
  progress: TrackProgress
  arriving: string | null
  size?: 'large' | 'small'
}

function stateLabel(state: TrackStepState) {
  switch (state) {
    case 'done':
      return 'completed'
    case 'next':
      return 'next'
    case 'open':
      return 'not started'
  }
}

function stepClass(key: string, arriving: string | null) {
  if (key === arriving) return 'track-step is-arriving'
  return 'track-step'
}

/**
 * Where the learner stands in a track: one mark per case, filled once its feedback has been seen. The marks carry
 * the eye. The count and the streak sit beneath them in the metadata voice. A step that has just been completed
 * fills in, unless the reader prefers reduced motion.
 */
export function TrackProgressLine({progress, arriving, size = 'large'}: Props) {
  const count = completedLabel(progress)
  const streak = streakLabel(progress.streak)
  return (
    <div className={`track-progress track-progress--${size}`}>
      <ol className="track-steps" aria-label={`Track progress, ${count}`}>
        {progress.steps.map((step) => (
          <li
            key={step.key}
            className={stepClass(step.key, arriving)}
            data-state={step.state}
            aria-label={`Case ${step.position}, ${stateLabel(step.state)}`}
            title={step.title}
          >
            <span className="track-step-mark" aria-hidden="true" />
          </li>
        ))}
      </ol>
      <p className="track-tally">
        <span className="track-count">
          <Pictograph icon={CheckIcon} label={count} />
          <span aria-hidden="true">
            {progress.completed}/{progress.total}
          </span>
        </span>
        {streak && (
          <span className="track-streak">
            <Pictograph icon={FlameIcon} label={streak} />
            <span aria-hidden="true">{progress.streak}</span>
          </span>
        )}
      </p>
    </div>
  )
}
