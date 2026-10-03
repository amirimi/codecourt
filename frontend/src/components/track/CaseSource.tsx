import type {TrackAttempt} from '../../types'
import {InlineCode} from './InlineCode'

/** Where a case came from, shown only after an answer. An adaptation links its original change. */
export function CaseSource({provenance}: {provenance: TrackAttempt['provenance']}) {
  return (
    <section className="track-source" aria-labelledby="track-source-heading">
      <h2 className="rail-heading" id="track-source-heading">
        About this case
      </h2>
      <p className="track-source-kind" data-kind={provenance.kind}>
        {provenance.label}
      </p>
      <p className="note">
        <InlineCode text={provenance.note} />
      </p>
      <a className="track-source-link" href={provenance.link_url} target="_blank" rel="noreferrer">
        {provenance.link_label}
      </a>
    </section>
  )
}
