import {InlineCode} from './InlineCode'
import type {TrackRecord} from '../../types'

/**
 * What became of the real change, shown only after an answer. It sits apart from the result, because the record never
 * decides whether the code was sound.
 */
export function CaseRecord({record, repository}: {record: TrackRecord | null; repository: string}) {
  if (record === null) return null
  return (
    <section className="track-record" aria-labelledby="track-record-heading">
      <h2 className="rail-heading" id="track-record-heading">
        What happened in {repository}
      </h2>
      <p className="track-record-outcome">{record.outcome_label}</p>
      <p className="note">
        <InlineCode text={record.summary} />
      </p>
      <ul className="track-record-evidence">
        {record.evidence.map((link) => (
          <li key={link.url}>
            <a href={link.url} target="_blank" rel="noreferrer">
              {link.label}
            </a>
          </li>
        ))}
      </ul>
      <p className="track-record-checked">History checked through {record.checked_through}.</p>
    </section>
  )
}
