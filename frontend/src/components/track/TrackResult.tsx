import {Button, IconButton, Stack} from '@primer/react'
import {ArrowRightIcon, SyncIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {ReportCase} from '../ReportCase'
import {ShareButton} from '../share/ShareButton'
import {ShareIconButton} from '../share/ShareIconButton'
import {challengePage, trackPage} from '../share/shareLink'
import {CaseRecord} from './CaseRecord'
import {CaseSource} from './CaseSource'
import {InlineCode} from './InlineCode'
import {TrackProgressLine, resultLabel} from './TrackProgress'
import type {CitedLine, Track, TrackAttempt, TrackCase, TrackProgress} from '../../types'

interface Props {
  track: Track
  trackCase: TrackCase
  attempt: TrackAttempt
  progress: TrackProgress
  arriving: string | null
  onRetry: () => void
  onShowLine: (line: CitedLine) => void
}

function lineLabel(line: CitedLine) {
  if (line.side === 'old') return `${line.path}:${line.line} before`
  return `${line.path}:${line.line}`
}

function correctLabel(trackCase: TrackCase, attempt: TrackAttempt) {
  return trackCase.answers.find((answer) => answer.key === attempt.correct_answer)?.label ?? ''
}

function NextAction({track, progress}: {track: Track; progress: TrackProgress}) {
  const navigate = useNavigate()
  if (progress.next) {
    const next = progress.next
    return (
      <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        Next: case {next.position}
      </Button>
    )
  }
  return (
    <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(track.url)}>
      See the finished track
    </Button>
  )
}

/**
 * The result of one attempt: a plain verdict in the publication voice, why, the lines it rests on, and the track
 * with this case filled in. Right and wrong share one layout and one colour, and only the words differ.
 */
export function TrackResult({track, trackCase, attempt, progress, arriving, onRetry, onShowLine}: Props) {
  return (
    <Stack gap="normal">
      <div className="track-result" data-correct={attempt.correct}>
        <div className="result-heading">
          <p className="track-result-answer">
            <span className="rail-heading">Your answer</span> <InlineCode text={attempt.answer_label} />
          </p>
          <div className="result-actions">
            <IconButton size="small" variant="invisible" icon={SyncIcon} aria-label="Try again" onClick={onRetry} />
            <ShareIconButton page={challengePage(`${track.url}/${trackCase.key}`, trackCase.question)} label="Share this case" />
            {attempt.id && <ReportCase key={attempt.id} target={{attempt_id: attempt.id}} initial={attempt.report} />}
          </div>
        </div>
        <p className="track-verdict" role="status">
          {attempt.result}
        </p>
        <p className="track-explanation">
          <InlineCode text={attempt.explanation} />
        </p>
        {!attempt.correct && (
          <p className="track-correct">
            <span className="rail-heading">The sound call</span> <InlineCode text={correctLabel(trackCase, attempt)} />
          </p>
        )}
        <p className="track-lesson">
          <span className="rail-heading">Worth keeping</span> <InlineCode text={attempt.lesson} />
        </p>
        <ul className="track-cites" aria-label="Lines this rests on">
          {attempt.cites.map((line) => (
            <li key={`${line.path}-${line.side}-${line.line}`}>
              <button
                type="button"
                className="link-button citation-link"
                aria-label={`Show ${lineLabel(line)} in the change`}
                onClick={() => onShowLine(line)}
              >
                {lineLabel(line)}
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className="track-result-progress">
        <TrackProgressLine progress={progress} arriving={arriving} size="small" />
        {progress.finished && (
          <>
            <p className="track-finished-line">
              <strong>Track complete.</strong> {resultLabel(progress)}.
            </p>
            <ShareButton
              page={trackPage(track.url, track.title, progress.total, track.language, progress.first_try_correct)}
              label="Share this track"
              text="Share"
              look="default"
            />
          </>
        )}
      </div>
      <div>
        <NextAction track={track} progress={progress} />
      </div>
      <CaseRecord record={attempt.record} repository={track.repository} />
      <CaseSource provenance={attempt.provenance} />
    </Stack>
  )
}
