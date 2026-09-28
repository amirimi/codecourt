import {Button} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {InternalLink} from './InternalLink'
import {statusLabels} from '../investigation/describe'
import type {InvestigationSummary, PracticeEntry, PracticeInProgress} from '../types'

function when(iso: string) {
  return new Date(iso).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})
}

export function InvestigationRow({summary, action}: {summary: InvestigationSummary; action: string}) {
  const navigate = useNavigate()
  return (
    <li className="activity-row">
      <div className="activity-main">
        <p className="activity-kind">
          <span className="tag">Investigation</span> {summary.provenance} · {summary.outcome_type.toLowerCase()}
        </p>
        <p className="activity-title">
          <InternalLink to={summary.url}>{summary.title}</InternalLink>
        </p>
        <p className="activity-stage">{summary.stage_label}</p>
        {summary.details.length > 0 && <p className="mono">{summary.details.join(' · ')}</p>}
        {summary.kept.length > 0 && (
          <ul className="activity-kept">
            {summary.kept.map((kept) => (
              <li key={kept.id}>
                <InternalLink to={kept.url}>
                  Kept · {kept.check_label} · {statusLabels[kept.status].toLowerCase()}
                </InternalLink>
                {kept.stale_reasons.length > 0 ? <span className="note"> · describes earlier code</span> : null}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="activity-side">
        <span className="mono">{when(summary.last_activity)}</span>
        <Button size="small" trailingVisual={ArrowRightIcon} onClick={() => navigate(summary.url)} aria-label={`${action}: ${summary.title}`}>
          {action}
        </Button>
      </div>
    </li>
  )
}

export function PracticeResumeRow({entry}: {entry: PracticeInProgress}) {
  const navigate = useNavigate()
  return (
    <li className="activity-row">
      <div className="activity-main">
        <p className="activity-kind">
          <span className="tag">Practice</span> {entry.provenance} · {entry.outcome_type.toLowerCase()}
        </p>
        <p className="activity-title">
          <InternalLink to={entry.url}>{entry.title}</InternalLink>
        </p>
        <p className="activity-stage">{entry.stage_label}</p>
      </div>
      <div className="activity-side">
        <Button size="small" trailingVisual={ArrowRightIcon} onClick={() => navigate(entry.url)} aria-label={`Resume: ${entry.title}`}>
          Resume
        </Button>
      </div>
    </li>
  )
}

export function PracticeRow({entry}: {entry: PracticeEntry}) {
  return (
    <li className="activity-row">
      <div className="activity-main">
        <p className="activity-kind">
          <span className="tag">Practice</span> {entry.provenance} · {entry.outcome_type.toLowerCase()}
        </p>
        <p className="activity-title">
          <InternalLink to={entry.url}>{entry.title}</InternalLink>
        </p>
        <p className="activity-stage">
          You said {entry.call}. {entry.outcome}
        </p>
        <p className="mono">{entry.carried ? `carried · ${entry.carried.toLowerCase()}` : 'not carried yet'}</p>
      </div>
      <div className="activity-side">
        <span className="mono">{when(entry.at)}</span>
      </div>
    </li>
  )
}
