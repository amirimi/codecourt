import {Stack} from '@primer/react'
import {InternalLink} from '../InternalLink'
import type {Investigation, InvestigationCase} from '../../types'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
}

export function KeptPanel({investigationCase, investigation}: Props) {
  if (investigation.kept.length === 0 && investigation.earlier.length === 0) return null
  return (
    <section className="railbox" id="kept" tabIndex={-1} aria-labelledby="kept-heading">
      <Stack gap="condensed">
        {investigation.kept.length > 0 && (
          <>
            <h2 className="rail-heading" id="kept-heading">
              Kept from this investigation · {investigation.kept.length}
            </h2>
            <ul className="kept-list">
              {investigation.kept.map((kept) => (
                <li key={kept.id}>
                  <InternalLink to={kept.url}>Check from run {kept.run}</InternalLink>
                </li>
              ))}
            </ul>
            <p className="note">
              Practice on history: past changes that share “{investigationCase.rehearsal.motif_name}” have recorded
              outcomes. <InternalLink to={investigationCase.rehearsal.archive_url}>Open them →</InternalLink>
            </p>
          </>
        )}
        {investigation.earlier.length > 0 && (
          <>
            <h2 className="rail-heading" id={investigation.kept.length ? undefined : 'kept-heading'}>
              Earlier investigations of this case · {investigation.earlier.length}
            </h2>
            <ul className="kept-list">
              {investigation.earlier.map((earlier) => (
                <li key={earlier.id}>
                  <InternalLink to={earlier.url}>
                    Started {new Date(earlier.started_at).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})}
                  </InternalLink>{' '}
                  <span className="note">· {earlier.stage_label}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </Stack>
    </section>
  )
}
