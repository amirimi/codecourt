import {FileIcon} from '@primer/octicons-react'
import {Detail} from '../Detail'
import type {TrackAttempt} from '../../types'
import {InlineCode} from './InlineCode'

interface Props {
  provenance: TrackAttempt['provenance']
  checkedThrough: string | null
}

/** Where a case came from, shown only after an answer and only when asked for: its kind, how it was cut, its link and
 * when its history was last checked. */
export function CaseSource({provenance, checkedThrough}: Props) {
  return (
    <Detail icon={FileIcon} label="Source">
      <div className="track-source">
        <p className="track-source-kind" data-kind={provenance.kind}>
          {provenance.label}
        </p>
        <p className="note">
          <InlineCode text={provenance.note} />
        </p>
        <a className="track-source-link" href={provenance.link_url} target="_blank" rel="noreferrer">
          {provenance.link_label}
        </a>
        {checkedThrough && <p className="unwind-checked">History checked through {checkedThrough}.</p>}
      </div>
    </Detail>
  )
}
