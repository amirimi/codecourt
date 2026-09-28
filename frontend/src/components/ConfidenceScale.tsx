import {Stack} from '@primer/react'

interface Props {
  labels: Record<string, string>
  value: number | null
  onChange: (level: number) => void
  optional?: boolean
}

export function ConfidenceScale({labels, value, onChange, optional = false}: Props) {
  const levels = Object.keys(labels)
    .map(Number)
    .sort((left, right) => left - right)

  return (
    <Stack gap="condensed">
      <h2 className="rail-heading">{optional ? 'How sure · optional' : 'How sure'}</h2>
      <div className="confidence-scale" role="group" aria-label="How sure were you">
        {levels.map((level) => (
          <button
            key={level}
            type="button"
            className={value === level ? 'confidence-step on' : 'confidence-step'}
            aria-pressed={value === level}
            aria-label={labels[String(level)]}
            onClick={() => onChange(level)}
          >
            {level}
          </button>
        ))}
      </div>
      <p className="note">
        {value === null ? 'One tap, from guessing to certain.' : labels[String(value)]}
      </p>
    </Stack>
  )
}
