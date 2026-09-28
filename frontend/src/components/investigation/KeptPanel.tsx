import {Stack} from '@primer/react'
import {InternalLink} from '../InternalLink'
import type {Investigation, InvestigationCase} from '../../types'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
}

export function KeptPanel({investigationCase, investigation}: Props) {
  return (
    <section className="railbox" id="kept" tabIndex={-1} aria-labelledby="kept-heading">
      <Stack gap="condensed">
        <h2 className="rail-heading" id="kept-heading">
          Kept checks · {investigation.kept.length}
        </h2>
        <ul className="kept-list">
          {investigation.kept.map((kept) => (
            <li key={kept.id}>
              <InternalLink to={`/checks/${kept.id}`}>Check from run {kept.run}</InternalLink>
            </li>
          ))}
        </ul>
        <p className="note">
          Practice on history: past changes that share “{investigationCase.rehearsal.motif_name}” have known outcomes.{' '}
          <InternalLink to={investigationCase.rehearsal.archive_url}>Open them →</InternalLink>
        </p>
      </Stack>
    </section>
  )
}
